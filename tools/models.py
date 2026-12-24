#!/usr/bin/env python3
"""The models of a product (TP3): how a model is designated, how a name is looked up, and how loose product
files become the models of one product without losing an identifier, an alias or a source.

A model is designated by the key of its product and the key part of its name, joined by a slash:

    apple/iphone/16-pro                  the model iPhone 16 Pro of apple/iphone
    mozilla/firefox/for-android@130.0    one version of the model Firefox for Android of mozilla/firefox

The key part of the name follows the writing rule for a product part (README), so without the brand at its start
(step 6). The product part of the key falls away at its start too, where a dash follows it. An earlier key of a
model stands in the `aliases` of its product and in the `aliases` of the model: a lookup of that key finds the
product and the model.

A part of a product, a piece that is updated with it, is designated by the key of the product and the key part of
its name, without the brand at its start, joined by `#`:

    sap/netweaver#message-server     the part Message Server of sap/netweaver

An earlier key of a part stands in the `aliases` of the part and not in those of the product. A lookup of that key,
or of the address of the part, finds the product and the part; a part that stands at more products gives them all.

Usage:
    python tools/models.py resolve NAME [NAME ...]          where a key, alias, or address of a model or part leads
    python tools/models.py convert PLAN [--write] [--root ROOT]
    python tools/models.py variant PLAN [--write] [--root ROOT]
    python tools/models.py fills [--root ROOT]               the lookup of every fill tool, per earlier key

PLAN is a CSV file with a semicolon and the header `key;product`: per loose product file the key of the
product it becomes a model of. The name of the model is the name in the loose file. An optional column
`publisher` names the publisher of the model; it is required where the loose file has another publisher than the
product. With the columns `product_key` and `product_name` instead of `product`, a product that has no file yet is made with that name, and
the sources of its models as its sources. A code at two or more models of one product goes to the product. Without --write the
conversion is only counted. With --write the product files are rewritten and the loose files removed. The
report gives, per product, the models and the number of identifiers, aliases and sources lost: always 0, or
the conversion stops before it writes anything. A product that names a loose file as its `parent` gets the key of
the product that file goes to. No network, no AI, no keys.
"""

from __future__ import annotations

import argparse
import copy
import csv
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import keyrule  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


def model_part(key: str, name: str) -> str:
    """The key part of the name of a model of the product `key`: the writing rule for a product part, without the
    brand at its start (step 6), and then without the product part of the key where a dash follows it."""
    brand, _, product = key.partition("/")
    return keyrule.without_publisher(keyrule.product_part(str(name), brand), product)


def address(key: str, name: str, version: str | None = None) -> str:
    """The address of a model: brand/product/model, with @version when one is given."""
    out = f"{key}/{model_part(key, name)}"
    return out + ("@" + keyrule.version_part(version) if version else "")


def part_address(key: str, name: str) -> str:
    """The address of a part: brand/product#part, with the part as `part_key` writes it, so without the brand at the
    start of its name. The product part stays: a part has the same key part at every product that holds it."""
    return f"{key}#{part_key(key, name).partition('/')[2]}"


def part_key(key: str, name: str) -> str:
    """The name of a part written as a key, under the brand of its product: brand/part. No product and no alias
    has this key (the lint), so a part with this key at two products is one part."""
    brand = key.split("/")[0]
    return f"{brand}/{keyrule.product_part(str(name), brand)}"


def keys_of_parts(data: dict) -> list[str]:
    """The keys that lead to a part of a product: per part its name as a key, and its earlier keys, in order."""
    out = []
    for piece in data.get("parts") or []:
        if not isinstance(piece, dict):
            continue
        try:
            out.append(part_key(data["key"], piece.get("name", "")))
        except keyrule.KeyRuleError:
            pass  # a name that gives no key; the lint refuses it
        out += piece.get("aliases") or []
    return list(dict.fromkeys(out))


def other_keys(data: dict) -> list[str]:
    """Every key besides its own that leads to a product: its aliases (with those of its models), and of its
    parts the name as a key and the earlier keys. Every fill tool looks up these, so that none writes a part again as a product of its own."""
    return [*(data.get("aliases") or []), *keys_of_parts(data)]


