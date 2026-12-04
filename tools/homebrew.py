#!/usr/bin/env python3
"""Homebrew casks as a filler: the casks of `cask.json` become products in TAX, or a reference on a
product TAX has, in one round, with no AI call. A cask names no publisher. Only a cask whose homepage
lies on the domain of a publisher TAX knows is placed; the publisher is then that one.

Which casks the round reads: the living ones. A font (`font-…`) is no software, and a cask that is
deprecated or disabled gets no updates; they are left out and not counted.

Per cask one outcome with a reason (TR9):

    in-tax     a product of TAX has its token, or the one product of its publisher with its name:
               that product gets the token as a `homebrew` identifier and changes no further
    taken-in   it becomes a product of the publisher of its domain, or part of one: a variant of a
               cask (`@beta`, `@nightly`, a language) is the product of the cask it is a variant of
    apart      its homepage lies on a site with many owners, so the domain names no publisher; more
               than one product of the publisher fits its name; no key can be made from it (TK2);
               or the lint finds an error in its file
    later      the domain of its homepage is the domain of no publisher in TAX: the publisher is
               still to be found

The page of the cask (`fillers.homebrew` in referee/sites.yaml) is the source of a new product and
of its versions. The rules name no brand and no product (TG4).

    python tools/homebrew.py --casks cask.json --out OUT
    python tools/homebrew.py --casks cask.json --out OUT --write

Without --write the files go to OUT/data. OUT/outcomes.json holds every cask with its outcome;
OUT/report.md the count per outcome and per reason; OUT/apart.csv every cask the round does not
place (apart or later), with its reason.
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass, field
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import census  # noqa: E402
import keyrule  # noqa: E402
import lint  # noqa: E402
import sites  # noqa: E402
import winget  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PAGE = sites.value("fillers")["homebrew"]  # where Homebrew describes a cask (referee/sites.yaml, TG4)
FONT = "font-"


@dataclass
class Cask:
    token: str
    name: str
    homepage: str = ""
    desc: str = ""
    outcome: str = ""
    reason: str = ""
    product: str = ""  # the key of the product it is (part of), or is in TAX as
    publisher: str = ""  # the key of the publisher of its domain

    @property
    def page(self) -> str:
        return PAGE.format(token=self.token)

    @property
    def base(self) -> str:
        """The cask this one is a variant of: the token before `@`."""
        return self.token.split("@", 1)[0]


@dataclass
class Product:
    key: str
    publisher: str
    name: str
    members: list = field(default_factory=list)  # Cask; the first one is the source

    def text(self) -> str:
        page = self.members[0].page
        data = {"key": self.key, "publisher": self.publisher, "name": self.name, "kind": "software",
                "source": page, "versions": {"source": page},
                "identifiers": [{"homebrew": c.token, "source": c.page} for c in sorted(self.members, key=lambda c: c.token)],
                "aliases": [a for a in [keyrule.long_form(self.key, self.name)] if a]}
        return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=200)


def living(data: list) -> list[dict]:
    """The casks the round reads: no font, nothing deprecated or disabled."""
    return [c for c in data if not str(c.get("token", "")).startswith(FONT)
            and not c.get("deprecated") and not c.get("disabled")]


def read(path: Path) -> list[Cask]:
    out = []
    for c in living(json.loads(path.read_text(encoding="utf-8"))):
        names = [n for n in c.get("name") or [] if isinstance(n, str) and n.strip()]
        out.append(Cask(token=c["token"], name=(names[0] if names else c["token"]).strip(),
                        homepage=(c.get("homepage") or "").strip(), desc=(c.get("desc") or "").strip()))
    return sorted(out, key=lambda c: c.token)


def base_name(name: str) -> str:
    """The name without a part that is a version (TP3) or a channel in brackets: "App (Beta)" is "App"."""
    out = re.sub(r"\s*[(\[][^)\]]*[)\]]\s*$", "", name).strip()
    out = winget.base_name(out or name, "")
    return out or name


def _set(c: Cask, outcome: str, reason: str = "", product: str = "") -> None:
    c.outcome, c.reason, c.product = outcome, reason, product


class Known:
    """What the round needs from TAX: the publishers by domain, and per publisher its software products
    by every name they go by."""

    def __init__(self, root: Path):
        self.tax = census.Tax(root)
        self.homebrew: dict[str, str] = {}  # token -> key
        self.owner_of: dict[str, str] = {}  # a key or alias in TAX -> the key of its product
        self.names: dict[str, dict[str, set]] = defaultdict(lambda: defaultdict(set))
        self.labels: dict[str, set] = defaultdict(set)  # a folded name of a publisher -> its keys
        for key, p in self.tax.publishers.items():
            for n in [key, p.get("name", ""), *(p.get("aliases") or [])]:
                for folded in (census.fold(n), census.fold_company(n)):
                    if folded:
                        self.labels[folded].add(key)
        for f in sorted((root / "products").glob("*/*.yaml")):
            d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            key = d.get("key", "")
            for k in [key, *(d.get("aliases") or [])]:
                self.owner_of.setdefault(k, key)
            for ident in d.get("identifiers") or []:
                if "homebrew" in ident:
                    self.homebrew[str(ident["homebrew"])] = key
            if d.get("kind") != "software":
                continue
            pub = d.get("publisher") or f.parent.name
            pubname = (self.tax.publishers.get(pub) or {}).get("name", pub)
            for n in [d.get("name", ""), key.split("/")[-1], *[a.split("/")[-1] for a in d.get("aliases") or []]]:
                for folded in (census.fold(n), census.fold(f"{pubname} {n}")):
                    if folded:
                        self.names[pub][folded].add(key)

    def publisher(self, homepage: str) -> tuple[str | None, str]:
        """(the publisher of the domain of the homepage, the owner as the address shows it)."""
        owner = census.owner(homepage) if homepage else None
        if not owner or "/" in owner:
            return None, owner or ""
        return self.tax.by_domain.get(owner), owner

    def by_label(self, owner: str, names: list[str]) -> set[str]:
        """The products with this name of a publisher whose name is the first label of the domain:
        "Rocket" on acme.com is a product of the publisher Acme that is named Rocket."""
        found = set()
        for pub in self.labels.get(census.fold(owner.split(".")[0]), ()):
            found |= self.products(pub, names)
        return found

    def products(self, pub: str, names: list[str]) -> set[str]:
        pubname = (self.tax.publishers.get(pub) or {}).get("name", pub)
        found = set()
        for n in names:
            for folded in (census.fold(n), census.fold(f"{pubname} {n}")):
                found |= self.names[pub].get(folded, set())
        return found


def plan(casks: list[Cask], root: Path = ROOT) -> tuple[dict, dict]:
    """(products by key, products in TAX by key: the casks whose token they get). Every cask gets its
    outcome here or in `guard` (the lint)."""
    known = Known(root)
    products: dict[str, Product] = {}
    extend: dict[str, list] = defaultdict(list)
    on = dict(known.homebrew)

    def in_tax(c: Cask, reason: str, key: str) -> None:
        _set(c, "in-tax", reason, key)
        if c.token not in on:
            extend[key].append(c)
            on[c.token] = key

    variants = []
    tokens = {c.token for c in casks}
    for c in casks:
        if c.token in on:
            _set(c, "in-tax", "its token is on a product in TAX", on[c.token])
            continue
        if c.base != c.token and c.base in tokens:
            variants.append(c)  # after the casks they are a variant of
            continue
        pub, owner = known.publisher(c.homepage)
        c.publisher = pub or ""
        if pub is None and owner and "/" not in owner:
            found = known.by_label(owner, [base_name(c.name), c.name, c.base])
            if len(found) == 1:
                in_tax(c, "the one product with its name of the publisher that the domain names: it gets the token",
                       next(iter(found)))
                continue
        if pub is None:
            if not owner or "/" in owner:
                _set(c, "apart", "its homepage lies on a site with many owners: the domain names no publisher")
            else:
                _set(c, "later", "the domain of its homepage is the domain of no publisher in TAX")
            continue
        name = base_name(c.name) if c.base == c.token else base_name(re.sub(r"@.*$", "", c.name))
        found = known.products(pub, [name, c.name, c.base])
        if len(found) == 1:
            in_tax(c, "the one product of the publisher of its domain with its name: it gets the token", next(iter(found)))
            continue
        if found:
            _set(c, "apart", f"{len(found)} products of the publisher of its domain have its name: " + ", ".join(sorted(found)))
            continue
        try:
            part = keyrule.product_part(name, pub)
        except keyrule.KeyRuleError:
            _set(c, "apart", "a name outside the Latin script, so no key (TK2)")
            continue
        key = f"{pub}/{part}"
        long = keyrule.long_form(key, name)
        if key not in known.owner_of and long in known.owner_of:
            key = long
        if key in known.owner_of:
            in_tax(c, "its key is a key or alias in TAX (TK3): the product gets the token", known.owner_of[key])
            continue
        prod = products.setdefault(key, Product(key=key, publisher=pub, name=name))
        prod.members.append(c)
        _set(c, "taken-in", "", key)
    by_token = {c.token: c for c in casks}
    for c in variants:
        first = by_token[c.base]
        if first.outcome in ("later", "apart") and not on.get(c.base):
            _set(c, first.outcome, f"a variant of a cask that is {first.outcome}: {first.reason}")
            continue
        c.publisher = first.publisher
        base = on.get(c.base) or next((k for k, p in products.items() if any(m.token == c.base for m in p.members)), None)
        if base is None:
            found = known.products(c.publisher, [base_name(c.name), c.base])
            base = next(iter(found)) if len(found) == 1 else None
        if base is None:
            _set(c, "apart", "a variant of a cask that the round does not place")
        elif base in products:
            products[base].members.append(c)
            _set(c, "taken-in", "a variant of a cask (TP3): part of its product", base)
        else:
            in_tax(c, "a variant of a cask whose product is in TAX (TP3): it gets the token", base)
    for prod in products.values():
        prod.members.sort(key=lambda c: (c.base != c.token, c.token))
    return products, dict(extend)


def with_homebrew(text: str, members: list) -> str:
    """The file of a product in TAX with the tokens of `members` added to its identifiers (TK4)."""
    lines = text.splitlines(keepends=True)
    entries = [f"- homebrew: {c.token}\n  source: {c.page}\n" for c in sorted(members, key=lambda c: c.token)]
    top = [i for i, line in enumerate(lines) if re.match(r"[a-z_]+:", line)]
    at = next((i for i in top if lines[i].startswith("identifiers:")), None)
    if at is not None and lines[at].strip() == "identifiers:":
        end = next((i for i in top if i > at), len(lines))
        return "".join(lines[:end] + entries + lines[end:])
    end = next((i for i in top if lines[i].startswith("aliases:")), len(lines))
    if lines and not lines[-1].endswith("\n") and end == len(lines):
        lines[-1] += "\n"
    return "".join(lines[:end] + ["identifiers:\n"] + entries + lines[end:])


def files_of(products: dict, extend: dict, root: Path = ROOT) -> dict[str, str]:
    files = {f"products/{k}.yaml": p.text() for k, p in products.items()}
    for key, members in extend.items():
        rel = f"products/{key}.yaml"
        files[rel] = with_homebrew((root / rel).read_text(encoding="utf-8"), members)
    return files


def guard(products: dict, extend: dict, root: Path = ROOT, data: lint.Dataset | None = None) -> list:
    """The lint on everything the round writes, against TAX. Only an error stops a file: its casks are
    set apart with that finding. Repeated until the lint finds no error."""
    data = data or lint.Dataset(root, detailed=set())
    apart = []
    while True:
        files = files_of(products, extend, root)
        hit: dict[str, lint.Finding] = {}
        for f in data.check(report=set(files), overrides=files):
            if f.level != "signal":
                hit.setdefault(f.file, f)
        if not hit:
            return apart
        for rel, f in sorted(hit.items()):
            apart.append(f)
            key = rel[len("products/"):-len(".yaml")]
            for c in products.pop(key, Product(key, "", "")).members + extend.pop(key, []):
                _set(c, "apart", f"{f.rule}: {f.message}", key)


def report(casks: list[Cask], products: dict, extend: dict, source: str) -> str:
    by = Counter(c.outcome for c in casks)
    reasons = Counter(winget.kind_of(re.sub(r": [a-z0-9-]+/[a-z0-9-]+(, [a-z0-9-]+/[a-z0-9-]+)*$", ": …", c.reason))
                      for c in casks if c.reason)
    total = len(casks)
    lines = [f"## Homebrew casks as a filler ({source})", "",
             f"{total:,} living casks (no font, nothing deprecated or disabled). {len(products):,} new products; "
             f"{len(extend):,} products in TAX get a token. No AI call.", "",
             "| outcome | casks | share |", "| --- | ---: | ---: |"]
    for o in ("taken-in", "in-tax", "apart", "later"):
        lines.append(f"| {o} | {by[o]:,} | {by[o] / total:.1%} |" if total else f"| {o} | 0 | |")
    lines += ["", "| reason | casks |", "| --- | ---: |"]
    lines += [f"| {r} | {n:,} |" for r, n in reasons.most_common()]
    return "\n".join(lines) + "\n"


def run(casks_path: Path, out: Path, root: Path = ROOT, write: bool = False) -> dict:
    casks = read(casks_path)
    products, extend = plan(casks, root)
    guard(products, extend, root)
    files = files_of(products, extend, root)
    out.mkdir(parents=True, exist_ok=True)
    target = root if write else out / "data"
    for rel, text in files.items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_text(text, encoding="utf-8")
    text = report(casks, products, extend, casks_path.name)
    (out / "report.md").write_text(text, encoding="utf-8")
    (out / "outcomes.json").write_text(json.dumps([asdict(c) for c in casks], indent=0, ensure_ascii=False) + "\n",
                                       encoding="utf-8")
    with (out / "apart.csv").open("w", newline="", encoding="utf-8") as f:  # for referee/import/
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["token", "outcome", "reason", "product", "name", "homepage", "page"])
        w.writerows([c.token, c.outcome, c.reason, c.product, c.name, c.homepage, c.page]
                    for c in casks if c.outcome in ("apart", "later"))
    return {"casks": casks, "products": products, "extend": extend, "files": files, "report": text}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--casks", required=True, help="cask.json of Homebrew")
    p.add_argument("--out", required=True)
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--write", action="store_true", help="write into the dataset (else OUT/data)")
    a = p.parse_args(argv)
    got = run(Path(a.casks), Path(a.out), Path(a.root), a.write)
    print(got["report"], end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
