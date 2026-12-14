#!/usr/bin/env python3
"""The model reading of TAX-102: does a product carry one model or more?

Two steps, each a short run of its own:

    python tools/modelread.py blocks --root . --out blocks [--only 05 07]
    python tools/modelread.py read --blocks blocks --only 05 07 --out out [--count | --live]

`blocks` cuts the products of products/ into blocks of about 400, grouped by publisher, as the
proof by subagents did (TAX-102): blocks 01 to 10, with a fixed seed. Each block is one CSV file,
key;name;kind;source_site;aliases;identifier_types.

`read` sends each block with the question in tools/prompts/model-read.md to the Claude API, one
direct request per block (no batch), and writes per block one CSV file key;group;product;mark;note.

Without a switch `read` sends nothing: it estimates the input tokens from the size of the request
and prices the worst case (every block using all of max_tokens) from referee/prices.yaml.
--count counts the input tokens with the API, which is free, and sends nothing paid.
--live sends the requests. Before anything is sent the worst case of the whole run is priced from
the counted tokens; above CEILING nothing is sent at all.

A block counts as failed, and gets no outcome file, when the reply is cut off (any stop reason
other than end_turn), is not the JSON of the schema, or does not hold exactly one row per key of
the block, in the same order, with a group from 1 to 10.

The key is read by the SDK from ANTHROPIC_API_KEY; this script never reads, writes or logs it.
A full reading would submit a batch in one run and collect it in another; build_request and
check_reply are the parts such runs would share.
"""

from __future__ import annotations

import argparse
import collections
import csv
import io
import json
import math
import random
import re
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
from referee import cost, input_price, load_prices, output_price  # noqa: E402

PROMPT = REPO / "tools/prompts/model-read.md"
PRICES = REPO / "referee/prices.yaml"

MODEL = "claude-sonnet-5-5"
EFFORT = "high"  # the default of the model, set explicitly
MAX_TOKENS = 40_000  # per request: a block of 400 rows needs about 10,000 plus thinking
CEILING = 1.00  # dollars: a hard limit for one run of `read`, worst case of all blocks together
CHARS_PER_TOKEN = 3  # the estimate without the API: a CSV of names runs about 3.5 characters a token

BLOCK_HEADER = ["key", "name", "kind", "source_site", "aliases", "identifier_types"]
OUT_HEADER = ["key", "group", "product", "mark", "note"]
GROUPS = list(range(1, 11))
SEED = 102
BLOCK_SIZE = 400
SET_APART = ("apple", "mozilla", "microsoft", "tp-link", "mitsubishi-electric")  # blocks of their own

SCHEMA = {
    "type": "object",
    "properties": {
        "rows": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "group": {"type": "integer", "enum": GROUPS},
                    "product": {"type": "string"},
                    "mark": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": OUT_HEADER,
                "additionalProperties": False,
            },
        },
    },
    "required": ["rows"],
    "additionalProperties": False,
}


# --------------------------------------------------------------------------- blocks

def product_files(root: Path) -> dict[str, list[Path]]:
    """The data files per publisher folder, in path order."""
    pubs: dict[str, list[Path]] = collections.defaultdict(list)
    for f in sorted((root / "products").glob("*/*.yaml")):
        pubs[f.parent.name].append(f)
    return pubs