def split(name: str) -> tuple[str, str, str]:
    """(product key, model part, version) of a key, alias or model address; '' where a part is absent."""
    head, _, version = name.partition("@")
    pieces = head.split("/")
    if len(pieces) == 3:
        return f"{pieces[0]}/{pieces[1]}", pieces[2], version
    return head, "", version


@dataclass(frozen=True)
class Hit:
    product: str  # the key of the product
    model: str = ""  # the name of the model, or '' for the product itself
    version: str = ""
    part: str = ""  # the name of the part, or ''

    def __str__(self) -> str:
        where = self.product + (f" model {self.model!r}" if self.model else "") + (f" part {self.part!r}" if self.part else "")
        return where + (f" version {self.version}" if self.version else "")


class Index:
    """Every key, alias, model address and part address of a dataset, and where it leads."""

    def __init__(self, products: list[dict]):
        self.names: dict[str, Hit] = {}
        self.models: dict[tuple[str, str], str] = {}  # (product key, model part) -> name
        self.parts: dict[str, list[Hit]] = {}  # the name of a part as a key, or an earlier key of it -> each product with it
        self.part_at: dict[str, str] = {}  # the address of a part -> its name as a key
        for data in products:
            key = data.get("key")
            if not isinstance(key, str):
                continue
            self.names.setdefault(key, Hit(key))
            owner = {}
            for model in data.get("models") or []:
                name = str(model.get("name", ""))
                try:
                    self.models.setdefault((key, model_part(key, name)), name)
                except keyrule.KeyRuleError:
                    continue
                for alias in model.get("aliases") or []:
                    owner.setdefault(alias, name)
            for alias in data.get("aliases") or []:
                self.names.setdefault(alias, Hit(key, owner.get(alias, "")))
            for piece in data.get("parts") or []:
                name = str(piece.get("name", ""))
                try:
                    own = part_key(key, name)
                    self.part_at.setdefault(part_address(key, name), own)
                except keyrule.KeyRuleError:
                    continue
                for value in dict.fromkeys([own, *(piece.get("aliases") or [])]):
                    self.parts.setdefault(value, []).append(Hit(key, part=name))

    @classmethod
    def of(cls, root: Path) -> "Index":
        return cls([yaml.safe_load(p.read_text(encoding="utf-8")) or {}
                    for p in sorted((root / "products").glob("*/*.yaml"))])

    def find(self, name: str) -> list[Hit]:
        """Every place where a key, an alias, or the address of a model or a part leads (with its version); [] when
        there is none. Only a part can stand at more products; the product an address names comes first."""
        hit = self.resolve(name)
        if hit is not None:
            return [hit]
        head, _, version = name.partition("@")
        found = self.parts.get(self.part_at.get(head, "") if "#" in head else head, [])
        first = head.split("#")[0]
        return [Hit(h.product, version=version, part=h.part) for h in sorted(found, key=lambda h: h.product != first)]

    def resolve(self, name: str) -> Hit | None:
        """Where a key, an alias or a model address leads (with its version), or None. A part is found with `find`."""
        product, model, version = split(name)
        if model:
            found = self.models.get((product, model))
            return Hit(product, found, version) if found is not None and product in self.names else None
        hit = self.names.get(product)
        return Hit(hit.product, hit.model, version) if hit else None


# The fields of a product file that stay with the product, and those that must equal those of the product. A
# model takes over every other field of the file (sources, versions, identifiers, its lifecycle), so that a
# field the schema of a model takes is never dropped; one it does not take makes the lint refuse the result.
OWN = ("key", "publisher", "brand", "name", "kind", "aliases", "models")
NOT_AT_A_MODEL = ("parts", "parent")  # fields of a product that a model does not have
SAME = ("publisher", "brand", "kind")
URLS = ("source", "second_source", "updates", "listed")


class ConvertError(Exception):
    pass


def model_of(loose: dict) -> dict:
    """The model a loose product file becomes: its name, and every field it carried. Its key and
    its aliases become the aliases of the model."""
    for field in NOT_AT_A_MODEL:
        if loose.get(field):
            raise ConvertError(f"{loose['key']}: carries `{field}`; a model has none")
    model = {"name": loose["name"]}
    for field, value in loose.items():
        if field not in OWN and value not in (None, []):
            model[field] = value
    versions = dict(model.get("versions") or {})
    if versions.pop("regions", None):
        raise ConvertError(f"{loose['key']}: carries regions; a model has none")
    model["versions"] = versions
    model["aliases"] = [loose["key"], *(a for a in loose.get("aliases") or [] if a != loose["key"])]
    return model


