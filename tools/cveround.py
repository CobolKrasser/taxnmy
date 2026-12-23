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
import re
import sys
from collections import Counter, defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import census  # noqa: E402
import keyrule  # noqa: E402
import lint  # noqa: E402
import models  # noqa: E402
import sites  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KINDS = ("device", "operating-system", "software")
SERVICE = ("no", "consumer", "provider")  # TP6: who decides which version of a service runs
OUTCOME_HEAD = ("cna", "name", "outcome", "reason", "publisher", "publisher_in_tax", "product", "key", "kind",
                "alias", "records", "without_version", "record", "publisher_name", "service")
MAX_FILES = 2000  # files in one pull request
PAGE = sites.value("fillers")["cve"]  # the page of a CVE record (referee/sites.yaml, TG4)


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
        self.aliases: dict[str, list] = defaultdict(list)  # product key -> its aliases and the earlier keys of its parts
        for path in sorted((root / "products").glob("*/*.yaml")):
            p = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
            key = p.get("key")
            if not isinstance(key, str):
                continue
            self.owner[key] = p.get("publisher") or key.split("/")[0]
            for k in [key, *models.other_keys(p)]:
                self.keys.setdefault(str(k), key)
            self.aliases[key] = [str(a) for a in models.other_keys(p)]
            for n in [p.get("name", ""), key.split("/")[-1], *(a.split("/")[-1] for a in self.aliases[key])]:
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
               "publisher_in_tax": "", "product": "", "key": "", "kind": "", "alias": "",
               "records": int(q.get("records") or 0), "without_version": int(q.get("without_version") or 0),
               "record": q.get("record") or "", "publisher_name": "", "service": ""}
        rows.append(row)
        if a is None:
            row["reason"] = "no answer"
            continue
        pub, known = data.publisher(str(a.get("publisher") or ""))
        product, existing = str(a.get("product") or "").strip(), str(a.get("existing") or "").strip()
        kind = str(a.get("kind") or "").strip()
        service = str(a.get("service") or "").strip().lower()
        row["service"] = service if service in SERVICE else ""
        row.update(publisher=pub, publisher_in_tax="yes" if known else "no", product=product,
                   kind=kind if kind in KINDS else "", publisher_name=str(a.get("publisher") or "").strip())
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
        elif service == "provider":
            # TP6: a service whose provider decides which version runs is no product, whatever name is given.
            row["reason"] = "no product: TP6, the provider decides the version: " + str(a.get("reason") or "")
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
            if keyrule.key_problems(key):
                row["reason"] = "no key: " + "; ".join(keyrule.key_problems(key))
                continue
            named = data.names.get(census.fold(product))
            if key in data.keys:
                row.update(key=key, reason=f"the key is in TAX already: {data.keys[key]}")
            elif named:
                # A product of TAX has this name already: one name, two products, is for a person to judge.
                row.update(key=key, reason="the name is in TAX already: " + ", ".join(sorted(named)))
            elif (kind != "device" and row["records"] and row["without_version"] >= row["records"]
                  and service not in ("no", "consumer")):
                # No record gives a version: the strongest sign of a service of the provider (TP6). A new
                # product needs the answer that it is a program the consumer installs, or a service in
                # which the consumer chooses the version.
                row.update(key=key, reason="TP6 not answered: no record gives a version and service is "
                                           + (service or "empty"))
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
    add_aliases(rows, data)
    for row in rows:
        # A version is no alias (TAX-98): the key or an alias of the product with a version after it, as the
        # lint reads a version (Windows 11 version 24H2, SINAMICS S200 V6.4).
        if row["alias"] and any(lint.version_in_alias(base, row["alias"], row["kind"])
                                for base in [row["key"], *data.aliases.get(row["key"], [])] if base.count("/") == 1):
            row["alias"] = ""
    return rows


def add_aliases(rows: list[dict], data: Data) -> None:
    """The key a name gives becomes an alias of its product, when it is another key than the product's,
    no product of TAX and no earlier name has it (TK3), and it is a valid key (TK2: a long name gives none)."""
    taken = set(data.keys)
    for row in rows:
        if row["outcome"] == "new":
            taken.add(row["key"])
    for row in rows:
        if row["outcome"] == "apart":
            continue
        try:
            alias = keyrule.make_key(row["publisher"], row["name"])
        except keyrule.KeyRuleError:
            continue
        if (alias != row["key"] and alias not in taken and not keyrule.key_problems(alias)
                and not only_version(row["key"], alias, row["kind"])
                and not names_a_release(row["key"], alias, row["kind"])):
            row["alias"] = alias
            taken.add(alias)


VERSION_PART = re.compile(r"^(v\d+|r\d+|sp\d*|cu\d*|versions?|ver|release|build|update|patch|x"
                          r"|and|later|earlier|before|prior|through)$")
NUMBER = re.compile(r"^\d+$")


def only_version(key: str, alias: str, kind: str) -> bool:
    """True when an alias differs from the key of its product only in a version (Visual Studio 2022
    version 17.11 of Visual Studio): a name that only adds a version is no other name of the product.
    A bare number is a version of software, but part of the model name of a device (XPS 13 9315)."""
    def rest(k: str) -> list[str]:
        return [p for p in k.split("/")[-1].split("-")
                if not (VERSION_PART.match(p) or (kind != "device" and NUMBER.match(p)))]
    return key != alias and key.split("/")[0] == alias.split("/")[0] and rest(key) == rest(alias)


