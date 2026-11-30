#!/usr/bin/env python3
"""The order number of the manufacturer, read in once from a dump of CSAF advisories (TAX-69).

CSAF 2.0 names at a product the numbers under which the manufacturer sells it: `model_numbers` and `skus`
in the `product_identification_helper`. A product as the CSAF round takes it (tools/csaf.py: one branch
`product_name` per address, vendor and name) carries the numbers of that branch and of all branches below
it. Such a product points to the product of TAX that the round itself finds for it: its key or its long
form, an alias included (Tax.has). The number then goes onto that product, never onto an alias (TAX-69,
comment 12545).

The three limits of the product owner (TAX-69, comments 12540 and 12547):

1. A number goes onto a product only when it points to exactly one product of TAX. A number that the dump
   names at two products of TAX, or that another product of TAX already carries, goes onto none and is
   listed, with the products it was at.
2. A pattern is no number. A value with a wildcard (`BMXP34*`, `P?4*G*L`) or a lower-case x in the place
   of a character, beside a digit or a capital (`AP44xx`, `140CPU65xx0`, `47xi`) names a range and is left out. So is a value that is not one
   number: with spaces or brackets (`BMXNOE0100 (H)`, `CX9200 series`) or without a digit (a name, such as
   `SoMove`). The form is that of the schema (`ordernumber`); the values left out are listed.
3. Only the number the manufacturer gives itself: from an advisory of an address with the role `vendor` in
   referee/csaf.yaml, or from the reissue by CISA (`reissues` there). A number that only another coordinator names is left
   out and listed. `serial_numbers` is never read.

The source of a number is the advisory that names it: of the manufacturer itself when it has one, else of
CISA; the first by its address.

The round only adds: an identifier the file has stays as it is, and so do key, aliases and every other
field. It fetches nothing; it reads the dump of `tools/csaf.py fetch`.

    python tools/ordernumbers.py --dump DUMP --out OUT [--write]
"""

from __future__ import annotations

import argparse
import difflib
import gzip
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import csaf  # noqa: E402
import keyrule  # noqa: E402
import references  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
FIELDS = ("model_numbers", "skus")


def form(root: Path = ROOT) -> re.Pattern:
    """The form of an order number, as the schema gives it."""
    schema = json.loads((root / "schema/product.schema.json").read_text(encoding="utf-8"))
    return re.compile(schema["$defs"]["identifier"]["properties"]["ordernumber"]["pattern"])


def why_not(value: str, pattern: re.Pattern) -> str:
    """Why a value is no order number, or "" when it is one (limit 2)."""
    if pattern.search(value) and len(value) <= 64:
        return ""
    if "*" in value or "?" in value or re.search(r"(?<![a-wyz])x+(?![a-wyz])|[0-9]x|x[0-9]", value):
        return "a pattern"
    if not re.search(r"\d", value):
        return "no digit: a name, not a number"
    return "not one number (spaces, brackets or other signs)"


def norm(value: str) -> str:
    """The number as the lint compares it (TK4)."""
    return value.upper()


def numbers(node: dict, acc: set) -> None:
    """The model numbers and SKUs of a branch and all branches below it; never serial numbers (limit 3)."""
    h = (node.get("product") or {}).get("product_identification_helper") or {}
    for f in FIELDS:
        for v in h.get(f) or []:
            acc.add(str(v).strip())
    for b in node.get("branches") or []:
        numbers(b, acc)


def products(doc: dict):
    """(vendor, name, numbers) for every product of a CSAF document, as the round takes them (csaf.entries)."""
    d = doc.get("document") if isinstance(doc, dict) else None
    if not isinstance(d, dict) or "csaf_version" not in d:
        return
    publisher = ((d.get("publisher") or {}).get("name") or "").strip()
    tree = doc.get("product_tree") or {}
    found = []

    def walk(node: dict, vendor: str) -> None:
        for br in node.get("branches") or []:
            cat, name = br.get("category", ""), str(br.get("name") or "").strip()
            if cat == "vendor":
                walk(br, name)
            elif cat == "product_name":
                acc: set = set()
                numbers(br, acc)
                found.append((vendor or publisher, name, acc))
            else:
                walk(br, vendor)

    walk(tree, "")
    if not found:
        for fp in tree.get("full_product_names") or []:
            acc = set()
            numbers({"product": fp}, acc)
            found.append((publisher, str(fp.get("name") or "").strip(), acc))
    yield from found