def brand_of(data: dict) -> str:
    """The brand of a product: its `brand`, or its publisher where it carries none."""
    return data.get("brand") or data["publisher"]


def publisher_at_model(data: dict, product: dict, named: str | None) -> str | None:
    """The `publisher` that the loose file `data` gets as a model of `product`, or None for none (TP5). A publisher
    that is not that of the product never goes along by itself: the plan has to name (`named`) the publisher of
    the model. The publisher of the product and the brand itself need no field."""
    if not named:
        if data["publisher"] != product["publisher"]:
            raise ConvertError(f"{data['key']}: publisher {data['publisher']!r} is not that of {product['key']} "
                               f"({product['publisher']!r}); name the publisher of the model in the plan")
        return None
    return None if named in (product["publisher"], brand_of(product)) else named


def merge(product: dict, loose: list[dict], publishers: dict[str, str] | None = None) -> dict:
    """The product with the loose files as its models. Models it already has stay; an address it has is refused, and
    so is another kind or brand. `publishers` gives, per loose key, the publisher that the plan names."""
    out = dict(product)
    models = [dict(m) for m in product.get("models") or []]
    parts = {model_part(product["key"], m["name"]) for m in models}
    aliases = list(product.get("aliases") or [])
    for data in loose:
        for field, theirs, ours in (("kind", data.get("kind"), product.get("kind")),
                                    ("brand", brand_of(data), brand_of(product))):
            if theirs != ours:
                raise ConvertError(f"{data['key']}: {field} {theirs!r} is not that of {product['key']} ({ours!r})")
        publisher = publisher_at_model(data, product, (publishers or {}).get(data["key"]))
        own = model_part(product["key"], data["name"])
        if own in parts:
            raise ConvertError(f"{data['key']}: {product['key']}/{own} ({data['name']!r}) is already a model of {product['key']}")
        parts.add(own)
        model = model_of(data)
        if publisher:
            model["publisher"] = publisher
        models.append(model)
        aliases += [a for a in model["aliases"] if a not in aliases]
    if len(models) < 2:
        raise ConvertError(f"{product['key']}: one model is no model; a product with one model has no `models`")
    identifiers = shared_codes(list(product.get("identifiers") or []), models)
    order = [k for k in out if k not in ("models", "aliases", "identifiers")]
    result = {k: out[k] for k in order}
    if identifiers:
        result["identifiers"] = identifiers
    result["aliases"] = aliases
    result["models"] = models
    return result


def code_of(ident) -> tuple | None:
    """(field, value) of an identifier in the form in which the lint compares codes (TK4)."""
    import lint  # the lint loads this module; its form of a code is the one that counts
    return lint._code(ident) if isinstance(ident, dict) else None


def shared_codes(own: list, models: list) -> list:
    """The identifiers of the product after a conversion (TK4): a code stands once in a product. A code the product
    already carries leaves its models; a code at two or more models goes to the product, once, with the source of
    its first model. The models are changed in place."""
    at_product = {code_of(i) for i in own}
    count: dict = {}
    for m in models:
        for code in {code_of(i) for i in m.get("identifiers") or []}:
            count[code] = count.get(code, 0) + 1
    moved = set()
    for m in models:
        kept = []
        for ident in m.get("identifiers") or []:
            code = code_of(ident)
            if code in at_product:
                continue
            if count.get(code, 0) > 1:
                if code not in moved:
                    own.append(ident)
                    moved.add(code)
                continue
            kept.append(ident)
        if kept:
            m["identifiers"] = kept
        else:
            m.pop("identifiers", None)
    return own


