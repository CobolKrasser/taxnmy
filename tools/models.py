#!/usr/bin/env python3
"""The models of a product (TP3): how a model is designated, how a name is looked up, and how loose product
files become the models of one product without losing an identifier, an alias or a source.

A model is designated by the key of its product and the key part of its mark, joined by a slash:

    mozilla/firefox/android          the model Android of mozilla/firefox
    mozilla/firefox/android@130.0    one version of that model

The key part of the mark follows the writing rule for a product part (README). An earlier key of a model
stands in the `aliases` of its product and in the `aliases` of the model: a lookup of that key finds the
product and the model.

Usage:
    python tools/models.py resolve NAME [NAME ...]          where a key, alias or model address leads
    python tools/models.py convert PLAN [--write] [--root ROOT]

PLAN is a CSV file with a semicolon and the header `key;product;mark`: per loose product file the key of the
product it becomes a model of, and the mark of that model as the publisher writes it. Without --write the
conversion is only counted. With --write the product files are rewritten and the loose files removed. The
report gives, per product, the models and the number of identifiers, aliases and sources lost: always 0, or
the conversion stops before it writes anything. No network, no AI, no keys.
"""

from __future__ import annotations

import argparse
import csv
import sys
from dataclasses import dataclass
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import keyrule  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


def part(mark: str) -> str:
    """The key part of a mark: the writing rule for a product part, without step 6."""
    return keyrule.product_part(str(mark))


def address(key: str, mark: str, version: str | None = None) -> str:
    """The address of a model: brand/product/model, with @version when one is given."""
    out = f"{key}/{part(mark)}"
    return out + ("@" + keyrule.version_part(version) if version else "")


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
    model: str = ""  # the mark of the model, or '' for the product itself
    version: str = ""

    def __str__(self) -> str:
        where = self.product + (f" model {self.model!r}" if self.model else "")
        return where + (f" version {self.version}" if self.version else "")


class Index:
    """Every key, alias and model address of a dataset, and where it leads."""

    def __init__(self, products: list[dict]):
        self.names: dict[str, Hit] = {}
        self.models: dict[tuple[str, str], str] = {}  # (product key, model part) -> mark
        for data in products:
            key = data.get("key")
            if not isinstance(key, str):
                continue
            self.names.setdefault(key, Hit(key))
            owner = {}
            for model in data.get("models") or []:
                mark = str(model.get("mark", ""))
                try:
                    self.models.setdefault((key, part(mark)), mark)
                except keyrule.KeyRuleError:
                    continue
                for alias in model.get("aliases") or []:
                    owner.setdefault(alias, mark)
            for alias in data.get("aliases") or []:
                self.names.setdefault(alias, Hit(key, owner.get(alias, "")))

    @classmethod
    def of(cls, root: Path) -> "Index":
        return cls([yaml.safe_load(p.read_text(encoding="utf-8")) or {}
                    for p in sorted((root / "products").glob("*/*.yaml"))])

    def resolve(self, name: str) -> Hit | None:
        """Where a key, an alias or a model address leads (with its version), or None."""
        product, model, version = split(name)
        if model:
            mark = self.models.get((product, model))
            return Hit(product, mark, version) if mark is not None and product in self.names else None
        hit = self.names.get(product)
        return Hit(hit.product, hit.model, version) if hit else None


# The fields of a product file that stay with the product, and those that must equal those of the product. A
# model takes over every other field of the file (sources, versions, identifiers, its lifecycle), so that a
# field the schema of a model takes is never dropped; one it does not take makes the lint refuse the result.
OWN = ("key", "publisher", "brand", "name", "kind", "aliases", "models")
SAME = ("publisher", "brand", "kind")
URLS = ("source", "second_source", "updates", "listed")


class ConvertError(Exception):
    pass


def model_of(loose: dict, mark: str) -> dict:
    """The model a loose product file becomes: its mark, its name, and every field it carried. Its key and
    its aliases become the aliases of the model."""
    model = {"mark": mark, "name": loose["name"]}
    for field, value in loose.items():
        if field not in OWN and value not in (None, []):
            model[field] = value
    versions = dict(model.get("versions") or {})
    if versions.pop("regions", None):
        raise ConvertError(f"{loose['key']}: carries regions; a model has none")
    model["versions"] = versions
    model["aliases"] = [loose["key"], *(a for a in loose.get("aliases") or [] if a != loose["key"])]
    return model


