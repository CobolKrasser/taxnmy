#!/usr/bin/env python3
"""The full model reading of TAX-102, in ten parts, as Message Batches.

    python tools/modelreading.py blocks --root DATA --out BLOCKS [--part N]
    python tools/modelreading.py plan    --blocks BLOCKS --ledger LEDGER --out OUT [--part N]
    python tools/modelreading.py submit  --blocks BLOCKS --ledger LEDGER --new NEW --out OUT --part N
    python tools/modelreading.py collect --blocks BLOCKS --ledger LEDGER --new NEW --out OUT --part N [--wait S]

`blocks` cuts every product of products/ into consecutive blocks of 400, sorted by publisher and
then by product: blok-001 to blok-184 on commit 7f04d480f. Parts 1 to 9 hold 20 blocks each,
part 10 the rest.

The question, the request and the check of a reply are those of the proof (tools/modelread.py):
claude-sonnet-5-5, effort high, adaptive thinking, 40,000 output tokens, the same schema.

`plan` sends nothing and needs no key: per part the blocks, the blocks already read, the
estimated input tokens, the worst case, and what is left of the ceiling.

`submit` sends the blocks of one part that have no outcome yet as one batch, after the worst case
of that batch is checked against CEILING together with everything the ledger already holds. It
records the id of the batch in NEW before anything waits. If the ledger holds a batch of this part
that was not collected, it sends nothing.

`collect` fetches the outcome of every open batch of the part, waiting at most --wait seconds for
it. A batch that has not ended stays open in the ledger; the next start of the part collects it.

The ledger is a set of JSON lines files, one per run (an artifact model-read-ledger-<run>, or a
copy committed under referee/model-read-ledger/). Every run reads them all. What is spent is the
cost of every collected batch plus the worst case of every open one. The ceiling is in code.

The key is read by the SDK from ANTHROPIC_API_KEY; this script never reads, writes or logs it.
"""

from __future__ import annotations

import argparse
import collections
import csv
import json
import math
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "tools"))
from modelread import (  # noqa: E402
    BLOCK_HEADER, EFFORT, MAX_TOKENS, MODEL, PRICES, PROMPT, Reply, block_row, build_request, check_reply,
    read_block, write_outcome,
)
from referee import cost, input_price, load_prices, output_price  # noqa: E402

READING_COMMIT = "7f04d480ffbfdc24452f29e0644c98fcf20a0ff6"  # the products of both readings (TAX-102)
CEILING = 32.00  # dollars: every part and every repeat of the reading together; a hard limit
BLOCK_SIZE = 400
PART_SIZE = 20  # blocks per part
PARTS = 10
CHARS_PER_TOKEN = 1.9  # the estimate without the API; the proof counted 1.93 characters a token
CUSTOM_ID = "blok-{}"


def now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


# --------------------------------------------------------------------------- blocks and parts

def reading_files(root: Path) -> list[Path]:
    """Every product file, sorted by publisher and then by product."""
    return sorted((root / "products").glob("*/*.yaml"), key=lambda f: (f.parent.name, f.stem))


def block_name(i: int) -> str:
    return f"{i:03d}"