def new_product(key: str, name: str, loose: list[dict]) -> dict:
    """A product that is not in TAXNMY yet, made from the files that become its models: their publisher, brand and
    kind, and as its sources the sources of its models, the most used first; its versions are those most of its
    models have. Its identifiers and aliases come from the merge."""
    first = loose[0]

    def most(values):
        counts: dict = {}
        for v in values:
            counts[v] = counts.get(v, 0) + 1
        return sorted(counts, key=lambda v: -counts[v])

    pages = most(d["source"] for d in loose if d.get("source"))
    versions = most(yaml.safe_dump(d["versions"], sort_keys=True) for d in loose if d.get("versions"))
    out = {"key": key, "publisher": first["publisher"]}
    if first.get("brand"):
        out["brand"] = first["brand"]
    out.update({"name": name, "kind": first["kind"], "source": pages[0]})
    if len(pages) > 1:
        out["second_source"] = pages[1]
    out["versions"] = yaml.safe_load(versions[0])
    return out


def values(data: dict) -> dict[str, list]:
    """What a conversion must not lose, as comparable values: identifiers, aliases and keys, and sources."""
    def idents(d):
        return [repr(code_of(i)) for i in d.get("identifiers") or []]

    def sources(node, field=""):
        """Every page in a product or model, outside its identifiers and models, with the field it is in."""
        if isinstance(node, dict):
            return [s for k, v in node.items() if k not in ("identifiers", "models") for s in sources(v, k)]
        if isinstance(node, list):
            return [s for v in node for s in sources(v, field)]
        return [f"{field} {node}"] if field in URLS and isinstance(node, str) else []

    parts = [data, *(data.get("models") or [])]
    return {
        "identifiers": [i for d in parts for i in idents(d)],
        "aliases": [a for d in parts for a in [d.get("key"), *other_keys(d)] if a],
        "sources": [s for d in parts for s in sources(d)],
    }


def lost(before: list[dict], *after: dict) -> dict[str, int]:
    """Per kind of value, how many of the files before a conversion are not in the products after it."""
    have = [values(d) for d in after]
    out = {}
    for kind in ("identifiers", "aliases", "sources"):
        wanted = {v for d in before for v in values(d)[kind]}
        out[kind] = len(wanted - {v for h in have for v in h[kind]})
    return out


def dump(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=200)


def children(root: Path, moved: dict[str, str], products: dict[str, dict]) -> int:
    """Give every product whose parent is a key in `moved` (key -> the key of the product it goes to) the new key as
    its parent. `products` maps a key to the data that is about to be written: a product in it is changed there, and
    any other product that changes is added. Returns how many products changed."""
    changed = 0
    for path in sorted((root / "products").glob("*/*.yaml")):
        text = path.read_text(encoding="utf-8")
        if not re.search(r"^parent:", text, re.M):
            continue
        data = yaml.safe_load(text)
        if data["key"] in moved:
            continue  # it goes itself
        data = products.get(data["key"], data)
        parent = data.get("parent") or {}
        new = moved.get(parent.get("key"))
        if not new:
            continue
        if new == data["key"]:
            raise ConvertError(f"{new}: its parent {parent['key']} would go to {new} itself; a product is no parent of itself")
        data["parent"] = {**parent, "key": new}
        products[data["key"]] = data
        changed += 1
    return changed


def read_plan(path: Path) -> dict[str, list[str]]:
    """product key -> [loose key], in the order of the plan. The key of the product stands in the column
    `product` or `product_key`."""
    out: dict = {}
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            product = (row.get("product_key") or row["product"]).strip()
            out.setdefault(product, []).append(row["key"].strip())
    return out


def read_names(path: Path) -> dict[str, str]:
    """product key -> the name of a product that is not in TAXNMY yet (column `product_name`), where the plan
    gives one."""
    out: dict = {}
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            if (row.get("product_name") or "").strip() and row.get("product_key"):
                out.setdefault(row["product_key"].strip(), row["product_name"].strip())
    return out


def read_publishers(path: Path) -> dict[str, str]:
    """loose key -> the publisher of the model (column `publisher`), where the plan gives one."""
    with path.open(encoding="utf-8", newline="") as f:
        return {row["key"].strip(): row["publisher"].strip() for row in csv.DictReader(f, delimiter=";")
                if (row.get("publisher") or "").strip()}


