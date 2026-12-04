#!/usr/bin/env python3
"""Electric vehicles as a filler (TAX-59): the models of three lists become products in TAX, in one round,
with no AI call. The first filling by the maintainer, with only the basic logic of TAX-19: a model
only comes in with a page of the manufacturer that publishes its versions (TP1), and that page is the
source of the product and of its versions. The lint guards what goes in.

The lists are Open EV Data (the JSON of a release), the FE Guide of fueleconomy.gov (the sheet EV of
each model year, as .xlsx) and the open data of the RDW (`read_rdw`: the fully electric motor vehicles
registered in the Netherlands, one row per brand, trade name and kind). A model also comes in with a
page of the manufacturer that says itself that the model gets updates, when it publishes no versions
(TP1, TAX-67): the product then has `versions.published: false` and that page as `versions.updates`.
A row of any list is a trim of
a model: a drivetrain, a battery or a wheel size is a variant (TP3). A row belongs to the model of its brand whose words it all has, the
longest first: on the version page of the brand (referee/ev.yaml), else in Open EV Data.

What the version page publishes decides the product (Fred, 22 and 23 November 2026): one series of
versions for several models is one product, with the name the manufacturer gives the series, and the
model names as aliases; versions per model make each model a product of its own.

Every model gets one outcome with a reason (TR9):

    taken-in   it becomes a product, or part of one
    in-tax     TAX has the key or the alias of its product
    apart      set apart, with the reason: the page of the brand refuses our reader, the brand
               publishes no versions, the version page does not name the model, the brand is not
               among the 71 of TAX-59 (no version page looked for), or an error of the lint

    python tools/ev.py --oev open-ev-data.json --fe 26.xlsx --fe 27.xlsx [--rdw RDW] --out OUT [--write]

Without --write the files go to OUT/data. OUT/outcomes.json holds every model with its outcome;
OUT/report.md the count per outcome, brand and reason; OUT/apart.csv every model that is not taken in.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import keyrule  # noqa: E402
import lint  # noqa: E402
import parents  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
LIST = ROOT / "referee/ev.yaml"
OEV, FE, RDW = "open-ev-data", "fueleconomy", "rdw"
XL = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
      "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships"}


# --------------------------------------------------------------------------- reading the lists

def sheet(path: Path, name: str) -> list[list[str | None]]:
    """The rows of one sheet of an .xlsx, as text, with only the standard library."""
    with zipfile.ZipFile(path) as z:
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            for si in ET.fromstring(z.read("xl/sharedStrings.xml")).findall("m:si", XL):
                shared.append("".join(t.text or "" for t in si.iter(f"{{{XL['m']}}}t")))
        book = ET.fromstring(z.read("xl/workbook.xml"))
        rels = {r.get("Id"): r.get("Target") for r in ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))}
        targets = {s.get("name"): rels[s.get(f"{{{XL['r']}}}id")] for s in book.find("m:sheets", XL)}
        if name not in targets:
            raise SystemExit(f"{path}: no sheet {name!r}")
        target = targets[name].lstrip("/")
        target = target if target.startswith("xl/") else "xl/" + target
        rows = []
        for row in ET.fromstring(z.read(target)).iter(f"{{{XL['m']}}}row"):
            cells: dict[int, str | None] = {}
            for c in row.findall("m:c", XL):
                col = 0
                for ch in re.match(r"[A-Z]+", c.get("r")).group():
                    col = col * 26 + ord(ch) - 64
                v, kind = c.find("m:v", XL), c.get("t")
                if kind == "s" and v is not None:
                    cells[col - 1] = shared[int(v.text)]
                elif kind == "inlineStr":
                    cells[col - 1] = "".join(t.text or "" for t in c.iter(f"{{{XL['m']}}}t"))
                else:
                    cells[col - 1] = v.text if v is not None else None
            rows.append([cells.get(i) for i in range(max(cells) + 1)] if cells else [])
        return rows


@dataclass
class Row:
    source: str  # OEV or FE
    brand: str  # as the list writes it
    model: str  # the model as Open EV Data writes it; the carline for the FE Guide
    trim: str = ""  # trim and variant (Open EV Data)
    kind: str = "car"  # the kind of vehicle; the RDW gives it per vehicle (`rdw.kinds` in referee/ev.yaml)


def read_oev(path: Path) -> list[Row]:
    data = json.loads(path.read_text(encoding="utf-8"))
    out = []
    for v in data["vehicles"]:
        trim = " ".join(x for x in ((v.get("trim") or {}).get("name"), (v.get("variant") or {}).get("name")) if x)
        out.append(Row(OEV, v["make"]["name"], v["model"]["name"], trim))
    return out


def read_fe(path: Path) -> list[Row]:
    rows = sheet(path, "EV")
    head = rows[0]
    at = {name: head.index(name) for name in ("Model Year", "Division", "Carline")}
    out = []
    for r in rows[1:]:
        cell = lambda k: (r[at[k]] if len(r) > at[k] else None) or ""  # noqa: E731
        if cell("Model Year") and cell("Division") and cell("Carline"):  # a title row has only the carline
            out.append(Row(FE, cell("Division").strip(), re.sub(r"\s+", " ", cell("Carline")).strip()))
    return out


def read_rdw(folder: Path, kinds: dict, since: int = 0, at_least: int = 1, dropped: Counter | None = None) -> list[Row]:
    """The electric vehicles of the RDW, one row per brand, trade name and kind. `folder` holds
    fuel.jsonl (the kentekens of Gekentekende_voertuigen_brandstof with fuel Elektriciteit) and
    vehicles.jsonl (kenteken, voertuigsoort, merk and handelsbenaming of the motor vehicles of
    Gekentekende_voertuigen without a cylinder capacity). A vehicle in both is fully electric: a hybrid
    has a cylinder capacity.

    A vehicle first admitted before the year `since` is left out: an old vehicle converted to
    electricity keeps its first date, and is no model with software of its own. So is a trade name with
    fewer than `at_least` such vehicles: a one-off import or conversion. `dropped` counts both."""
    dropped = Counter() if dropped is None else dropped
    with (folder / "fuel.jsonl").open(encoding="utf-8") as f:
        electric = {json.loads(line)["kenteken"] for line in f if line.strip()}
    count: Counter = Counter()
    seen: set[str] = set()  # a kenteken once, also when the pages of a changing dataset overlap
    with (folder / "vehicles.jsonl").open(encoding="utf-8") as f:
        for line in f:
            v = json.loads(line) if line.strip() else {}
            if v.get("kenteken") not in electric or v.get("voertuigsoort") not in kinds or v["kenteken"] in seen:
                continue
            seen.add(v["kenteken"])
            if since and str(v.get("datum_eerste_toelating") or "0")[:4] < str(since):
                dropped["vehicles admitted before " + str(since)] += 1
                continue
            brand = re.sub(r"\s+", " ", v.get("merk") or "").strip()
            model = re.sub(r"\s+", " ", v.get("handelsbenaming") or "").strip()
            if brand and model:
                count[(brand, model, kinds[v["voertuigsoort"]])] += 1
    out = []
    for (brand, model, kind), n in count.items():
        if n < at_least:
            dropped[f"vehicles of a trade name with fewer than {at_least}"] += n
            dropped[f"trade names with fewer than {at_least} vehicles"] += 1
            continue
        out.append(Row(RDW, brand, model, kind=kind))
    return out


# --------------------------------------------------------------------------- models and products

def words(name: str) -> frozenset:
    """The words of a name as the writing rule gives them, letters and digits apart ('ID.4 AWD' and
    'ID4 AWD' -> id, 4, awd); empty if none."""
    try:
        part = keyrule.product_part(name)
    except keyrule.KeyRuleError:
        return frozenset()
    return frozenset(w for w in re.split(r"-|(?<=[a-z])(?=[0-9])|(?<=[0-9])(?=[a-z])", part) if w)


def best(names, have: frozenset) -> str | None:
    """The name of which `have` holds all words, the one with the most words first."""
    fits = [n for n in names if words(n) and words(n) <= have]
    return max(fits, key=lambda n: (len(words(n)), n)) if fits else None


@dataclass
class Model:
    brand: str
    name: str
    sources: set = field(default_factory=set)
    kinds: set = field(default_factory=set)
    rows: int = 0
    outcome: str = ""
    reason: str = ""
    product: str = ""


@dataclass
class Product:
    key: str
    publisher: str
    name: str
    versions: str  # the page: of the versions, or, with `updates`, where the manufacturer says the model gets updates
    series: bool
    models: list = field(default_factory=list)  # Model
    names: list = field(default_factory=list)  # the page's names of the models that came in
    existing: dict | None = None  # the file in TAX, for a series in TAX that gets a model as an alias
    updates: bool = False  # the manufacturer publishes no versions, but says the model gets updates (TP1, TAX-67)

    def aliases(self) -> list[str]:
        out = list((self.existing or {}).get("aliases") or []) or [keyrule.long_form(self.key, self.name)]  # TAX-54
        if self.series:
            out += [f"{self.publisher}/{keyrule.product_part(n, self.publisher)}" for n in self.names]
        return [a for a in dict.fromkeys(out) if a and a != self.key]

    def new_aliases(self) -> list[str]:
        return [a for a in self.aliases() if a not in ((self.existing or {}).get("aliases") or [])]

    def text(self) -> str:
        if self.existing is not None:
            return yaml.safe_dump({**self.existing, "aliases": self.aliases()}, sort_keys=False, allow_unicode=True, width=200)
        versions = {"published": False, "updates": self.versions} if self.updates else {"source": self.versions}
        data = {"key": self.key, "publisher": self.publisher, "name": self.name, "kind": "device",
                "source": self.versions, "versions": versions, "aliases": self.aliases()}
        return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=200)


def load_list(path: Path = LIST) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if data.get("version") != 1:
        raise SystemExit(f"{path}: not version 1")
    for brand, entry in (data.get("brands") or {}).items():
        if not entry.get("products") and not entry.get("apart"):
            raise SystemExit(f"{path}: {brand} needs products, apart or both")
        if entry.get("apart") and entry["apart"] not in data.get("reasons", {}):
            raise SystemExit(f"{path}: {brand}: unknown reason {entry['apart']!r}")
        for p in entry.get("products") or []:
            if bool(p.get("versions")) == bool(p.get("updates")):
                raise SystemExit(f"{path}: {brand}: {p.get('name')!r} needs either versions or updates")
    return data


def page_of(p: dict) -> str:
    """The page of a product of referee/ev.yaml: its versions, or where the manufacturer says it gets updates."""
    return p.get("versions") or p["updates"]


def brand_of(data: dict) -> dict[str, str]:
    """Every name of a brand in the lists (folded) -> the brand as referee/ev.yaml writes it."""
    out = {}
    for brand, entry in data["brands"].items():
        for name in [brand, *(entry.get("fueleconomy") or []), *(entry.get("rdw") or [])]:
            out[keyrule.fold(name)] = brand
    return out


def models_of(rows: list[Row], data: dict) -> tuple[list[Model], dict, list[Row]]:
    """(the models, (brand, model) -> page product of the brand, the rows of a brand the list does not
    name). Such a brand is a model of its own too, under the name the list writes."""
    brands = brand_of(data)
    oev_models: dict[str, set] = defaultdict(set)
    unknown = []
    implied = frozenset(w for n in (data.get("rdw") or {}).get("implied") or [] for w in words(n))
    for r in rows:
        if r.source == OEV and keyrule.fold(r.brand) in brands:
            oev_models[brands[keyrule.fold(r.brand)]].add(r.model)
    models: dict[tuple, Model] = {}
    page: dict[tuple, dict] = {}
    for r in rows:
        brand = brands.get(keyrule.fold(r.brand))
        if not brand:
            unknown.append(r)
            brand = r.brand
        products = (data["brands"].get(brand) or {}).get("products") or []
        have = words(f"{r.model} {r.trim}") | words(brand)  # a row of a brand has the brand's words ("2" of Polestar)
        if r.source == RDW:  # a row of the RDW is fully electric: "G80" there is the "Electrified G80"
            have |= implied
        names = {n: p for p in products for n in p["models"]}
        names.update({n: None for n in (data["brands"].get(brand) or {}).get("others") or []})  # a model of its own
        hit = best(names, have)
        if hit:
            name = hit
            if names[hit]:
                page[(brand, name)] = names[hit]
        elif r.source == OEV:
            name = r.model
        else:  # a carline or trade name: the model of Open EV Data it has, else its first word after the brand
            name = best(oev_models[brand], have)
            if not name:
                first = r.model.split()
                name = first[1] if len(first) > 1 and keyrule.fold(first[0]) == keyrule.fold(brand) else first[0]
        m = models.setdefault((brand, keyrule.fold(name)), Model(brand, name))
        m.sources.add(r.source)
        m.kinds.add(r.kind)
        m.rows += 1
    return sorted(models.values(), key=lambda m: (m.brand, m.name)), {(b, keyrule.fold(n)): p for (b, n), p in page.items()}, unknown


class Tax:
    """What TAX has: its keys and aliases, its products and its publishers."""

    def __init__(self, root: Path):
        self.keys: dict[str, str] = {}
        self.files: dict[str, dict] = {}
        for f in sorted((root / "products").glob("*/*.yaml")):
            d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            self.files[d.get("key", "")] = d
            for k in [d.get("key", ""), *(d.get("aliases") or [])]:
                self.keys.setdefault(k, d.get("key", ""))
        self.publishers = {f.stem for f in (root / "publishers").glob("*.yaml")}
        self.parents = parents.Parents(parents.read(root))  # a product at a parent and at a part of it is one product


def _set(m: Model, outcome: str, reason: str = "", product: str = "") -> None:
    m.outcome, m.reason, m.product = outcome, reason, product


def plan(rows: list[Row], root: Path = ROOT, data: dict | None = None) -> tuple[list[Model], dict, dict, list[Row]]:
    """(every model, products by key, new publishers by key: {name, source}, rows of an unknown brand)."""
    data = data or load_list()
    tax = Tax(root)
    models, page, unknown = models_of(rows, data)
    products: dict[str, Product] = {}
    publishers: dict[str, dict] = {}
    for m in models:
        entry = data["brands"].get(m.brand)
        if entry is None:
            _set(m, "apart", data["reasons"]["unsearched"])
            continue
        p = page.get((m.brand, keyrule.fold(m.name)))
        if not p:  # `apart` of a brand with products: the reason for its models that no page names
            _set(m, "apart", data["reasons"][entry.get("apart") or "other"])
            continue
        pub = entry["publisher"]["key"]
        key = f"{pub}/{keyrule.product_part(p['name'], pub)}"
        long = keyrule.long_form(key, p["name"])
        for k in [key, long, tax.parents.find(tax.keys, key, long)]:
            if k and k in tax.keys:
                have = tax.keys[k]
                alias = f"{pub}/{keyrule.product_part(m.name, pub)}"
                if p.get("series") and alias not in tax.keys and have in tax.files:
                    # a model of a series in TAX that the series does not name yet: it becomes an alias
                    prod = products.setdefault(have, Product(have, pub, p["name"], page_of(p), True,
                                                             existing=tax.files[have]))
                    prod.models.append(m)
                    prod.names.append(m.name)
                    _set(m, "taken-in", "a model of a series in TAX: an alias of it", have)
                else:
                    _set(m, "in-tax", "TAX has the key or the long form of its product", have)
                break
        else:
            prod = products.setdefault(key, Product(key, pub, p["name"], page_of(p), bool(p.get("series")),
                                                    updates=bool(p.get("updates"))))
            prod.models.append(m)
            if m.name not in prod.names:
                prod.names.append(m.name)
            _set(m, "taken-in", "", key)
            if pub not in tax.publishers and pub not in publishers:
                publishers[pub] = {"name": entry["publisher"]["name"], "source": page_of(p)}
    return models, products, publishers, unknown


def publisher_text(key: str, pub: dict) -> str:
    return yaml.safe_dump({"key": key, "name": keyrule.without_legal_form(pub["name"]), "source": pub["source"], "aliases": []},
                          sort_keys=False, allow_unicode=True, width=200)


def files_of(products: dict, publishers: dict) -> dict[str, str]:
    files = {f"publishers/{k}.yaml": publisher_text(k, v) for k, v in publishers.items()}
    files.update({f"products/{k}.yaml": p.text() for k, p in products.items()})
    return files


def guard(products: dict, publishers: dict, root: Path = ROOT) -> list:
    """The lint on everything the round writes, against TAX. Only an error sets a product apart (the
    basic logic of the first filling, TAX-19); signals stay for a person. Repeated until the lint finds
    no error. Returns all findings of the last pass."""
    data = lint.Dataset(root, detailed=set())
    while True:
        files = files_of(products, publishers)
        found = data.check(report=set(files), overrides=files)
        errors = {}
        for f in found:
            if f.level != "signal":
                errors.setdefault(f.file, f)
        if not errors:
            return found
        for rel, f in sorted(errors.items()):
            reason = f"{f.rule}: {f.message}"
            if rel.startswith("publishers/"):
                pub = rel[len("publishers/"):-len(".yaml")]
                publishers.pop(pub, None)
                gone = [k for k, p in products.items() if p.publisher == pub]
                reason = f"its publisher: {reason}"
            else:
                gone = [rel[len("products/"):-len(".yaml")]]
            for key in gone:
                for m in products.pop(key, Product(key, "", "", "", False)).models:
                    _set(m, "apart", reason, key)


# --------------------------------------------------------------------------- report and run

def report(models: list[Model], products: dict, publishers: dict, signals: list, unknown: list, rows: list,
           dropped: Counter = Counter()) -> str:
    by = Counter(m.outcome for m in models)
    per_source = Counter(r.source for r in rows)
    new = {k: p for k, p in products.items() if p.existing is None}
    grown = {k: p for k, p in products.items() if p.existing is not None}
    aliases = sum(len(p.new_aliases()) for p in products.values())
    out = [f"## Electric vehicles as a filler ({per_source[OEV]:,} rows of Open EV Data, {per_source[FE]:,} of the FE Guide, "
           f"{per_source[RDW]:,} of the RDW)", "",
           f"{len(models):,} models of {len({m.brand for m in models})} brands. {len(new)} new products, "
           f"{len(grown)} products in TAX with a model more, {aliases} new aliases, and {len(publishers)} new publishers. No AI call. {len(signals)} signals of the lint, "
           "for a person.", "",
           "| outcome | models |", "| --- | ---: |"]
    out += [f"| {o} | {by[o]:,} |" for o in ("taken-in", "in-tax", "apart")]
    kinds = sorted({k for m in models for k in m.kinds})
    out += ["", "Per kind of vehicle (a model of two kinds counts in both):", "",
            "| kind | models | taken-in | in-tax | apart | of which only in the RDW |", "| --- | ---: | ---: | ---: | ---: | ---: |"]
    for k in kinds:
        ms = [m for m in models if k in m.kinds]
        c = Counter(m.outcome for m in ms)
        out.append(f"| {k} | {len(ms):,} | {c['taken-in']} | {c['in-tax']} | {c['apart']:,} | "
                   f"{sum(1 for m in ms if m.sources == {RDW}):,} |")
    out += ["", "| outcome | reason | models | brands |", "| --- | --- | ---: | ---: |"]
    reasons: dict[tuple, list] = defaultdict(list)
    for m in models:
        if m.reason:
            reasons[(m.outcome, m.reason)].append(m)
    for (o, r), ms in sorted(reasons.items(), key=lambda x: (x[0][0], -len(x[1]))):
        out.append(f"| {o} | {r} | {len(ms)} | {len({m.brand for m in ms})} |")
    out += ["", "Products (a page marked *updates*: the manufacturer publishes no versions, but says the model gets updates):",
            "", "| key | name | models | aliases | page |", "| --- | --- | --- | --- | --- |"]
    for key, p in sorted(products.items()):
        mark = " (in TAX)" if p.existing is not None else ""
        out.append(f"| `{key}`{mark} | {p.name} | {', '.join(m.name for m in p.models)} | "
                   f"{', '.join(f'`{a}`' for a in p.new_aliases()) or '-'} | {'*updates* ' if p.updates else ''}{p.versions} |")
    if dropped:
        out += ["", "Left out of the RDW: " + "; ".join(f"{n:,} {what}" for what, n in sorted(dropped.items())) + "."]
    if unknown:
        out += ["", f"Rows of a brand that referee/ev.yaml does not name: {len(unknown):,}, of "
                    f"{len({r.brand for r in unknown}):,} brands."]
    return "\n".join(out) + "\n"


def run(oev: Path, fe: list[Path], out: Path, root: Path = ROOT, write: bool = False, data: dict | None = None,
        rdw: Path | None = None) -> dict:
    data = data or load_list()
    rows = read_oev(oev) + [r for path in fe for r in read_fe(path)]
    dropped: Counter = Counter()
    if rdw:
        conf = data.get("rdw") or {}
        rows += read_rdw(rdw, conf.get("kinds") or {}, conf.get("since", 0), conf.get("at_least", 1), dropped)
    models, products, publishers, unknown = plan(rows, root, data)
    signals = [f for f in guard(products, publishers, root) if f.level == "signal"]
    files = files_of(products, publishers)
    out.mkdir(parents=True, exist_ok=True)
    target = root if write else out / "data"
    for rel, text in files.items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_text(text, encoding="utf-8")
    text = report(models, products, publishers, signals, unknown, rows, dropped)
    (out / "report.md").write_text(text, encoding="utf-8")
    (out / "outcomes.json").write_text(json.dumps([{**asdict(m), "sources": sorted(m.sources), "kinds": sorted(m.kinds)}
                                                   for m in models],
                                                  indent=0, ensure_ascii=False) + "\n", encoding="utf-8")
    with (out / "apart.csv").open("w", newline="", encoding="utf-8") as f:  # for referee/import/
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["brand", "model", "kinds", "sources", "outcome", "reason", "product"])
        w.writerows([m.brand, m.name, " ".join(sorted(m.kinds)), " ".join(sorted(m.sources)), m.outcome, m.reason, m.product]
                    for m in models if m.outcome != "taken-in")
    return {"models": models, "products": products, "publishers": publishers, "signals": signals,
            "unknown": unknown, "report": text}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--oev", required=True, help="the JSON of a release of Open EV Data")
    p.add_argument("--fe", action="append", default=[], help="an FE Guide of fueleconomy.gov (.xlsx), once per model year")
    p.add_argument("--rdw", help="a folder with fuel.jsonl and vehicles.jsonl of the RDW (see read_rdw)")
    p.add_argument("--out", required=True)
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--write", action="store_true", help="write into the dataset (else OUT/data)")
    a = p.parse_args(argv)
    got = run(Path(a.oev), [Path(x) for x in a.fe], Path(a.out), Path(a.root), a.write, rdw=Path(a.rdw) if a.rdw else None)
    print(got["report"], end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
