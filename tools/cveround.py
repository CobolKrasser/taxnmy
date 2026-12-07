#!/usr/bin/env python3
"""The answers to the question of the second CVE round (tools/prompts/cve-products.md), checked by
code and turned into one outcome per name. The question comes from `tools/importer.py cna`: per group
a CSV with one row per product name of a vendor CNA. A session answers per name who the publisher
is, which product the name stands for, whether TAX has that product, and its kind. The CVE record is
the source of the name and the kind; no page is read here and no model is called.

Per name one outcome with a reason:

    existing   the name is a product TAX has, or a version, edition or spelling of it: `existing`
               names a key that TAX has, of the publisher of the answer
    new        the name becomes a new product: the first name of its product (the name that is the
               product name, else the one with the most records)
    alias      the name is another name of a new product of the same answer: a version, an edition,
               another spelling or a model of it
    apart      no answer, no product named, a kind outside the three, a key of a product that TAX
               does not have or of another publisher, no key can be made of publisher and product, or
               the key it makes is in TAX already (the answer did not name that product)

The publisher of an answer is looked up in TAX on key and alias, then on its name; a name TAX does
not know is a new publisher. The rules name no brand and no product (TG4).

    python tools/cveround.py check --question large.csv --answers run1.jsonl --out OUT
    python tools/cveround.py compare --question large.csv --answers run1.jsonl run2.jsonl run3.jsonl

`check` writes OUT/outcomes.csv (one row per name, for referee/import/) and OUT/report.md: the count
per outcome and per reason, publishers found and new, new products whose name stands on a product
in TAX already, and the records without a version per kind. `compare` counts the names that get the
same answer in every run.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import census  # noqa: E402
import keyrule  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KINDS = ("device", "operating-system", "software")
OUTCOME_HEAD = ("cna", "name", "outcome", "reason", "publisher", "publisher_in_tax", "product", "key", "kind",
                "records", "without_version")


def read_question(path: Path) -> list[dict]:
    with Path(path).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter=";"))


def read_answers(path: Path) -> dict[tuple[str, str], dict]:
    """(cna, name) -> the answer; a line that is no JSON object is skipped, a later answer wins."""
    out = {}
    for line in Path(path).read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            a = json.loads(line)
        except ValueError:
            continue
        if isinstance(a, dict):
            out[(str(a.get("cna", "")), str(a.get("name", "")))] = a
    return out


class Data:
    """The product keys of TAX, per publisher, and every product name folded."""

    def __init__(self, root: Path = ROOT):
        self.tax = census.Tax(root)
        self.keys: dict[str, str] = {}             # product key or alias -> product key
        self.owner: dict[str, str] = {}            # product key -> its publisher (a brand may lead the key)
        self.names: dict[str, set] = defaultdict(set)  # folded name -> product keys
        for path in sorted((root / "products").glob("*/*.yaml")):
            p = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            key = p.get("key")
            if not isinstance(key, str):
                continue
            self.owner[key] = p.get("publisher") or key.split("/")[0]
            for k in [key, *(p.get("aliases") or [])]:
                self.keys.setdefault(str(k), key)
            for n in [p.get("name", ""), key.split("/")[-1], *(str(a).split("/")[-1] for a in p.get("aliases") or [])]:
                if census.fold(n):
                    self.names[census.fold(n)].add(key)

    def publisher(self, name: str) -> tuple[str, bool]:
        """(key, TAX has it): first on key and alias, then on the name; else the key of a new one."""
        name = (name or "").strip()
        if not name:
            return "", False
        found = self.tax.key_of(name) or self.tax.publisher([name])
        if found:
            return found, True
        try:
            return keyrule.publisher_part(name), False
        except keyrule.KeyRuleError:
            return "", False


def outcomes(question: list[dict], answers: dict, data: Data) -> list[dict]:
    rows = []
    for q in question:
        a = answers.get((q["cna"], q["name"]))
        row = {"cna": q["cna"], "name": q["name"], "outcome": "apart", "reason": "", "publisher": "",
               "publisher_in_tax": "", "product": "", "key": "", "kind": "",
               "records": int(q.get("records") or 0), "without_version": int(q.get("without_version") or 0)}
        rows.append(row)
        if a is None:
            row["reason"] = "no answer"
            continue
        pub, known = data.publisher(str(a.get("publisher") or ""))
        product, existing = str(a.get("product") or "").strip(), str(a.get("existing") or "").strip()
        kind = str(a.get("kind") or "").strip()
        row.update(publisher=pub, publisher_in_tax="yes" if known else "no", product=product,
                   kind=kind if kind in KINDS else "")
        if not pub:
            row["reason"] = "no publisher"
        elif existing:
            key = data.keys.get(existing)
            if not key:
                row["reason"] = f"the existing key is not in TAX: {existing}"
            elif data.owner[key] != pub:
                row["reason"] = f"the existing key is of another publisher: {key}"
            else:
                row.update(outcome="existing", key=key, reason=str(a.get("reason") or ""))
            continue
        elif not product:
            row["reason"] = "no product: " + str(a.get("reason") or "")
        elif kind not in KINDS:
            row["reason"] = f"no kind of the three: {kind or 'empty'}"
        else:
            try:
                key = keyrule.make_key(pub, product)
            except keyrule.KeyRuleError as exc:
                row["reason"] = f"no key: {exc}"
                continue
            if key in data.keys:
                row.update(key=key, reason=f"the key is in TAX already: {data.keys[key]}")
            else:
                row.update(outcome="new", key=key, reason=str(a.get("reason") or ""))
    # One new product per key: the name that is the product name, else the one with the most records.
    by_key = defaultdict(list)
    for row in rows:
        if row["outcome"] == "new":
            by_key[row["key"]].append(row)
    for key, group in by_key.items():
        first = max(group, key=lambda r: (census.fold(r["name"]) == census.fold(r["product"]), r["records"]))
        for row in group:
            if row is not first:
                row["outcome"] = "alias"
    return rows


def numbers(rows: list[dict], data: Data) -> dict:
    new = [r for r in rows if r["outcome"] == "new"]
    pubs = {(r["publisher"], r["publisher_in_tax"]) for r in rows if r["publisher"]}
    kinds = defaultdict(Counter)
    for r in rows:
        kinds[r["kind"] or "none"]["records"] += r["records"]
        kinds[r["kind"] or "none"]["without_version"] += r["without_version"]
    return {
        "outcome": dict(Counter(r["outcome"] for r in rows)),
        "apart": dict(Counter(r["reason"].split(":")[0] for r in rows if r["outcome"] == "apart")),
        "publishers_found": sum(1 for _, k in pubs if k == "yes"),
        "publishers_new": sum(1 for _, k in pubs if k == "no"),
        "new_named_in_tax": sorted(r["key"] for r in new if data.names.get(census.fold(r["product"]))),
        "kinds": {k: dict(v) for k, v in sorted(kinds.items())},
    }


def report(n: dict, names: int) -> str:
    lines = [f"# The answers: {names} names", "", "| outcome | names |", "|---|---:|"]
    lines += [f"| {k} | {v} |" for k, v in sorted(n["outcome"].items())]
    if n["apart"]:
        lines += ["", "| apart, reason | names |", "|---|---:|"] + [f"| {k} | {v} |" for k, v in sorted(n["apart"].items())]
    lines += ["", f"Publishers: {n['publishers_found']} found on key, alias or name; {n['publishers_new']} new.", "",
              f"New products whose name stands on a product in TAX: {len(n['new_named_in_tax'])}"
              + (" (" + ", ".join(n["new_named_in_tax"]) + ")" if n["new_named_in_tax"] else ""), "",
              "| kind | records | without a version |", "|---|---:|---:|"]
    lines += [f"| {k} | {v.get('records', 0)} | {v.get('without_version', 0)} |" for k, v in n["kinds"].items()]
    return "\n".join(lines) + "\n"


def check(question: Path, answers: Path, out: Path, root: Path = ROOT) -> dict:
    data = Data(root)
    q = read_question(question)
    rows = outcomes(q, read_answers(answers), data)
    n = numbers(rows, data)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "outcomes.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, OUTCOME_HEAD, delimiter=";", lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
    text = report(n, len(q))
    (out / "report.md").write_text(text, encoding="utf-8")
    return {"rows": rows, "numbers": n, "report": text}


def compare(question: Path, runs: list[Path], root: Path = ROOT) -> dict:
    """The names whose outcome, publisher, key and kind are the same in every run."""
    data = Data(root)
    q = read_question(question)
    per_run = [outcomes(q, read_answers(r), data) for r in runs]
    same = sum(1 for rows in zip(*per_run)
               if len({(r["outcome"], r["publisher"], r["key"], r["kind"]) for r in rows}) == 1)
    return {"names": len(q), "runs": len(runs), "same": same}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    c = sub.add_parser("check")
    c.add_argument("--question", required=True)
    c.add_argument("--answers", required=True)
    c.add_argument("--out", required=True)
    m = sub.add_parser("compare")
    m.add_argument("--question", required=True)
    m.add_argument("--answers", nargs="+", required=True)
    args = p.parse_args(argv)
    if args.command == "check":
        print(check(Path(args.question), Path(args.answers), Path(args.out))["report"])
    else:
        r = compare(Path(args.question), [Path(a) for a in args.answers])
        print(f"{r['same']} of {r['names']} names the same in {r['runs']} runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