def convert(root: Path, plan: dict[str, list[str]], write: bool = False,
            names: dict[str, str] | None = None, publishers: dict[str, str] | None = None) -> list[dict]:
    """Convert per the plan; one report row per product. A product that has no file yet is made when `names`
    gives its name. `publishers` gives the publisher of a model, per loose key. A product that names a loose
    file as its parent gets the key of the product that file goes to. Nothing is written unless every product converts and loses nothing."""
    def read(key):
        path = root / "products" / f"{key}.yaml"
        if not path.is_file():
            raise ConvertError(f"{key}: no file {path.relative_to(root)}")
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    rows, writes, gone_keys = [], {}, []
    for key, items in plan.items():
        loose = [read(k) for k in items]
        made = not (root / "products" / f"{key}.yaml").is_file() and key in (names or {})
        product = new_product(key, names[key], loose) if made else read(key)
        if any(d["key"] == key for d in loose):
            raise ConvertError(f"{key}: a product is no model of itself")
        after = merge(product, loose, publishers)
        gone = lost([product, *loose], after)
        if any(gone.values()):
            raise ConvertError(f"{key}: the conversion would lose {gone}")
        rows.append({"product": key, "new": int(made), "models": len(after["models"]),
                     **{f"lost_{k}": v for k, v in gone.items()}})
        writes[key] = after
        gone_keys += [d["key"] for d in loose]
    children(root, {k: key for key, items in plan.items() for k in items}, writes)
    if write:
        for key, after in writes.items():
            (root / "products" / f"{key}.yaml").parent.mkdir(parents=True, exist_ok=True)
            (root / "products" / f"{key}.yaml").write_text(dump(after), encoding="utf-8")
        for k in gone_keys:
            (root / "products" / f"{k}.yaml").unlink()
    return rows


class Variant:
    """A model that is a variant of another model: it leaves its product, and its keys become aliases of that
    model. The plan is a CSV file with a semicolon and the header `key;product;basis`, and optionally `into`: an
    earlier key of the model, its product, the name of the model it is a variant of, and the product of that model
    when it is another one. Its identifiers go with it (a code stands once in a product, TK4). Its pages go to the
    free page field of that model; a page that finds no free field goes to the `alias_sources` of that model, as the
    source of the earlier key in the plan, and is reported. Versions and other fields (its lifecycle) that differ are
    reported only."""

    @staticmethod
    def read(path: Path) -> list[tuple[str, str, str, str]]:
        with path.open(encoding="utf-8", newline="") as f:
            return [(r["key"].strip(), r["product"].strip(), r["basis"].strip(),
                     (r.get("into") or r["product"]).strip())
                    for r in csv.DictReader(f, delimiter=";")]

    @staticmethod
    def find(data: dict, key: str) -> int:
        for i, m in enumerate(data.get("models") or []):
            if key in (m.get("aliases") or []):
                return i
        raise ConvertError(f"{key}: no model of {data['key']} has this key")

    @staticmethod
    def basis(data: dict, name: str) -> dict:
        for m in data.get("models") or []:
            if model_part(data["key"], m["name"]) == model_part(data["key"], name):
                return m
        raise ConvertError(f"{data['key']}: no model {name!r}")


def make_variant(products: dict[str, dict], key: str, product: str, basis: str, into: str | None = None) -> dict:
    """Make the model with the earlier key `key` a variant of the model `basis` (of `into`, or of its own product).
    `products` maps a product key to its data and is changed in place. Returns what did not fit: the pages
    that went to `alias_sources`, and the versions and other fields of the variant that its basis does not carry."""
    into = into or product
    src, dst = products[product], products[into]
    for field in SAME:
        if src.get(field) != dst.get(field):
            raise ConvertError(f"{key}: {field} {src.get(field)!r} is not that of {into} ({dst.get(field)!r})")
    i = Variant.find(src, key)
    target = Variant.basis(dst, basis)
    if target is src["models"][i]:
        raise ConvertError(f"{key}: a model is no variant of itself")
    theirs, ours = src["models"][i].get("publisher") or src["publisher"], target.get("publisher") or dst["publisher"]
    if theirs != ours:
        raise ConvertError(f"{key}: publisher {theirs!r} is not that of the model {target['name']!r} ({ours!r}); "
                           "a variant has the publisher of its basis")
    model = src["models"].pop(i)
    if len(src["models"]) < 2:
        raise ConvertError(f"{product}: one model is no model; a product with one model has no `models`")
    names = model.get("aliases") or []
    target["aliases"] = [*(target.get("aliases") or []), *(a for a in names if a not in (target.get("aliases") or []))]
    if into != product:
        src["aliases"] = [a for a in src.get("aliases") or [] if a not in names]
    dst["aliases"] = [*(dst.get("aliases") or []), *(a for a in names if a not in (dst.get("aliases") or []))]
    have = {code_of(x) for x in [*(dst.get("identifiers") or []), *(m for t in dst["models"]
                                                                       for m in t.get("identifiers") or [])]}
    moved = [x for x in model.get("identifiers") or [] if code_of(x) not in have]
    if moved:
        target["identifiers"] = [*(target.get("identifiers") or []), *moved]
    sources = [*(target.get("alias_sources") or []), *(model.get("alias_sources") or [])]
    left = {"pages": [], "versions": None, "lifecycle": None}
    for field in ("source", "second_source"):
        page = model.get(field)
        if not page or page in (target.get("source"), target.get("second_source")):
            continue
        if not target.get("second_source"):
            target["second_source"] = page
        else:
            left["pages"].append(page)
            if {"alias": key, "source": page} not in sources:
                sources.append({"alias": key, "source": page})
    if sources:
        target["alias_sources"] = sources
    if model.get("versions") and model["versions"] != target.get("versions"):
        left["versions"] = model["versions"]
    def rest(m):
        return {f: v for f, v in m.items() if f not in ("name", "aliases", "alias_sources", "identifiers", *URLS, "versions")}
    life = rest(model)
    if life != rest(target):
        left["lifecycle"] = life
    return left