def plan_blocks(pubs: dict[str, list[Path]]) -> dict[str, list[Path]]:
    """Blocks 01 to 10: 01-02 publishers with one product, 03-04 with 2 to 9, 05-06 with 10 to 99
    (05 with Mozilla), 07 Apple and publishers with 100 to 399, 08 the first 400 of TP-Link, 09 and
    10 a window of 400 around Windows Server and the FX5U. Publishers are drawn with a fixed seed."""
    rnd = random.Random(SEED)
    size = {p: len(v) for p, v in pubs.items()}
    used = set(SET_APART)

    def pick(lo, hi, cap, force=()):
        pool = sorted(p for p, n in size.items() if lo <= n <= hi and p not in used)
        rnd.shuffle(pool)
        out, n = [], 0
        for p in list(force) + pool:
            if p in out or n + size[p] > cap:
                if n >= cap - 5:
                    break
                continue
            out.append(p)
            n += size[p]
        used.update(out)
        return [f for p in sorted(out) for f in pubs[p]]

    def window(p, pattern, cap=BLOCK_SIZE):
        fs = pubs[p]
        idx = [i for i, f in enumerate(fs) if re.search(pattern, f.stem)]
        mid = (idx[0] + idx[-1]) // 2
        start = max(0, min(len(fs) - cap, mid - cap // 2))
        return fs[start:start + cap]

    # The order of the calls matters: each draw goes on from the state the one before left.
    blocks = {}
    blocks["01"] = pick(1, 1, BLOCK_SIZE)
    blocks["02"] = pick(1, 1, BLOCK_SIZE)
    blocks["03"] = pick(2, 9, BLOCK_SIZE)
    blocks["04"] = pick(2, 9, BLOCK_SIZE)
    blocks["05"] = pick(10, 99, BLOCK_SIZE, force=["mozilla"])
    blocks["06"] = pick(10, 99, BLOCK_SIZE)
    blocks["07"] = pubs["apple"] + pick(100, 399, BLOCK_SIZE - size["apple"])
    blocks["08"] = pubs["tp-link"][:BLOCK_SIZE]
    blocks["09"] = window("microsoft", r"^windows-server")
    blocks["10"] = window("mitsubishi-electric", r"^fx5u")
    return blocks


def block_row(path: Path) -> list[str]:
    d = yaml.load(path.read_text(encoding="utf-8"), Loader=getattr(yaml, "CSafeLoader", yaml.SafeLoader))
    ids = d.get("identifiers") or []
    types = sorted({(i.get("type") or i.get("scheme") or next(iter(i))) if isinstance(i, dict) else str(i).split(":")[0]
                    for i in ids})
    aliases = [a if isinstance(a, str) else (a.get("key") or a.get("name") or "") for a in d.get("aliases") or []]
    shown = " | ".join(aliases[:4]) + (f" (+{len(aliases) - 4})" if len(aliases) > 4 else "")
    return [d["key"], d["name"], d.get("kind", ""), urlparse(d.get("source", "")).netloc, shown, ",".join(types)]


def write_blocks(root: Path, out: Path, only: list[str] | None = None) -> dict[str, int]:
    blocks = plan_blocks(product_files(root))
    unknown = sorted(set(only or []) - set(blocks))
    if unknown:
        raise SystemExit(f"No block {', '.join(unknown)}; there are {', '.join(blocks)}")
    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    for name, files in blocks.items():
        if only and name not in only:
            continue
        with (out / f"blok-{name}.csv").open("w", newline="", encoding="utf-8") as h:
            w = csv.writer(h, delimiter=";")
            w.writerow(BLOCK_HEADER)
            for f in files:
                w.writerow(block_row(f))
        counts[name] = len(files)
    return counts


def read_block(path: Path) -> tuple[str, list[str]]:
    """The text of a block file and its keys, in order."""
    text = path.read_text(encoding="utf-8")
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    if not rows or rows[0] != BLOCK_HEADER:
        raise SystemExit(f"{path}: the first row is not {';'.join(BLOCK_HEADER)}")
    return text, [r[0] for r in rows[1:]]


# --------------------------------------------------------------------------- the request and the reply

def build_request(name: str, text: str, keys: list[str], system: str, *, model: str = MODEL,
                  effort: str = EFFORT, max_tokens: int = MAX_TOKENS) -> dict:
    message = (f"Block {name}: {len(keys)} products. Give exactly {len(keys)} rows, in this order.\n\n"
               f"<products>\n{text}</products>")
    return dict(
        model=model,
        max_tokens=max_tokens,
        system=system,
        messages=[{"role": "user", "content": message}],
        thinking={"type": "adaptive"},
        output_config={"effort": effort, "format": {"type": "json_schema", "schema": SCHEMA}},
    )


def check_reply(keys: list[str], text: str, stop_reason: str) -> tuple[list[dict] | None, str]:
    """The rows of a reply, or None and why the block failed."""
    if stop_reason != "end_turn":
        return None, f"stop reason {stop_reason}" + (": cut off at max_tokens" if stop_reason == "max_tokens" else "")
    try:
        reply = json.loads(text)
    except ValueError as e:
        return None, f"not JSON: {e}"
    rows = reply.get("rows") if isinstance(reply, dict) else None
    if not isinstance(rows, list):
        return None, "no list of rows"
    if len(rows) != len(keys):
        return None, f"{len(rows)} rows for {len(keys)} products"
    for i, (row, key) in enumerate(zip(rows, keys), start=1):
        if not isinstance(row, dict) or set(row) != set(OUT_HEADER):
            return None, f"row {i}: not the fields {', '.join(OUT_HEADER)}"
        if row["key"] != key:
            return None, f"row {i}: key {row['key']!r} where the block has {key!r}"
        group = row["group"]
        if isinstance(group, bool) or not isinstance(group, int) or group not in GROUPS:
            return None, f"row {i} ({key}): group {group!r} is not 1 to 10"
        if not all(isinstance(row[k], str) for k in ("product", "mark", "note")):
            return None, f"row {i} ({key}): product, mark and note must be text"
    return rows, ""


def write_outcome(path: Path, rows: list[dict]) -> None:
    with path.open("w", newline="", encoding="utf-8") as h:
        w = csv.writer(h, delimiter=";", lineterminator="\n")
        w.writerow(OUT_HEADER)
        for r in rows:
            w.writerow([r[k] for k in OUT_HEADER])


# --------------------------------------------------------------------------- the API

@dataclass
class Reply:
    text: str
    stop_reason: str
    usage: dict
    model: str = ""


class AnthropicClient:
    """The Claude API. The SDK reads the key from ANTHROPIC_API_KEY; this class never touches it."""

    def __init__(self):
        import anthropic  # only for --count and --live

        self._client = anthropic.Anthropic()

    def count(self, request: dict) -> int:
        """Input tokens of a request. Free: token counting has no charge."""
        fields = {k: request[k] for k in ("model", "system", "messages", "thinking", "output_config")}
        return self._client.messages.count_tokens(**fields).input_tokens

    def send(self, request: dict) -> Reply:
        """One direct request, streamed so that a long answer meets no HTTP timeout."""
        with self._client.messages.stream(**request) as stream:
            msg = stream.get_final_message()
        usage = {k: getattr(msg.usage, k, 0) or 0 for k in
                 ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")}
        text = "".join(b.text for b in msg.content if b.type == "text")
        return Reply(text=text, stop_reason=msg.stop_reason or "", usage=usage, model=msg.model)


# --------------------------------------------------------------------------- the ceiling

def worst_case(input_tokens: int, max_tokens: int, model: str, prices: dict) -> float:
    """What one request can cost at most: its input with 5% and 100 tokens of margin, and all of
    max_tokens as output (thinking is billed as output)."""
    return (input_tokens * 1.05 + 100) * input_price(model, prices) + max_tokens * output_price(model, prices)


class CeilingExceeded(Exception):
    pass


def check_ceiling(worst: dict[str, float], ceiling: float) -> float:
    """The worst case of the whole run, or CeilingExceeded when it is above the ceiling."""
    if ceiling > CEILING:
        raise CeilingExceeded(f"the ceiling may not be raised above ${CEILING:.2f}")
    total = sum(worst.values())
    if total > ceiling:
        raise CeilingExceeded(f"the worst case of the run, ${total:.4f}, is above the ceiling of ${ceiling:.2f}")
    return total


# --------------------------------------------------------------------------- read

@dataclass
class BlockReport:
    block: str
    products: int
    input_tokens: int = 0
    input_counted: bool = False
    worst_case: float = 0.0
    output_tokens: int = 0
    usage: dict = field(default_factory=dict)
    cost: float = 0.0
    seconds: float = 0.0
    stop_reason: str = ""
    outcome: str = ""  # estimated, counted, ok, failed
    why: str = ""
    groups: dict = field(default_factory=dict)


def run_read(args, client=None, log=print) -> dict:
    prices = load_prices(Path(args.prices))
    if args.model not in prices["models"]:
        raise SystemExit(f"No price for {args.model!r} in {args.prices}")
    system = Path(args.prompt).read_text(encoding="utf-8")
    src, out = Path(args.blocks), Path(args.out)
    names = args.only or sorted(p.stem.removeprefix("blok-") for p in src.glob("blok-*.csv"))
    blocks = {n: read_block(src / f"blok-{n}.csv") for n in names}
    requests = {n: build_request(n, t, k, system, model=args.model, effort=args.effort, max_tokens=args.max_tokens)
                for n, (t, k) in blocks.items()}
    mode = "live" if args.live else "count" if args.count else "estimate"
    if mode != "estimate" and client is None:
        client = AnthropicClient()

    reports = {n: BlockReport(block=n, products=len(blocks[n][1])) for n in names}
    for n, req in requests.items():
        r = reports[n]
        if mode == "estimate":
            r.input_tokens = math.ceil(len(json.dumps(req, ensure_ascii=False)) / CHARS_PER_TOKEN)
            r.outcome = "estimated"
        else:
            r.input_tokens, r.input_counted, r.outcome = client.count(req), True, "counted"
        r.worst_case = worst_case(r.input_tokens, args.max_tokens, args.model, prices)
    worst = {n: r.worst_case for n, r in reports.items()}
    out.mkdir(parents=True, exist_ok=True)
    report = {"mode": mode, "model": args.model, "effort": args.effort, "thinking": "adaptive",
              "max_tokens": args.max_tokens, "ceiling": args.ceiling, "batch": False,
              "prices": {"source": prices.get("source"), "read": str(prices.get("read"))},
              "worst_case": round(sum(worst.values()), 4), "spent": 0.0, "stopped": ""}
    try:
        check_ceiling(worst, args.ceiling)
    except CeilingExceeded as e:
        report["stopped"] = f"nothing sent: {e}"

    if mode == "live" and not report["stopped"]:
        (out / "raw").mkdir(exist_ok=True)

        def one(n):
            start = time.monotonic()
            try:
                reply = client.send(requests[n])
            except Exception as e:  # noqa: BLE001 - the block fails, the other goes on
                return n, None, f"{type(e).__name__}: {e}", time.monotonic() - start
            return n, reply, "", time.monotonic() - start

        with ThreadPoolExecutor(max_workers=len(requests)) as pool:
            done = list(pool.map(one, names))
        for n, reply, error, seconds in done:
            r = reports[n]
            r.seconds = round(seconds, 1)
            if reply is None:
                r.outcome, r.why = "failed", error
                continue
            r.usage, r.stop_reason = reply.usage, reply.stop_reason
            r.output_tokens = reply.usage.get("output_tokens", 0)
            r.cost = round(cost(reply.usage, args.model, prices), 4)
            (out / "raw" / f"blok-{n}.json").write_text(reply.text, encoding="utf-8")
            rows, why = check_reply(blocks[n][1], reply.text, reply.stop_reason)
            if rows is None:
                r.outcome, r.why = "failed", why
                continue
            write_outcome(out / f"blok-{n}.csv", rows)
            r.outcome = "ok"
            r.groups = dict(sorted(collections.Counter(row["group"] for row in rows).items()))
        report["spent"] = round(sum(r.cost for r in reports.values()), 4)

    report["blocks"] = [asdict(r) for r in reports.values()]
    (out / "report.json").write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    text = summary(report)
    (out / "report.md").write_text(text, encoding="utf-8")
    log(text)
    return report


def summary(report: dict) -> str:
    lines = [f"Mode: {report['mode']}. Model {report['model']}, effort {report['effort']}, thinking "
             f"{report['thinking']}, max_tokens {report['max_tokens']}, direct requests (no batch).",
             f"Worst case of the run: ${report['worst_case']:.4f}; ceiling ${report['ceiling']:.2f}.", ""]
    if report["stopped"]:
        lines += [f"STOPPED: {report['stopped']}", ""]
    lines += ["| block | products | input tokens | output tokens | cost | seconds | stop reason | outcome |",
              "|---|---|---|---|---|---|---|---|"]
    for b in report["blocks"]:
        tokens = f"{b['input_tokens']}" + ("" if b["input_counted"] else " (estimate)")
        outcome = b["outcome"] + (f": {b['why']}" if b["why"] else "")
        lines.append(f"| {b['block']} | {b['products']} | {tokens} | {b['output_tokens']} | ${b['cost']:.4f} | "
                     f"{b['seconds']} | {b['stop_reason']} | {outcome} |")
    if report["mode"] == "live":
        lines += ["", f"Spent: ${report['spent']:.4f}."]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- the command line

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("blocks", help="cut products/ into blocks")
    b.add_argument("--root", default=str(REPO), help="the folder that holds products/")
    b.add_argument("--out", required=True)
    b.add_argument("--only", nargs="*", help="only these blocks, such as 05 07")
    r = sub.add_parser("read", help="read blocks with the API (without a switch: an estimate only)")
    r.add_argument("--blocks", required=True, help="the folder with blok-NN.csv")
    r.add_argument("--only", nargs="*", help="only these blocks, such as 05 07")
    r.add_argument("--out", required=True)
    switch = r.add_mutually_exclusive_group()
    switch.add_argument("--count", action="store_true", help="count the input tokens with the API (free)")
    switch.add_argument("--live", action="store_true", help="send the requests (costs money)")
    r.add_argument("--model", default=MODEL)
    r.add_argument("--effort", default=EFFORT, choices=["low", "medium", "high", "xhigh", "max"])
    r.add_argument("--max-tokens", type=int, default=MAX_TOKENS)
    r.add_argument("--ceiling", type=float, default=CEILING, help=f"dollars; at most {CEILING:.2f}")
    r.add_argument("--prompt", default=str(PROMPT))
    r.add_argument("--prices", default=str(PRICES))
    args = ap.parse_args(argv)
    if args.cmd == "blocks":
        counts = write_blocks(Path(args.root), Path(args.out), args.only)
        print(" ".join(f"{n}:{c}" for n, c in counts.items()))
        return 0
    report = run_read(args)
    if report["stopped"]:
        return 2
    return 1 if any(b["outcome"] == "failed" for b in report["blocks"]) else 0


if __name__ == "__main__":
    sys.exit(main())