def part_of(name: str) -> int:
    return min(PARTS, (int(name) - 1) // PART_SIZE + 1)


def part_names(part: int, total: int) -> list[str]:
    """The blocks of a part. Parts 1 to 9 hold PART_SIZE blocks, part 10 the rest."""
    if not 1 <= part <= PARTS:
        raise SystemExit(f"No part {part}; there are 1 to {PARTS}")
    return [block_name(i) for i in range(1, total + 1) if part_of(block_name(i)) == part]


def write_blocks(root: Path, out: Path, part: int | None = None) -> dict[str, int]:
    files = reading_files(root)
    total = math.ceil(len(files) / BLOCK_SIZE)
    if total > PARTS * PART_SIZE:
        raise SystemExit(f"{total} blocks do not fit in {PARTS} parts of {PART_SIZE}")
    wanted = set(part_names(part, total)) if part else None
    out.mkdir(parents=True, exist_ok=True)
    counts = {}
    for i in range(total):
        name = block_name(i + 1)
        if wanted is not None and name not in wanted:
            continue
        chunk = files[i * BLOCK_SIZE:(i + 1) * BLOCK_SIZE]
        with (out / f"blok-{name}.csv").open("w", newline="", encoding="utf-8") as h:
            w = csv.writer(h, delimiter=";")
            w.writerow(BLOCK_HEADER)
            for f in chunk:
                w.writerow(block_row(f))
        counts[name] = len(chunk)
    (out / "blocks.json").write_text(json.dumps({"commit_files": len(files), "blocks": total}) + "\n")
    return counts


def available_blocks(folder: Path) -> list[str]:
    return sorted(p.stem.removeprefix("blok-") for p in folder.glob("blok-*.csv"))


def total_blocks(folder: Path) -> int:
    meta = folder / "blocks.json"
    if not meta.exists():
        raise SystemExit(f"{meta} is missing: cut the blocks with `blocks` first")
    return json.loads(meta.read_text())["blocks"]


# --------------------------------------------------------------------------- the ledger

class Ledger:
    """Every batch of the reading: submitted (with its worst case) and collected (with its cost)."""

    def __init__(self, events: list[dict]):
        self.events = events

    @classmethod
    def load(cls, *folders: Path) -> "Ledger":
        events = []
        for folder in folders:
            if folder and folder.exists():
                for f in sorted(folder.rglob("*.jsonl")):
                    events += [json.loads(line) for line in f.read_text(encoding="utf-8").splitlines() if line.strip()]
        seen, unique = set(), []
        for e in events:  # a run's file may be gathered twice (artifact and committed copy)
            k = (e["event"], e["batch"])
            if k not in seen:
                seen.add(k)
                unique.append(e)
        return cls(unique)

    def submitted(self) -> dict[str, dict]:
        return {e["batch"]: e for e in self.events if e["event"] == "submitted"}

    def collected(self) -> dict[str, dict]:
        return {e["batch"]: e for e in self.events if e["event"] == "collected"}

    def open_batches(self, part: int | None = None) -> list[dict]:
        done = self.collected()
        return [e for b, e in self.submitted().items() if b not in done and (part is None or e["part"] == part)]

    def spent(self) -> float:
        """The cost of every collected batch plus the worst case of every open one."""
        return round(sum(e["cost"] for e in self.collected().values())
                     + sum(e["worst_case"] for e in self.open_batches()), 6)

    def done_blocks(self) -> dict[str, str]:
        """Blocks with an outcome: block -> the artifact that holds it."""
        out = {}
        for e in self.collected().values():
            for name, b in e["blocks"].items():
                if b["outcome"] == "ok":
                    out[name] = e.get("artifact", "")
        return out


def append_event(new: Path, event: dict) -> None:
    new.mkdir(parents=True, exist_ok=True)
    with (new / "ledger.jsonl").open("a", encoding="utf-8") as h:
        h.write(json.dumps(event, sort_keys=True) + "\n")


# --------------------------------------------------------------------------- prices

def worst_case(input_tokens: int, prices: dict, max_tokens: int = MAX_TOKENS) -> float:
    """What one request in a batch can cost at most: its input with margin and all of max_tokens
    as output (thinking is billed as output), at the batch price."""
    return ((input_tokens * 1.05 + 100) * input_price(MODEL, prices, batch=True)
            + max_tokens * output_price(MODEL, prices, batch=True))


class CeilingExceeded(Exception):
    pass


def check_ceiling(spent: float, worst: float, ceiling: float = CEILING) -> float:
    """What is left after this batch, or CeilingExceeded."""
    if spent + worst > ceiling:
        raise CeilingExceeded(f"${spent:.4f} spent or reserved plus a worst case of ${worst:.4f} is more than "
                              f"the ceiling of ${ceiling:.2f}")
    return ceiling - spent - worst


def estimate_tokens(request: dict) -> int:
    return math.ceil(len(json.dumps(request, ensure_ascii=False)) / CHARS_PER_TOKEN)


# --------------------------------------------------------------------------- the API

class BatchClient:
    """The Message Batches API. The SDK reads the key from ANTHROPIC_API_KEY."""

    def __init__(self):
        import anthropic  # only for submit and collect

        self._client = anthropic.Anthropic()

    def count(self, request: dict) -> int:
        fields = {k: request[k] for k in ("model", "system", "messages", "thinking", "output_config")}
        return self._client.messages.count_tokens(**fields).input_tokens

    def submit(self, requests: list[tuple[str, dict]]) -> str:
        # No retry by the client: a retry after a lost answer would create, and pay, a second batch.
        batches = self._client.with_options(max_retries=0).messages.batches
        return batches.create(requests=[{"custom_id": cid, "params": r} for cid, r in requests]).id

    def recent(self, since: float, size: int) -> list[str]:
        """Batches created since `since` (epoch seconds) with `size` requests: after a submit whose
        answer was lost, the batch it may still have created."""
        out = []
        for b in self._client.messages.batches.list(limit=20):
            if b.created_at.timestamp() < since:
                break
            counts = b.request_counts
            if sum((counts.processing, counts.succeeded, counts.errored, counts.canceled, counts.expired)) == size:
                out.append(b.id)
        return out

    def status(self, batch_id: str) -> str:
        return self._client.messages.batches.retrieve(batch_id).processing_status

    def results(self, batch_id: str):
        """(custom_id, Reply) for a request that succeeded; (custom_id, why) for one that did not."""
        for item in self._client.messages.batches.results(batch_id):
            if item.result.type == "succeeded":
                msg = item.result.message
                usage = {k: getattr(msg.usage, k, 0) or 0 for k in
                         ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens", "output_tokens")}
                text = "".join(b.text for b in msg.content if b.type == "text")
                yield item.custom_id, Reply(text=text, stop_reason=msg.stop_reason or "", usage=usage, model=msg.model)
            else:
                error = getattr(getattr(getattr(item.result, "error", None), "error", None), "type", "") or ""
                yield item.custom_id, f"{item.result.type}{': ' + error if error else ''}"


# --------------------------------------------------------------------------- plan, submit, collect

def settings() -> dict:
    return {"model": MODEL, "effort": EFFORT, "thinking": "adaptive", "max_tokens": MAX_TOKENS, "message_batches": True,
            "commit": READING_COMMIT, "ceiling": CEILING}


def requests_of(folder: Path, names: list[str]) -> dict[str, tuple[dict, list[str]]]:
    system = PROMPT.read_text(encoding="utf-8")
    out = {}
    for n in names:
        text, keys = read_block(folder / f"blok-{n}.csv")
        out[n] = (build_request(n, text, keys, system), keys)
    return out


def plan(args, log=print) -> dict:
    prices = load_prices(Path(args.prices))
    folder, ledger = Path(args.blocks), Ledger.load(Path(args.ledger))
    total, have = total_blocks(folder), set(available_blocks(folder))
    done = ledger.done_blocks()
    spent = ledger.spent()
    rows = []
    for part in ([args.part] if args.part else range(1, PARTS + 1)):
        names = part_names(part, total)
        missing = [n for n in names if n not in have]
        if missing:
            raise SystemExit(f"Part {part}: no block file for {', '.join(missing)}")
        todo = [n for n in names if n not in done]
        reqs = requests_of(folder, todo)
        tokens = sum(estimate_tokens(r) for r, _ in reqs.values())
        worst = sum(worst_case(estimate_tokens(r), prices) for r, _ in reqs.values())
        rows.append({"part": part, "blocks": len(names), "done": len(names) - len(todo), "to_send": len(todo),
                     "products": sum(len(k) for _, k in reqs.values()), "input_tokens": tokens,
                     "worst_case": round(worst, 4), "open_batches": len(ledger.open_batches(part)),
                     "fits": spent + worst <= CEILING})
    report = {"mode": "plan", **settings(), "blocks_total": total, "spent": spent,
              "left": round(CEILING - spent, 4), "parts": rows}
    Path(args.out).mkdir(parents=True, exist_ok=True)
    (Path(args.out) / "plan.json").write_text(json.dumps(report, indent=1) + "\n")
    text = plan_text(report)
    (Path(args.out) / "plan.md").write_text(text)
    log(text)
    return report


def plan_text(r: dict) -> str:
    lines = [settings_line(r), f"{r['blocks_total']} blocks. Spent or reserved: ${r['spent']:.4f}; left of the "
             f"ceiling of ${r['ceiling']:.2f}: ${r['left']:.4f}. Input tokens are estimated (no API).", "",
             "| part | blocks | read | to send | products | input tokens (estimate) | worst case | open batches | "
             "fits now |", "|---|---|---|---|---|---|---|---|---|"]
    for p in r["parts"]:
        lines.append(f"| {p['part']} | {p['blocks']} | {p['done']} | {p['to_send']} | {p['products']} | "
                     f"{p['input_tokens']} | ${p['worst_case']:.4f} | {p['open_batches']} | "
                     f"{'yes' if p['fits'] else 'no'} |")
    return "\n".join(lines) + "\n"


def settings_line(r: dict) -> str:
    return (f"Model {r['model']}, effort {r['effort']}, thinking {r['thinking']}, max_tokens {r['max_tokens']}, "
            f"as a batch. Products of commit {r['commit'][:9]}.")


def submit(args, client=None, log=print, clock=time.time) -> dict:
    prices = load_prices(Path(args.prices))
    folder, new = Path(args.blocks), Path(args.new)
    ledger = Ledger.load(Path(args.ledger), new)
    part, total = args.part, total_blocks(folder)
    names = part_names(part, total)
    report = {"mode": "submit", **settings(), "part": part, "run": args.run, "batch": "", "stopped": ""}
    open_ = ledger.open_batches(part)
    done = ledger.done_blocks()
    todo = [n for n in names if n not in done]
    if open_:
        report["stopped"] = f"batch {', '.join(e['batch'] for e in open_)} of part {part} is still open: collect it first"
    elif not todo:
        report["stopped"] = f"every block of part {part} has an outcome; nothing to send"
    if report["stopped"]:
        return finish(report, ledger, args, log)
    client = client or BatchClient()
    reqs = requests_of(folder, todo)
    counted = {n: client.count(r) for n, (r, _) in reqs.items()}
    worst = round(sum(worst_case(t, prices) for t in counted.values()), 6)
    report.update(blocks=todo, input_tokens=sum(counted.values()), worst_case=worst)
    try:
        check_ceiling(ledger.spent(), worst)
    except CeilingExceeded as e:
        report["stopped"] = f"nothing sent: {e}"
        return finish(report, ledger, args, log)
    batch_requests = [(CUSTOM_ID.format(n), r) for n, (r, _) in reqs.items()]
    started = clock()
    try:
        ids = [client.submit(batch_requests)]
        confirmed = True
    except Exception as e:  # noqa: BLE001 - the answer may be lost after the batch was made
        ids = client.recent(started - 5, len(batch_requests))
        confirmed = False
        report["error"] = f"{type(e).__name__}: {e}"
    for batch_id in ids:
        event = {"event": "submitted", "batch": batch_id, "part": part, "run": args.run, "at": now(),
                 "blocks": todo, "worst_case": worst, "input_tokens": counted, "confirmed": confirmed,
                 "settings": settings()}
        append_event(new, event)
        ledger.events.append(event)
    report["batch"] = ", ".join(ids)
    if not confirmed:
        report["stopped"] = (f"the submit failed ({report['error']}); "
                             + (f"recorded {report['batch']} as open, to collect" if ids else "no batch was made"))
    log(f"Batch {report['batch'] or '(none)'} of part {part}: {len(todo)} blocks, worst case ${worst:.4f}.")
    return finish(report, ledger, args, log)


def collect(args, client=None, log=print, sleep=time.sleep, clock=time.monotonic) -> dict:
    prices = load_prices(Path(args.prices))
    folder, new, out = Path(args.blocks), Path(args.new), Path(args.out)
    ledger = Ledger.load(Path(args.ledger), new)
    part = args.part
    report = {"mode": "collect", **settings(), "part": part, "run": args.run, "stopped": "", "batches": []}
    open_ = ledger.open_batches(part)
    if not open_:
        report["stopped"] = f"no open batch of part {part}"
        return finish(report, ledger, args, log)
    client = client or BatchClient()
    deadline = clock() + args.wait
    for sub in open_:
        batch_id = sub["batch"]
        status = client.status(batch_id)
        while status != "ended" and clock() < deadline:
            sleep(min(30, max(0, deadline - clock())))
            status = client.status(batch_id)
        if status != "ended":
            report["batches"].append({"batch": batch_id, "status": status})
            continue
        blocks, keys = {}, {}
        for n in sub["blocks"]:
            keys[n] = read_block(folder / f"blok-{n}.csv")[1]
        out.mkdir(parents=True, exist_ok=True)
        for cid, res in client.results(batch_id):
            n = cid.removeprefix("blok-")
            if n not in keys:
                continue  # not a request of this batch as recorded
            if isinstance(res, str):
                blocks[n] = {"outcome": "failed", "why": res, "usage": {}, "cost": 0.0, "stop_reason": ""}
                continue
            c = round(cost(res.usage, MODEL, prices, batch=True), 6)
            (out / "raw").mkdir(exist_ok=True)
            (out / "raw" / f"blok-{n}.json").write_text(res.text, encoding="utf-8")
            rows, why = check_reply(keys[n], res.text, res.stop_reason)
            b = {"outcome": "ok" if rows is not None else "failed", "why": why, "usage": res.usage, "cost": c,
                 "stop_reason": res.stop_reason, "model": res.model}
            if rows is not None:
                write_outcome(out / f"blok-{n}.csv", rows)
                b["groups"] = dict(sorted(collections.Counter(r["group"] for r in rows).items()))
            blocks[n] = b
        for n in keys:
            blocks.setdefault(n, {"outcome": "failed", "why": "no result in the batch", "usage": {}, "cost": 0.0,
                                  "stop_reason": ""})
        event = {"event": "collected", "batch": batch_id, "part": part, "run": args.run, "at": now(),
                 "artifact": args.artifact, "cost": round(sum(b["cost"] for b in blocks.values()), 6),
                 "blocks": blocks}
        append_event(new, event)
        ledger.events.append(event)
        report["batches"].append({"batch": batch_id, "status": "ended", "cost": event["cost"], "blocks": blocks})
    return finish(report, ledger, args, log)


def finish(report: dict, ledger: Ledger, args, log) -> dict:
    report["spent"] = ledger.spent()
    report["left"] = round(CEILING - report["spent"], 4)
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{report['mode']}.json").write_text(json.dumps(report, indent=1) + "\n")
    text = run_text(report)
    (out / f"{report['mode']}.md").write_text(text)
    log(text)
    return report


def run_text(r: dict) -> str:
    lines = [f"{r['mode'].capitalize()}, part {r['part']}. " + settings_line(r)]
    if r.get("batch"):
        lines.append(f"Batch: {r['batch']} ({len(r.get('blocks', []))} blocks, worst case ${r['worst_case']:.4f}).")
    if r["stopped"]:
        lines.append(f"STOPPED: {r['stopped']}")
    for b in r.get("batches", []):
        if b["status"] != "ended":
            lines.append(f"Batch {b['batch']} is {b['status']}: start part {r['part']} again to collect it.")
            continue
        lines += ["", f"Batch {b['batch']}: ${b['cost']:.4f}.", "",
                  "| block | outcome | input tokens | output tokens | cost | stop reason |", "|---|---|---|---|---|---|"]
        for n, x in sorted(b["blocks"].items()):
            outcome = x["outcome"] + (f": {x['why']}" if x["why"] else "")
            lines.append(f"| {n} | {outcome} | {x['usage'].get('input_tokens', 0)} | "
                         f"{x['usage'].get('output_tokens', 0)} | ${x['cost']:.4f} | {x['stop_reason']} |")
    lines += ["", f"The reading so far, spent or reserved: ${r['spent']:.4f}; left of ${r['ceiling']:.2f}: "
              f"${r['left']:.4f}."]
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------- the command line

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("blocks", help="cut products/ into the blocks of the reading")
    b.add_argument("--root", required=True, help="the folder that holds products/")
    b.add_argument("--out", required=True)
    b.add_argument("--part", type=int)
    for name in ("plan", "submit", "collect"):
        p = sub.add_parser(name)
        p.add_argument("--blocks", required=True)
        p.add_argument("--ledger", required=True, help="the folder with the gathered ledger files")
        p.add_argument("--out", required=True)
        p.add_argument("--part", type=int, required=name != "plan")
        p.add_argument("--prices", default=str(PRICES))
        if name != "plan":
            p.add_argument("--new", required=True, help="the folder for this run's ledger file")
            p.add_argument("--run", default="local")
        if name == "collect":
            p.add_argument("--wait", type=float, default=0, help="seconds to wait for a batch to end")
            p.add_argument("--artifact", default="", help="the artifact that will hold the outcome")
    args = ap.parse_args(argv)
    if args.cmd == "blocks":
        counts = write_blocks(Path(args.root), Path(args.out), args.part)
        print(f"{len(counts)} blocks, {sum(counts.values())} products")
        return 0
    if args.part is not None:
        part_names(args.part, PARTS * PART_SIZE)  # refuses a part that does not exist
    report = {"plan": plan, "submit": submit, "collect": collect}[args.cmd](args)
    if args.cmd == "plan":
        return 0
    if args.cmd == "submit" and report["stopped"].startswith(("nothing sent", "the submit failed")):
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