def variants(root: Path, plan: list[tuple[str, str, str, str]], write: bool = False) -> list[dict]:
    """Apply a plan of variants; one report row per variant. Nothing is written unless every row applies and no
    identifier or alias is lost."""
    products: dict[str, dict] = {}

    def read(key):
        if key not in products:
            path = root / "products" / f"{key}.yaml"
            if not path.is_file():
                raise ConvertError(f"{key}: no file {path.relative_to(root)}")
            products[key] = yaml.safe_load(path.read_text(encoding="utf-8"))
        return products[key]

    rows, moved = [], {}
    for key, product, basis, into in plan:
        model = read(product)["models"][Variant.find(read(product), key)]
        moved.update({a: into for a in model["aliases"]})
        before = [copy.deepcopy(read(product))] + ([copy.deepcopy(read(into))] if into != product else [])
        left = make_variant(products, key, product, basis, into)
        gone = lost(before, *(products[k] for k in {product, into}))
        if gone["identifiers"] or gone["aliases"]:
            raise ConvertError(f"{key}: making it a variant would lose {gone}")
        rows.append({"key": key, "product": into, "model": basis, "pages_at_alias": len(left["pages"]),
                     "pages": " ".join(left["pages"]), "versions_differ": int(bool(left["versions"])),
                     "lifecycle_differs": int(left["lifecycle"] is not None)})
    children(root, moved, products)
    if write:
        for key, data in products.items():
            (root / "products" / f"{key}.yaml").write_text(dump(data), encoding="utf-8")
    return rows