def merge(product: dict, loose: list[tuple[dict, str]]) -> dict:
    """The product with the loose files as its models. Models it already has stay; a mark it has is refused."""
    out = dict(product)
    models = [dict(m) for m in product.get("models") or []]
    marks = {part(m["mark"]) for m in models}
    aliases = list(product.get("aliases") or [])
    for data, mark in loose:
        for field in SAME:
            if data.get(field) != product.get(field):
                raise ConvertError(f"{data['key']}: {field} {data.get(field)!r} is not that of {product['key']} "
                                   f"({product.get(field)!r})")
        if part(mark) in marks:
            raise ConvertError(f"{data['key']}: mark {mark!r} is already a model of {product['key']}")
        marks.add(part(mark))
        model = model_of(data, mark)
        models.append(model)
        aliases += [a for a in model["aliases"] if a not in aliases]
    if len(models) < 2:
        raise ConvertError(f"{product['key']}: one model is no model; a product with one model has no `models`")
    order = [k for k in out if k != "models"]
    result = {k: out[k] for k in order}
    result["aliases"] = aliases
    result["models"] = models
    return result


def values(data: dict) -> dict[str, list]:
    """What a conversion must not lose, as comparable values: identifiers, aliases and keys, and sources."""
    def idents(d):
        return [yaml.safe_dump(i, sort_keys=True) for i in d.get("identifiers") or []]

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
        "aliases": [a for d in parts for a in [d.get("key"), *(d.get("aliases") or [])] if a],
        "sources": [s for d in parts for s in sources(d)],
    }


def lost(before: list[dict], after: dict) -> dict[str, int]:
    """Per kind of value, how many of the files before a conversion are not in the product after it."""
    have = values(after)
    out = {}
    for kind in ("identifiers", "aliases", "sources"):
        wanted = [v for d in before for v in values(d)[kind]]
        out[kind] = len(set(wanted) - set(have[kind]))
    return out


def dump(data: dict) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=200)


def read_plan(path: Path) -> dict[str, list[tuple[str, str]]]:
    """product key -> [(loose key, mark)], in the order of the plan."""
    out: dict = {}
    with path.open(encoding="utf-8", newline="") as f:
        for row in csv.DictReader(f, delimiter=";"):
            out.setdefault(row["product"].strip(), []).append((row["key"].strip(), row["mark"].strip()))
    return out


def convert(root: Path, plan: dict[str, list[tuple[str, str]]], write: bool = False) -> list[dict]:
    """Convert per the plan; one report row per product. Nothing is written unless every product converts
    and loses nothing."""
    def read(key):
        path = root / "products" / f"{key}.yaml"
        if not path.is_file():
            raise ConvertError(f"{key}: no file {path.relative_to(root)}")
        return yaml.safe_load(path.read_text(encoding="utf-8"))

    rows, writes = [], []
    for key, items in plan.items():
        product = read(key)
        loose = [(read(k), mark) for k, mark in items]
        if any(d["key"] == key for d, _ in loose):
            raise ConvertError(f"{key}: a product is no model of itself")
        after = merge(product, loose)
        gone = lost([product] + [d for d, _ in loose], after)
        if any(gone.values()):
            raise ConvertError(f"{key}: the conversion would lose {gone}")
        rows.append({"product": key, "models": len(after["models"]), **{f"lost_{k}": v for k, v in gone.items()}})
        writes.append((key, after, [d["key"] for d, _ in loose]))
    if write:
        for key, after, gone_keys in writes:
            (root / "products" / f"{key}.yaml").write_text(dump(after), encoding="utf-8")
            for k in gone_keys:
                (root / "products" / f"{k}.yaml").unlink()
    return rows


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
    args = p.parse_args(argv[1:])
    root = Path(args.root)
    if args.command == "resolve":
        index = Index.of(root)
        for name in args.names:
            hit = index.resolve(name)
            print(f"{name}: {hit if hit else 'not in TAXNMY'}")
        return 0
    try:
        rows = convert(root, read_plan(Path(args.plan)), args.write)
    except ConvertError as exc:
        print(f"not converted: {exc}", file=sys.stderr)
        return 1
    for row in rows:
        print(";".join(f"{k}={v}" for k, v in row.items()))
    total = {k: sum(r[k] for r in rows) for k in ("models", "lost_identifiers", "lost_aliases", "lost_sources")}
    print(f"{len(rows)} products, {total['models']} models; lost: {total['lost_identifiers']} identifiers, "
          f"{total['lost_aliases']} aliases, {total['lost_sources']} sources" + ("" if args.write else " (dry)"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