def read_dump(dump: Path):
    """(address, URL of the advisory, document) for every advisory in the dump of tools/csaf.py fetch."""
    with (dump / "index.tsv").open(encoding="utf-8") as f:
        for line in f:
            address, url, rel = line.rstrip("\n").split("\t")
            raw = (dump / rel).read_bytes()
            if raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            try:
                yield address, url, json.loads(raw)
            except ValueError:
                continue


def plan(docs, root: Path = ROOT, data: dict | None = None) -> dict:
    """What each product gets. `docs` yields (address, advisory URL, CSAF document)."""
    data = data or csaf.load_list()
    role = {a["url"]: a.get("role", "vendor") for a in data.get("addresses") or []}
    reissues = set(data.get("reissues") or [])
    own = {u for u, r in role.items() if r == "vendor"} | reissues
    order = {u: (u not in own or u in reissues, i) for i, u in enumerate(role)}
    pattern = form(root)
    tax = csaf.Tax(root)
    counts: dict[str, int] = defaultdict(int)
    left_out: dict[str, dict] = {}                         # value -> {reason, at}
    not_in_tax: set = set()
    found: dict[tuple, dict] = {}                          # (key, number) -> {value, sources}
    for address, url, doc in docs:
        for vendor, name, values in products(doc) or []:
            if not values:
                continue
            counts["CSAF products with a number"] += 1
            key = ""
            if vendor and name:
                clean = csaf.product_name(name)
                try:
                    pub = tax.publisher(vendor) or keyrule.publisher_part(vendor)
                    key = tax.has(f"{pub}/{keyrule.product_part(clean, pub)}", clean, [])
                except keyrule.KeyRuleError:
                    key = ""
            for v in sorted(values):
                reason = why_not(v, pattern)
                if not reason and address not in own:
                    reason = "named only by a coordinator other than CISA, not by the manufacturer"
                if reason:
                    left_out.setdefault(v, {"reason": reason, "at": set()})["at"].add(key or f"({vendor}: {name})")
                    continue
                if not key:
                    not_in_tax.add(norm(v))
                    continue
                hit = found.setdefault((key, norm(v)), {"value": v, "sources": set()})
                hit["sources"].add((order.get(address, (True, 99)), url))
    # a number that a coordinator other than CISA names and the manufacturer names too is not left out
    taken = {n for _, n in found}
    left_out = {v: x for v, x in left_out.items() if not (x["reason"].startswith("named only") and norm(v) in taken)}
    files: dict[str, tuple] = {}
    owners: dict[str, set] = defaultdict(set)
    for f in sorted((root / "products").glob("*/*.yaml")):
        text = f.read_text(encoding="utf-8")
        d = yaml.safe_load(text) or {}
        files[d.get("key", "")] = (f, text, d)
        for i in d.get("identifiers") or []:
            if "ordernumber" in i:
                owners[norm(str(i["ordernumber"]))].add(d["key"])
    for key, n in found:
        owners[n].add(key)
    several = {n: sorted(k) for n, k in sorted(owners.items()) if len(k) > 1}  # limit 1
    new_by_key: dict[str, list] = defaultdict(list)
    for (key, n), hit in sorted(found.items()):
        if n in several:
            continue
        f, text, d = files[key]
        have = {norm(str(i["ordernumber"])) for i in d.get("identifiers") or [] if "ordernumber" in i}
        if n in have:
            continue
        source = sorted(hit["sources"])[0][1]
        new_by_key[key].append({"ordernumber": hit["value"], "source": source})
    add: dict[str, tuple] = {}
    for key, new in sorted(new_by_key.items()):
        f, text, d = files[key]
        after = references.insert(text, new)
        want = {**d, "identifiers": [*(d.get("identifiers") or []), *new]}
        removed = [x for x in difflib.ndiff(text.splitlines(), after.splitlines()) if x.startswith("- ")]
        if yaml.safe_load(after) != want or removed not in ([], ["- identifiers: []"]):
            raise SystemExit(f"{f}: the identifiers cannot be added without changing the file; it is left to a person")
        add[f.relative_to(root).as_posix()] = (new, after)
    counts["numbers at a product of TAX"] = len({n for _, n in found})
    counts["products of TAX the dump points to with a number"] = len({k for k, _ in found})
    return {"add": add, "several": several, "left_out": {v: {"reason": x["reason"], "at": sorted(x["at"])}
                                                         for v, x in sorted(left_out.items())},
            "not_in_tax": sorted(not_in_tax - {n for _, n in found}), "counts": dict(counts)}