def earlier_keys(root: Path) -> list[tuple[str, str, str, str]]:
    """(key, product key, publisher, name of the model or part) for every earlier key of a model, and every key that
    leads to a part (its name as a key, its earlier keys), in the dataset."""
    out = []
    for path in sorted((root / "products").glob("*/*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for model in data.get("models") or []:
            for alias in model.get("aliases") or []:
                out.append((alias, data["key"], data["publisher"], str(model["name"])))
        for piece in data.get("parts") or []:
            for key in keys_of_parts({"key": data["key"], "parts": [piece]}):
                out.append((key, data["key"], data["publisher"], str(piece["name"])))
    return out


def fills(root: Path) -> dict[str, list[str]]:
    """Per fill tool, the earlier keys of models and the keys of parts that its own lookup finds nowhere in TAXNMY: those a round of that
    tool would write again as a product of its own. A key the lookup leads to another product (the same name under
    another brand of the publisher) is not written. For winget, a key counts when the round would take it in. A
    local check on the whole dataset; the tests check the same on a small one."""
    import csaf
    import cveround
    import endoflife
    import ev
    import group
    import homebrew
    import importer
    import winget

    keys = earlier_keys(root)
    tax = csaf.Tax(root)
    eol = endoflife.Tax(root, [endoflife.PAGE])
    evs = ev.Tax(root).keys
    brew = homebrew.Known(root).owner_of
    cves = cveround.Data(root).keys
    index = importer.existing_index(root)
    groups: dict = {}
    packages = []
    for old, _, publisher, name in keys:
        head, part_ = old.split("/", 1)
        # The package carries the earlier key: its first part as publisher (the publisher, or a brand of it) and the
        # rest as its name, so that winget looks up that key, as its own round does for a package of that name.
        packages.append(winget.Package(id=f"{head}.{part_}", folder=f"manifests/x/{head}/{part_}", version="1",
                                       publisher=head, name=part_))
    try:
        winget.plan(packages, root)
    except Exception as exc:  # noqa: BLE001 - a fill tool that cannot run here is reported, not hidden
        packages = [dict(error=str(exc))]
    out: dict = {k: [] for k in ("csaf and lvfs", "endoflife", "ev", "homebrew", "cveround", "importer", "group", "winget")}
    for i, (old, _, publisher, name) in enumerate(keys):
        if not tax.has(old, name, []):
            out["csaf and lvfs"].append(old)
        if not eol.has(old, name, publisher):
            out["endoflife"].append(old)
        if not evs.get(old):
            out["ev"].append(old)
        if not brew.get(old):
            out["homebrew"].append(old)
        if not cves.get(old):
            out["cveround"].append(old)
        if not index.get(publisher, {}).get(old.split("/", 1)[1]):
            out["importer"].append(old)
        if publisher not in groups:
            groups[publisher] = {a: e["key"] for e in group.existing_products(root, publisher) for a in [e["key"], *e["aliases"]]}
        if not groups[publisher].get(old):
            out["group"].append(old)
        pkg = packages[i] if i < len(packages) and not isinstance(packages[i], dict) else None
        if pkg is None or pkg.outcome == "taken-in":
            out["winget"].append(old)
    return out


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)
    r = sub.add_parser("resolve")
    r.add_argument("names", nargs="+")
    r.add_argument("--root", default=str(REPO))
    c = sub.add_parser("convert")
    c.add_argument("plan")
    c.add_argument("--write", action="store_true")
    c.add_argument("--root", default=str(REPO))
    v = sub.add_parser("variant")
    v.add_argument("plan")
    v.add_argument("--write", action="store_true")
    v.add_argument("--root", default=str(REPO))
    f = sub.add_parser("fills")
    f.add_argument("--root", default=str(REPO))
    args = p.parse_args(argv[1:])
    root = Path(args.root)
    if args.command == "fills":
        found = fills(root)
        print(f"{len(earlier_keys(root))} earlier keys of models and keys of parts")
        for tool, missed in found.items():
            print(f"{tool}: {len(missed)} would be written again as a product of its own" + (f": {', '.join(missed[:10])}" if missed else ""))
        return 1 if any(found.values()) else 0
    if args.command == "resolve":
        index = Index.of(root)
        for name in args.names:
            print(f"{name}: {'; '.join(map(str, index.find(name))) or 'not in TAXNMY'}")
        return 0
    if args.command == "variant":
        try:
            rows = variants(root, Variant.read(Path(args.plan)), args.write)
        except ConvertError as exc:
            print(f"not changed: {exc}", file=sys.stderr)
            return 1
        for row in rows:
            print(";".join(f"{k}={v}" for k, v in row.items()))
        print(f"{len(rows)} variants; pages at an alias: {sum(r['pages_at_alias'] for r in rows)}" + ("" if args.write else " (dry)"))
        return 0
    try:
        rows = convert(root, read_plan(Path(args.plan)), args.write, read_names(Path(args.plan)),
                       read_publishers(Path(args.plan)))
    except ConvertError as exc:
        print(f"not converted: {exc}", file=sys.stderr)
        return 1
    for row in rows:
        print(";".join(f"{k}={v}" for k, v in row.items()))
    total = {k: sum(r[k] for r in rows) for k in ("models", "lost_identifiers", "lost_aliases", "lost_sources")}
    print(f"{len(rows)} products ({sum(r['new'] for r in rows)} new), {total['models']} models; lost: {total['lost_identifiers']} identifiers, "
          f"{total['lost_aliases']} aliases, {total['lost_sources']} sources" + ("" if args.write else " (dry)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
