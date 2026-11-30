#!/usr/bin/env python3
"""Two kinds of reference read in once (TAX-68): the GUID of LVFS and the page name of endoflife.

A product of LVFS (its `source` is the page of LVFS for one id) carries a GUID that a device reports to fwupd
itself (`<provides><firmware type="flashed">`) when every id at which LVFS names that GUID belongs to that one
product (criterion 2 as revised in TAX-68, comment 12535). The ids of a product are the id in its source, the
id of a product it took in as an alias (`folded` in referee/lvfs.yaml, TAX-66), and every id that the LVFS
round took into it (tools/lvfs.py: the same key, the firmware of the device its name names, a row of models;
TAX-23 and TAX-62). A GUID whose ids belong to more than one product, or to an id that is the source of more
than one product, points to no single product: it goes onto none and is listed. So does a GUID with an id that
belongs to no product. The source of a GUID is the page of LVFS for its id (the source id of the product, when
LVFS names the GUID there).

A product of endoflife (its `source` is a page of endoflife) carries the name of that page, when the page is
one product: its category is not a line of devices (`lines` in referee/endoflife.yaml). A page of a line
names many models and so no product. The source of the name is the page.

The round only adds: an identifier the file has stays as it is, and so do key, aliases and every other
field. A GUID a product carries already stays, also when the rule would no longer give it; such a GUID is
listed. It fetches nothing; it reads the files a maintainer gives it.

    python tools/references.py --metadata firmware.xml.zst --dump full.json --out OUT [--write]
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endoflife  # noqa: E402
import lvfs  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
GUID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


TOP = re.compile(r"^[A-Za-z_]+:")


def insert(text: str, new: list[dict]) -> str:
    """The file with the new identifiers after the last one it has, as lines: every other line stays as it is.
    A file without identifiers gets the list after `versions` (the order of the schema)."""
    item = "".join(yaml.safe_dump([i], sort_keys=False, allow_unicode=True, width=200) for i in new)
    lines = text.splitlines(keepends=True)
    heads = [n for n, line in enumerate(lines) if line.startswith("identifiers:")]
    if heads and lines[heads[-1]].rstrip() != "identifiers: []":
        end = heads[-1] + 1
        while end < len(lines) and not TOP.match(lines[end]):
            end += 1
        return "".join(lines[:end]) + item + "".join(lines[end:])
    if heads:  # `identifiers: []`
        n = heads[-1]
        return "".join(lines[:n]) + "identifiers:\n" + item + "".join(lines[n + 1:])
    end = next(n for n, line in enumerate(lines) if line.startswith("versions:")) + 1
    while end < len(lines) and not TOP.match(lines[end]):
        end += 1
    return "".join(lines[:end]) + "identifiers:\n" + item + "".join(lines[end:])


def guids(metadata: bytes) -> dict[str, set]:
    """id -> the GUIDs LVFS names at it, from every component with that id."""
    root = ET.fromstring(lvfs.decompress(metadata))
    out: dict[str, set] = defaultdict(set)
    for c in root.iter("component"):
        ident = (c.findtext("id") or "").strip()
        for provides in c.iter("provides"):
            for fw in provides.iter("firmware"):
                g = (fw.text or "").strip().lower()
                if fw.get("type") == "flashed" and ident and GUID.match(g):
                    out[ident].add(g)
    return dict(out)


def shared(by_id: dict[str, set]) -> dict[str, list]:
    """GUID -> the ids it is named at, for a GUID LVFS names at more than one id."""
    ids: dict[str, set] = defaultdict(set)
    for ident, gs in by_id.items():
        for g in gs:
            ids[g].add(ident)
    return {g: sorted(i) for g, i in sorted(ids.items()) if len(i) > 1}


def single_pages(dump: dict, eol: dict) -> set:
    """The pages of endoflife that are one product: their category is not a line of devices."""
    lines = set(eol.get("lines") or [])
    return {p["name"] for p in dump["result"] if p.get("category") not in lines}


def _pattern(template: str, group: str) -> re.Pattern:
    head, tail = template.split("{" + group + "}")
    return re.compile("^" + re.escape(head) + "(?P<v>[^/?#]+)" + re.escape(tail) + "$")


def members(metadata: bytes, root: Path, lv: dict) -> dict[str, set]:
    """id -> the products the LVFS round takes it into, as tools/lvfs.py decides on the dataset as it is."""
    items, products, _, _ = lvfs.plan(lvfs.components(metadata), root, lv)
    is_lvfs = _pattern(lv["page"], "id")
    out: dict[str, set] = defaultdict(set)
    for i in items:
        m = is_lvfs.match(i.address)
        if m and i.product and i.outcome in ("in-tax", "taken-in"):
            out[m.group("v")].add(i.product)
    return dict(out)


def plan(root: Path, by_id: dict[str, set] | None, pages: set | None, lv: dict | None = None,
         taken: dict[str, set] | None = None) -> dict:
    """What each product gets. `taken`: id -> the products the LVFS round took it into (`members`).
    {"add": {file: (identifiers, text)}, "withheld": {key: [(guid, ids)]}, "several": {guid: [keys]},
    "partly": {guid: (key, ids without a product)}, "kept": {guid: [keys]}, "shared", counts}."""
    lv = lv or lvfs.load_list()
    page_lvfs = lv["page"]
    is_lvfs = _pattern(page_lvfs, "id")
    is_eol = _pattern(endoflife.PAGE, "slug")
    folded = lv.get("folded") or {}
    many = shared(by_id) if by_id is not None else {}
    counts = defaultdict(int)
    files = []
    owners: dict[str, set] = defaultdict(set)  # id -> the products it belongs to
    source_id: dict[str, str] = {}  # key -> the id in its source
    carried: dict[str, set] = defaultdict(set)  # GUID -> the products that carry it already
    for f in sorted((root / "products").glob("*/*.yaml")):
        text = f.read_text(encoding="utf-8")
        data = yaml.safe_load(text) or {}
        have = {(k, str(v)) for i in data.get("identifiers") or [] for k, v in i.items() if k != "source"}
        for k, v in have:
            if k == "lvfs":
                carried[v].add(data["key"])
        m = is_lvfs.match(str(data.get("source", "")))
        if m and by_id is not None:
            source_id[data["key"]] = m.group("v")
            owners[m.group("v")].add(data["key"])
            for alias in data.get("aliases") or []:
                if alias in folded:
                    owners[folded[alias]].add(data["key"])
        files.append((f, text, data, have))
    for ident, keys in (taken or {}).items():
        owners[ident].update(k for k in keys if k in source_id)
    ids_of: dict[str, set] = defaultdict(set)
    for ident, gs in (by_id or {}).items():
        for g in gs:
            ids_of[g].add(ident)
    gets: dict[str, list] = defaultdict(list)  # key -> [(guid, id of its source)]
    several: dict[str, list] = {}
    partly: dict[str, tuple] = {}
    for g, ids in sorted(ids_of.items()):
        keys = set().union(*(owners.get(i, set()) for i in ids))
        if not keys:
            continue  # at no product of TAX
        if len(keys) > 1:
            several[g] = sorted(keys)
            continue
        key = keys.pop()
        loose = sorted(i for i in ids if not owners.get(i))
        if loose:
            partly[g] = (key, loose)
            continue
        if carried.get(g, {key}) != {key}:
            several[g] = sorted(carried[g] | {key})
            continue
        gets[key].append((g, source_id[key] if source_id[key] in ids else sorted(ids)[0]))
    withheld: dict[str, list] = defaultdict(list)
    for g, keys in several.items():
        for k in keys:
            withheld[k].append((g, sorted(ids_of[g])))
    for g, (k, _) in partly.items():
        withheld[k].append((g, sorted(ids_of[g])))
    kept = {g: sorted(k) for g, k in sorted(carried.items()) if g in several or g in partly or len(k) > 1}
    add: dict[str, list] = {}
    for f, text, data, have in files:
        new = []
        source = str(data.get("source", ""))
        if data.get("key") in source_id:
            counts["lvfs products"] += 1
            new = [{"lvfs": g, "source": page_lvfs.format(id=i)} for g, i in sorted(gets.get(data["key"], []))
                   if ("lvfs", g) not in have]
            counts["lvfs products with a guid"] += bool(new) or any(k == "lvfs" for k, _ in have)
        m = is_eol.match(source)
        if m and pages is not None:
            counts["endoflife products"] += 1
            slug = m.group("v")
            if slug in pages:
                counts["endoflife products of a page that is one product"] += 1
                if ("endoflife", slug) not in have:
                    new.append({"endoflife": slug, "source": source})
        if new:
            after = insert(text, new)
            want = {**data, "identifiers": [*(data.get("identifiers") or []), *new]}
            removed = [d for d in difflib.ndiff(text.splitlines(), after.splitlines()) if d.startswith("- ")]
            if yaml.safe_load(after) != want or removed not in ([], ["- identifiers: []"]):
                raise SystemExit(f"{f}: the identifiers cannot be added without changing the file; it is left to a person")
            add[f.relative_to(root).as_posix()] = (new, after)
    counts["ids taken in by the round"] = sum(1 for i, k in owners.items() if any(source_id.get(x) != i for x in k))
    return {"add": add, "withheld": dict(withheld), "several": several, "partly": partly, "kept": kept,
            "shared": many, "counts": dict(counts)}


def report(result: dict) -> str:
    c = result["counts"]
    adds = [i for new, _ in result["add"].values() for i in new]
    n_lvfs = sum("lvfs" in i for i in adds)
    n_eol = sum("endoflife" in i for i in adds)
    out = ["## Two kinds of reference (TAX-68)", "",
           f"{len(result['add']):,} products get a reference. No identifier is changed or taken out.", "",
           "| what | count |", "| --- | ---: |",
           f"| products of LVFS | {c.get('lvfs products', 0):,} |",
           f"| of which with at least one GUID (after the round) | {c.get('lvfs products with a guid', 0):,} |",
           f"| ids the LVFS round took into a product other than the one of their source page | {c.get('ids taken in by the round', 0):,} |",
           f"| GUIDs added | {n_lvfs:,} |",
           f"| GUIDs LVFS names at more than one id (all of LVFS) | {len(result['shared']):,} |",
           f"| GUIDs whose ids belong to more than one product, withheld | {len(result['several']):,} |",
           f"| GUIDs with an id that belongs to no product, withheld | {len(result['partly']):,} |",
           f"| GUIDs carried already that the rule would not give, kept | {len(result['kept']):,} |",
           f"| products of endoflife | {c.get('endoflife products', 0):,} |",
           f"| of which of a page that is one product | {c.get('endoflife products of a page that is one product', 0):,} |",
           f"| page names added | {n_eol:,} |", ""]
    if result["several"]:
        out += ["### GUIDs withheld: their ids belong to more than one product", "", "| GUID | products |", "| --- | --- |"]
        out += [f"| {g} | {', '.join(keys)} |" for g, keys in result["several"].items()]
        out += [""]
    if result["partly"]:
        out += ["### GUIDs withheld: an id of the GUID belongs to no product", "",
                "| GUID | product | ids without a product |", "| --- | --- | --- |"]
        out += [f"| {g} | {k} | {', '.join(ids)} |" for g, (k, ids) in result["partly"].items()]
        out += [""]
    if result["kept"]:
        out += ["### GUIDs a product carries already that the rule would not give (kept: the round only adds)", "",
                "| GUID | products |", "| --- | --- |"]
        out += [f"| {g} | {', '.join(keys)} |" for g, keys in result["kept"].items()]
    return "\n".join(out) + "\n"


def run(root: Path, out: Path, metadata: bytes | None, dump: dict | None, write: bool = False,
        lv: dict | None = None, eol: dict | None = None, taken: dict | None = None) -> dict:
    """`lv` and `eol`: the lists of referee/lvfs.yaml and referee/endoflife.yaml (for a test). `taken`: the
    ids the LVFS round took into a product (`members`); without it the round works it out from the metadata."""
    by_id = guids(metadata) if metadata is not None else None
    pages = single_pages(dump, eol or endoflife.load_list()) if dump is not None else None
    lv = lv or lvfs.load_list()
    taken = members(metadata, root, lv) if metadata is not None and taken is None else taken
    result = plan(root, by_id, pages, lv, taken)
    out.mkdir(parents=True, exist_ok=True)
    target = root if write else out / "data"
    for rel, (_, text) in result["add"].items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_text(text, encoding="utf-8")
    text = report(result)
    (out / "report.md").write_text(text, encoding="utf-8")
    (out / "withheld.json").write_text(json.dumps({"by product": result["withheld"],
                                                   "ids of more than one product": result["several"],
                                                   "an id of no product": result["partly"],
                                                   "kept": result["kept"]}, indent=1) + "\n",
                                      encoding="utf-8")
    result["report"] = text
    return result


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--metadata", help="firmware.xml.zst (or .gz) as a fwupd client fetches it")
    p.add_argument("--dump", help="the full list of the API of endoflife (api/v1/products/full)")
    p.add_argument("--out", required=True)
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--write", action="store_true", help="write into the dataset (else OUT/data)")
    a = p.parse_args(argv)
    if not a.metadata and not a.dump:
        p.error("give --metadata, --dump or both")
    result = run(Path(a.root), Path(a.out), Path(a.metadata).read_bytes() if a.metadata else None,
                 json.loads(Path(a.dump).read_text(encoding="utf-8")) if a.dump else None, a.write)
    print(result["report"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