def report(result: dict) -> str:
    c = result["counts"]
    adds = [i for new, _ in result["add"].values() for i in new]
    reasons = defaultdict(int)
    for x in result["left_out"].values():
        reasons[x["reason"]] += 1
    out = ["## The order number of the manufacturer (TAX-69)", "",
           f"{len(result['add']):,} products get an order number. No identifier is changed or taken out.", "",
           "| what | count |", "| --- | ---: |",
           f"| CSAF products with a model number or SKU (per advisory) | {c.get('CSAF products with a number', 0):,} |",
           f"| products of TAX they point to with a good number | {c.get('products of TAX the dump points to with a number', 0):,} |",
           f"| good numbers at a product of TAX | {c.get('numbers at a product of TAX', 0):,} |",
           f"| of which at more than one product of TAX, withheld (limit 1) | {len(result['several']):,} |",
           f"| order numbers added | {len(adds):,} |",
           f"| products that get one | {len(result['add']):,} |",
           f"| good numbers only at a product that is not in TAX | {len(result['not_in_tax']):,} |"]
    out += [f"| values left out: {r} | {n:,} |" for r, n in sorted(reasons.items())]
    out += [""]
    if result["several"]:
        out += ["### Withheld: the number points to more than one product of TAX (limit 1)", "",
                "| number | products |", "| --- | --- |"]
        out += [f"| {n} | {', '.join(keys)} |" for n, keys in result["several"].items()]
        out += [""]
    if result["left_out"]:
        out += ["### Left out: not one number, or not from the manufacturer (limits 2 and 3)", "",
                "| value | why | at |", "| --- | --- | --- |"]
        out += [f"| `{v}` | {x['reason']} | {', '.join(x['at'][:5])}{' …' if len(x['at']) > 5 else ''} |"
                for v, x in result["left_out"].items()]
    return "\n".join(out) + "\n"


def run(root: Path, out: Path, docs, write: bool = False, data: dict | None = None) -> dict:
    result = plan(docs, root, data)
    out.mkdir(parents=True, exist_ok=True)
    target = root if write else out / "data"
    for rel, (_, text) in result["add"].items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_text(text, encoding="utf-8")
    text = report(result)
    (out / "report.md").write_text(text, encoding="utf-8")
    (out / "withheld.json").write_text(json.dumps({"onto more than one product": result["several"],
                                                   "left out": result["left_out"]}, indent=1, ensure_ascii=False)
                                       + "\n", encoding="utf-8")
    result["report"] = text
    return result


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--dump", required=True, help="the dump of tools/csaf.py fetch")
    p.add_argument("--out", required=True)
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--write", action="store_true", help="write into the dataset (else OUT/data)")
    a = p.parse_args(argv)
    result = run(Path(a.root), Path(a.out), read_dump(Path(a.dump)), a.write)
    print(result["report"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
