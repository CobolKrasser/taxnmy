#!/usr/bin/env python3
"""References the fillers already know, added to the products TAX has (TK4).

Each filler brought only its own reference. This round reads what two fillers know about a product that is
already in TAX and adds the CPE and purl names the product lacks. A reference is added only when the link
to the product is fixed: through a reference the product carries already, or through the page the product
came from. A link on the name alone is a proposal (`proposals.csv`), never an addition.

endoflife (the full list of its API, `api/v1/products/full`): a page that is one product (its category is
not a line of devices, `lines` in referee/endoflife.yaml) belongs to the products whose source names the
page, that carry the page name, or that carry a CPE or purl the page lists. When that is exactly one
product, the CPE and purl names of the page are added to it. The source of each is the page.

The CPE dictionary of the NVD (its feed, a tar.gz of JSON chunks):
  renamed   the dictionary has deprecated every name of a CPE the product carries in favour of one other
            vendor and product, or another CPE it carries is that one other: the old and the new name are
            one product, and the product gets the one it lacks. Only a change of vendor, or of the way the
            product is written (`_` and `-`), with the same part; a rename into another product name, or
            another part (a device into its operating system), is listed, not added.
  page      a CPE of the dictionary names the page the product came from (`source`) as a reference, the
            page names no other CPE, the product carries no CPE yet, and the part of the CPE fits the
            kind of the product (an application for software, an operating system, hardware for a
            device, whose firmware may also be written as an operating system).
  name      a proposal on the name alone that a reader judged with tools/prompts/cpe-name.md (--judged):
            added when judged `add` and the part fits the kind; listed with the reason otherwise.
The source of a CPE from the dictionary is the answer of the NVD for that one CPE (`api_routes` in
referee/sites.yaml).

A purl that names a build a third party makes (a package of a distribution, an image of a registry under
another name than the publisher's) belongs to the product of that third party, not to the product it is
built from: it is listed, not added.

Every addition is checked against TK4: a reference that another product carries, or that would go onto two
products, goes onto none and is listed. The round only adds: key, aliases and every other field stay as
they are. It fetches nothing; it reads the files a maintainer gives it.

    python tools/knownrefs.py --dump full.json --cpe-dictionary nvdcpe-2.0.tar.gz [--judged FILE] --out OUT [--write]

Without --write the files go to OUT/data. OUT/report.md holds the counts per filler and link, OUT/added.csv
every reference added, OUT/withheld.csv every reference found and not added with the reason, and
OUT/proposals.csv the CPEs a product matches on its name alone.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import json
import re
import sys
import tarfile
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import endoflife  # noqa: E402
import lint  # noqa: E402
import references  # noqa: E402
import sites  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
KINDS = ("cpe", "purl")
# Types of purl whose name says who built the package: a distribution or a registry of images. The
# namespace is the builder.
BUILT = {"deb", "rpm", "apk", "alpm", "docker", "oci"}
CPE_PART = re.compile(r"^[A-Za-z0-9._\-~%!]+$")


def same(kind: str, value: str) -> tuple:
    """A reference as the lint compares it for TK4: a CPE by vendor and product, a purl without version."""
    return (kind, lint._norm_cpe(value) if kind == "cpe" else lint._norm_purl(value) if kind == "purl" else str(value).lower())


def fold(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", str(text).lower())


def cpe_name(value: str) -> str | None:
    """A CPE as TAX keeps it: CPE 2.3, part, vendor and product. A CPE 2.2 name is written as 2.3."""
    if value.startswith("cpe:2.3:"):
        fields = value.split(":")[2:5]
    elif value.startswith("cpe:/"):
        fields = value[5:].split(":")[:3]
    else:
        return None
    if len(fields) < 3 or fields[0] not in "aho" or not all(CPE_PART.match(f) and f not in "*-" for f in fields[1:]):
        return None
    return "cpe:2.3:" + ":".join(fields)


def purl_name(value: str) -> str | None:
    """A purl as TAX keeps it: without version, qualifiers and subpath."""
    m = re.match(r"^(pkg:[a-zA-Z.+-]+/[^@?#\s]+)", value.split("#")[0].split("?")[0])
    return m.group(1).split("@")[0].rstrip("/") if m else None


def builder(purl: str) -> str:
    """The namespace of a purl of a type in BUILT, folded; '' when it has none."""
    parts = purl[4:].split("/")
    return fold(parts[1]) if len(parts) > 2 else ""


# The kind of product each part of a CPE names. A device may carry the CPE of its firmware as an
# operating system (`<model>_firmware`).
PART_KIND = {"a": "software", "o": "operating-system", "h": "device"}


def fits(cpe: str, kind: str) -> bool:
    """Whether the part of a CPE fits the kind of the product (TP2)."""
    part, _, product = cpe.split(":")[2:5]
    return PART_KIND.get(part) == kind or (part == "o" and kind == "device" and product.endswith("_firmware"))


def same_product(old: str, new: str) -> bool:
    """A rename of a CPE that keeps the product: the same part, and either the same product under another
    vendor, or the same vendor with the product written otherwise (`_` and `-`)."""
    po, vo, no = old.split(":")[2:5]
    pn, vn, nn = new.split(":")[2:5]
    if po != pn:
        return False
    return no == nn or (vo == vn and no.replace("_", "").replace("-", "") == nn.replace("_", "").replace("-", ""))


@dataclass
class Entry:
    names: int = 0  # names (with version) under this part, vendor and product
    deprecated: int = 0
    title: str = ""


def read_dictionary(path: Path) -> tuple[dict, dict, dict]:
    """(CPE -> Entry, CPE -> {CPE it is deprecated by: count}, page (folded url) -> CPEs that name it as a
    reference). CPE: part, vendor and product."""
    entries: dict[str, Entry] = defaultdict(Entry)
    by: dict[str, Counter] = defaultdict(Counter)
    pages: dict[str, set] = defaultdict(set)
    with tarfile.open(path) as t:
        for m in t:
            if not m.isfile() or not m.name.endswith(".json"):
                continue
            for p in json.load(t.extractfile(m)).get("products") or []:
                c = p.get("cpe") or {}
                key = ":".join(c.get("cpeName", "").split(":")[:5])
                if key.count(":") != 4:
                    continue
                e = entries[key]
                e.names += 1
                if not e.title:
                    e.title = next((x["title"] for x in c.get("titles") or [] if x.get("lang") == "en"), "")
                if c.get("deprecated"):
                    e.deprecated += 1
                    for d in c.get("deprecatedBy") or []:
                        by[key][":".join(d.get("cpeName", "").split(":")[:5])] += 1
                for r in c.get("refs") or []:
                    pages[page_key(r.get("ref", ""))].add(key)
    return dict(entries), dict(by), dict(pages)


def page_key(url: str) -> str:
    return (url or "").strip().rstrip("/").lower()


@dataclass
class Found:
    file: str  # the product file
    kind: str  # cpe or purl
    value: str
    source: str  # the page or answer where the filler names it
    filler: str  # endoflife or nvd
    link: str  # how it is linked to the product
    reason: str = ""  # why it is not added; '' when it is


class Tax:
    """The products as they are: their references and the pages they came from."""

    def __init__(self, root: Path):
        self.files: dict[str, tuple[str, dict]] = {}
        self.owners: dict[tuple, set] = defaultdict(set)  # same(kind, value) -> files
        self.by_page: dict[str, set] = defaultdict(set)  # page -> files whose source or second source it is
        self.by_versions: dict[str, set] = defaultdict(set)  # page -> files whose versions come from it
        self.publishers: dict[str, set] = {}  # key -> its key, name and aliases, folded
        self.names: dict[str, str] = {}  # key -> name
        for f in sorted((root / "publishers").glob("*.yaml")):
            d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            self.names[f.stem] = d.get("name", f.stem)
            self.publishers[f.stem] ={fold(x) for x in [f.stem, d.get("name", ""), *(d.get("aliases") or [])] if fold(x)}
        for f in sorted((root / "products").glob("*/*.yaml")):
            text = f.read_text(encoding="utf-8")
            d = yaml.safe_load(text) or {}
            rel = f.relative_to(root).as_posix()
            self.files[rel] = (text, d)
            for i in d.get("identifiers") or []:
                for k, v in i.items():
                    if k != "source":
                        self.owners[same(k, str(v))].add(rel)
            for u in (d.get("source"), d.get("second_source")):
                if u:
                    self.by_page[page_key(u)].add(rel)
            if (d.get("versions") or {}).get("source"):
                self.by_versions[page_key(d["versions"]["source"])].add(rel)

    def has(self, rel: str, kind: str, value: str) -> bool:
        return rel in self.owners.get(same(kind, value), set())

    def cpes(self, rel: str) -> list[str]:
        return [str(i["cpe"]) for i in self.files[rel][1].get("identifiers") or [] if "cpe" in i]


def from_endoflife(tax: Tax, dump: dict, eol: dict, found: list, counts: Counter) -> None:
    lines = set(eol.get("lines") or [])
    also = [endoflife.PAGE, *(eol.get("also") or [])]
    for page in sorted(dump["result"], key=lambda p: p["name"]):
        slug = page["name"]
        if page.get("category") in lines:
            continue
        url = endoflife.PAGE.format(slug=slug)
        refs = []
        for i in page.get("identifiers") or []:
            v = cpe_name(i.get("id", "")) if i.get("type") == "cpe" else purl_name(i.get("id", "")) if i.get("type") == "purl" else None
            if v and (i["type"], v) not in refs:
                refs.append((i["type"], v))
        if not refs:
            continue
        counts["endoflife: pages that are one product with a cpe or purl"] += 1
        via_page = set(tax.owners.get(("endoflife", slug), set()))
        for p in also:
            via_page |= tax.by_page.get(page_key(p.format(slug=slug)), set()) | tax.by_versions.get(page_key(p.format(slug=slug)), set())
        via_ref = set().union(*(tax.owners.get(same(k, v), set()) for k, v in refs))
        hit = via_page | via_ref
        if not hit:
            counts["endoflife: pages with no product in TAX"] += 1
            continue
        link = "page and reference" if via_page and via_ref else "page" if via_page else "reference"
        if len(hit) > 1:
            counts["endoflife: pages linked to more than one product"] += 1
            for k, v in refs:
                for rel in sorted(hit):
                    if not tax.has(rel, k, v):
                        found.append(Found(rel, k, v, url, "endoflife", link, f"the page is linked to {len(hit)} products"))
            continue
        rel = next(iter(hit))
        counts["endoflife: pages linked to one product"] += 1
        publisher = tax.publishers.get(tax.files[rel][1].get("publisher", ""), set())
        for k, v in refs:
            if tax.has(rel, k, v):
                continue
            reason = ""
            if k == "purl" and v[4:].split("/")[0].lower() in BUILT and builder(v) not in publisher:
                reason = "a build a third party makes"
            found.append(Found(rel, k, v, url, "endoflife", link, reason))


def from_dictionary(tax: Tax, entries: dict, by: dict, pages: dict, api: str, found: list, counts: Counter) -> None:
    renamed: dict[str, str] = {}  # old -> new, when every name of old is deprecated in favour of one other
    for old, targets in by.items():
        other = set(targets) - {old}
        if len(other) == 1 and entries[old].deprecated == entries[old].names:
            renamed[old] = other.pop()
    back: dict[str, set] = defaultdict(set)
    for old, new in renamed.items():
        back[new].add(old)
    for rel in tax.files:
        for c in tax.cpes(rel):
            for other in ([renamed[c]] if c in renamed else []) + sorted(back.get(c, ())):
                if tax.has(rel, "cpe", other):
                    continue
                counts["nvd: renamed names found"] += 1
                reason = "" if same_product(c, other) and same_product(other, c) else "renamed into another product name or part"
                found.append(Found(rel, "cpe", other, api.format(value=other), "nvd", f"renamed ({c})", reason))
    for rel, (_, d) in tax.files.items():
        named = pages.get(page_key(d.get("source", "")))
        if not named:
            continue
        counts["nvd: products whose source a CPE names"] += 1
        have = tax.cpes(rel)
        reason = ("the page names more than one CPE" if len(named) > 1 else
                  "the product carries another CPE" if any(c not in named for c in have) else "")
        for c in sorted(named):
            if not tax.has(rel, "cpe", c):
                why = reason or ("" if fits(c, d.get("kind", "")) else "the part of the CPE does not fit the kind of the product")
                found.append(Found(rel, "cpe", c, api.format(value=c), "nvd", "page", why))


def proposals(tax: Tax, entries: dict, publishers: dict) -> list[tuple]:
    """Products without a CPE whose name, with or without the name of the publisher, is the title of one
    CPE of the dictionary: a link on the name alone. Per proposal: file, name, publisher, kind, CPE, title
    and a note."""
    titles: dict[str, set] = defaultdict(set)
    for c, e in entries.items():
        if e.title and e.deprecated < e.names:
            titles[fold(e.title)].add(c)
    out = []
    for rel, (_, d) in tax.files.items():
        if tax.cpes(rel):
            continue
        name = d.get("name", "")
        hit = titles.get(fold(f"{publishers.get(d.get('publisher', ''), '')} {name}")) or titles.get(fold(name)) or set()
        if len(hit) == 1:
            c = next(iter(hit))
            out.append((rel, name, publishers.get(d.get("publisher", ""), ""), d.get("kind", ""), c, entries[c].title,
                        "on another product" if tax.owners.get(same("cpe", c)) else ""))
    return out


def read_judged(path: Path) -> dict:
    """(file, CPE) -> (verdict, reason), from the file of judged proposals (tools/prompts/cpe-name.md)."""
    with path.open(encoding="utf-8", newline="") as fh:
        return {(r["file"], r["cpe"]): (r["verdict"], r["reason"]) for r in csv.DictReader(fh)}


def from_judged(props: list, judged: dict, api: str, found: list, counts: Counter) -> list:
    """A proposal judged `add` is added when the part of its CPE fits the kind of the product; one judged
    `no` is listed with the reason. Returns the proposals that have no judgement."""
    left = []
    for rel, name, publisher, kind, c, title, note in props:
        verdict, reason = judged.get((rel, c), (None, ""))
        if verdict is None:
            left.append((rel, name, publisher, kind, c, title, note))
            continue
        counts[f"nvd: proposals judged {verdict}"] += 1
        why = ("judged: " + reason if verdict != "add" else
               "" if fits(c, kind) else "the part of the CPE does not fit the kind of the product")
        found.append(Found(rel, "cpe", c, api.format(value=c), "nvd", "name, judged", why))
    return left


def settle(tax: Tax, found: list) -> None:
    """TK4: a reference another product carries, or that would go onto more than one product, goes onto none."""
    wanted: dict[tuple, set] = defaultdict(set)
    for f in found:
        if not f.reason:
            wanted[same(f.kind, f.value)].add(f.file)
    for f in found:
        if f.reason:
            continue
        others = tax.owners.get(same(f.kind, f.value), set()) - {f.file}
        if others:
            f.reason = "another product carries it: " + ", ".join(sorted(others))
        elif len(wanted[same(f.kind, f.value)]) > 1:
            f.reason = "it would go onto more than one product: " + ", ".join(sorted(wanted[same(f.kind, f.value)]))


def plan(root: Path, dump: dict | None, dictionary: tuple | None, eol: dict | None = None,
         api: str | None = None, judged: dict | None = None) -> dict:
    eol = eol or endoflife.load_list()
    api = api or sites.value("api_routes")[0]["api"]
    tax = Tax(root)
    counts: Counter = Counter()
    found: list[Found] = []
    if dump is not None:
        from_endoflife(tax, dump, eol, found, counts)
    props: list = []
    if dictionary is not None:
        entries, by, pages = dictionary
        from_dictionary(tax, entries, by, pages, api, found, counts)
        props = proposals(tax, entries, tax.names)
        if judged:
            props = from_judged(props, judged, api, found, counts)
    # one finding per product and reference: the first link that can add it, else the first that found it
    seen, unique = set(), []
    for f in sorted(found, key=lambda f: bool(f.reason)):
        if (f.file, *same(f.kind, f.value)) not in seen:
            seen.add((f.file, *same(f.kind, f.value)))
            unique.append(f)
    settle(tax, unique)
    add: dict[str, tuple] = {}
    per_file: dict[str, list] = defaultdict(list)
    for f in unique:
        if not f.reason:
            per_file[f.file].append(f)
    for rel, fs in sorted(per_file.items()):
        text, data = tax.files[rel]
        new = [{f.kind: f.value, "source": f.source} for f in fs]
        after = references.insert(text, new)
        want = {**data, "identifiers": [*(data.get("identifiers") or []), *new]}
        removed = [d for d in difflib.ndiff(text.splitlines(), after.splitlines()) if d.startswith("- ")]
        if yaml.safe_load(after) != want or removed not in ([], ["- identifiers: []"]):
            raise SystemExit(f"{rel}: the identifiers cannot be added without changing the file; it is left to a person")
        add[rel] = (new, after)
    return {"found": unique, "add": add, "counts": dict(counts), "proposals": props, "tax": tax}


def report(result: dict) -> str:
    found = result["found"]
    added = [f for f in found if not f.reason]
    c = result["counts"]
    out = ["## References the fillers already know", "",
           f"{len(result['add']):,} products get {len(added):,} references. No identifier is changed or taken out.", "",
           "| filler | link | products | references added | found, not added |", "| --- | --- | ---: | ---: | ---: |"]
    groups = defaultdict(list)
    for f in found:
        groups[(f.filler, f.link.split(" (")[0])].append(f)
    for (filler, link), fs in sorted(groups.items()):
        ok = [f for f in fs if not f.reason]
        out.append(f"| {filler} | {link} | {len({f.file for f in ok}):,} | {len(ok):,} | {len(fs) - len(ok):,} |")
    out += ["", "| added, by kind | count |", "| --- | ---: |"]
    out += [f"| {k} | {n:,} |" for k, n in sorted(Counter(f.kind for f in added).items())]
    out += ["", "| not added, by reason | count |", "| --- | ---: |"]
    reasons = Counter(re.sub(r":.*", "", f.reason) for f in found if f.reason)
    out += [f"| {r} | {n:,} |" for r, n in reasons.most_common()]
    out += ["", "| count | value |", "| --- | ---: |"]
    out += [f"| {k} | {v:,} |" for k, v in sorted(c.items())]
    out += [f"| proposals on the name alone, not judged (not added) | {len(result['proposals']):,} |", ""]
    return "\n".join(out)


def run(root: Path, out: Path, dump: dict | None, dictionary: tuple | None, write: bool = False,
        eol: dict | None = None, api: str | None = None, judged: dict | None = None) -> dict:
    result = plan(root, dump, dictionary, eol, api, judged)
    out.mkdir(parents=True, exist_ok=True)
    target = root if write else out / "data"
    for rel, (_, text) in result["add"].items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_text(text, encoding="utf-8")
    fields = ["file", "kind", "value", "source", "filler", "link", "reason"]
    for name, rows in (("added.csv", [f for f in result["found"] if not f.reason]),
                       ("withheld.csv", [f for f in result["found"] if f.reason])):
        with (out / name).open("w", newline="", encoding="utf-8") as fh:
            w = csv.writer(fh)
            w.writerow(fields)
            w.writerows([getattr(f, k) for k in fields] for f in rows)
    with (out / "proposals.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["file", "name", "publisher", "kind", "cpe", "title", "note"])
        w.writerows(result["proposals"])
    text = report(result)
    (out / "report.md").write_text(text, encoding="utf-8")
    result["report"] = text
    return result


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--dump", help="the full list of the API of endoflife (api/v1/products/full)")
    p.add_argument("--cpe-dictionary", help="the feed of the CPE dictionary of the NVD (tar.gz)")
    p.add_argument("--judged", help="the proposals on the name alone, judged (file, cpe, verdict, reason)")
    p.add_argument("--out", required=True)
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--write", action="store_true", help="write into the dataset (else OUT/data)")
    a = p.parse_args(argv)
    if not a.dump and not a.cpe_dictionary:
        p.error("give --dump, --cpe-dictionary or both")
    dump = json.loads(Path(a.dump).read_text(encoding="utf-8")) if a.dump else None
    dictionary = read_dictionary(Path(a.cpe_dictionary)) if a.cpe_dictionary else None
    judged = read_judged(Path(a.judged)) if a.judged else None
    result = run(Path(a.root), Path(a.out), dump, dictionary, a.write, judged=judged)
    print(result["report"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