def names_a_release(key: str, alias: str, kind: str) -> bool:
    """True when the name of a program adds a number that its key lacks (Directory Server 12.4 for
    RHEL 9 of Directory Server, RHEL-9-CNV-4.14 of Container Native Virtualization): such a name is
    a release or a build of the product, not another name of it. The number of a device stays part
    of its model name."""
    def numbers(k: str) -> set[str]:
        return {p for p in k.split("/")[-1].split("-") if NUMBER.match(p)}
    return kind != "device" and bool(numbers(alias) - numbers(key))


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


# --------------------------------------------------------------------------- the files


def read_outcomes(path: Path) -> list[dict]:
    with Path(path).open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f, delimiter=";"))
    for r in rows:
        r["records"], r["without_version"] = int(r["records"] or 0), int(r["without_version"] or 0)
    return rows


def _dump(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=200)


def with_aliases(text: str, keys: list[str]) -> str:
    """The file of a product with `keys` added at the end of its aliases; the rest stays as it is."""
    lines = text.splitlines(keepends=True)
    if lines and not lines[-1].endswith("\n"):
        lines[-1] += "\n"
    entries = [f"- {k}\n" for k in keys]
    top = [i for i, line in enumerate(lines) if re.match(r"[a-z_]+:", line)]
    at = next((i for i in top if lines[i].startswith("aliases:")), None)
    if at is None:
        return "".join(lines + ["aliases:\n"] + entries)
    if lines[at].strip() == "aliases: []":
        return "".join(lines[:at] + ["aliases:\n"] + entries + lines[at + 1:])
    end = next((i for i in top if i > at), len(lines))
    return "".join(lines[:end] + entries + lines[end:])


def files_of(rows: list[dict], root: Path = ROOT) -> dict[str, str]:
    """The files of the outcome: a publisher file per new publisher, a product file per new product
    with the aliases of its names, and the aliases its names give added to a product TAX has. The
    record of the CVE List is the source of the name and the kind; it is also the source of the
    versions, unless no record of the name gives a version: a device then has its updates assumed."""
    files: dict[str, str] = {}
    products: dict[str, dict] = {}
    extend: dict[str, list] = defaultdict(list)
    for r in rows:
        if r["outcome"] == "apart":
            continue
        page = PAGE.format(cve=r["record"])
        if r["publisher_in_tax"] == "no" and f"publishers/{r['publisher']}.yaml" not in files:
            files[f"publishers/{r['publisher']}.yaml"] = _dump(
                {"key": r["publisher"], "name": r["publisher_name"], "source": page, "aliases": []})
        if r["outcome"] == "new":
            no_version = r["without_version"] >= r["records"]
            versions = {"assumed": True, "listed": page} if no_version and r["kind"] == "device" else {"source": page}
            products[r["key"]] = {"key": r["key"], "publisher": r["publisher"], "name": keyrule.name_without_brand(r["key"], r["product"], r["publisher"]), "kind": r["kind"],
                                  "source": page, "versions": versions, "aliases": []}
    for r in rows:
        if not r["alias"]:
            continue
        if r["key"] in products:
            products[r["key"]]["aliases"].append(r["alias"])
        elif r["outcome"] == "existing":
            extend[r["key"]].append(r["alias"])
    for key, p in products.items():
        p["aliases"] = sorted(p["aliases"])
        files[f"products/{key}.yaml"] = _dump(p)
    for key, aliases in extend.items():
        files[f"products/{key}.yaml"] = with_aliases((root / f"products/{key}.yaml").read_text(encoding="utf-8"),
                                                     sorted(aliases))
    return files


def write(outcomes_path: Path, out: Path, root: Path = ROOT, into: bool = False, limit: int = MAX_FILES) -> dict:
    rows = read_outcomes(outcomes_path)
    files = files_of(rows, root)
    if len(files) > limit:
        raise SystemExit(f"{len(files)} files; at most {limit} in one pull request: split the question")
    extended = sum(1 for rel in files if rel.startswith("products/") and (root / rel).exists())
    target = root if into else out / "data"
    for rel, text in files.items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_text(text, encoding="utf-8")
    return {"files": files, "new": sum(1 for r in rows if r["outcome"] == "new"),
            "extended": extended}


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
    w = sub.add_parser("write", help="the files of an outcome: into OUT/data, or with --write into the data")
    w.add_argument("--outcomes", required=True, help="outcomes.csv of check")
    w.add_argument("--out", required=True)
    w.add_argument("--write", action="store_true")
    args = p.parse_args(argv)
    if args.command == "check":
        print(check(Path(args.question), Path(args.answers), Path(args.out))["report"])
    elif args.command == "write":
        r = write(Path(args.outcomes), Path(args.out), into=args.write)
        print(f"{len(r['files'])} files: {r['new']} new products, {r['extended']} products of TAX with aliases added")
    else:
        r = compare(Path(args.question), [Path(a) for a in args.answers])
        print(f"{r['same']} of {r['names']} names the same in {r['runs']} runs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
