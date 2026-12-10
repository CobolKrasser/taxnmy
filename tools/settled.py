#!/usr/bin/env python3
"""Names of the apart lists that three readers placed alike: they go into TAX by their verdict, in one
round, with no AI call. The verdicts are a file in referee/import/ (--read), one line per name: its
group, its id, the verdict, and the key, publisher key or name that goes with it. A second round over
the same file changes nothing in the dataset.

    B  a Homebrew cask whose homepage lies on a site with many owners (the Homebrew apart list)
         existing-product    the product `key` gets the token as a `homebrew` identifier
         existing-publisher  a product of the publisher `publisher_key`: the one with its name, else new
         new-publisher       a new publisher named `name`, with the homepage as its source, and the
                             product below it
    C  a winget package whose publisher does not follow from the domain (the winget apart list)
         same                the package is of `publisher_key`; with `key` it is that product, which
                             gets the id as a `winget` identifier; without, a new product
         other               the package is of another party than its id names
    D  a name of an advisory too long for a key (the CSAF apart list); the id is "vendor | name"
         existing            the name is the product `key`
         new                 a new product named `name`
         no-product          the name is a list, a series or an explanation, and no one product

What a round does not decide stays apart, with its reason in the outcome:

  - a key, a publisher key or a name that gives no key (TK2), or a key TAX does not have;
  - a new publisher whose party is a publisher in TAX: the GitHub owner of the download or homepage, or
    the vendor of its bundle ids (--casks), as the casks of the products of that publisher, its source, its
    key, name or alias, or the winget ids of its products show it (TP5);
  - a new publisher whose key is close to a key in TAX (one publisher or two is a check by hand), or
    whose homepage is no https address (TE1);
  - a cask or a package that TAX has on another product than the readers named;
  - a name an earlier round placed on another product than the readers named, or placed as a product
    where the readers found none (--earlier: the outcome files of those rounds);
  - a new product of an advisory: the advisory must give its kind (criterion 4), the readers did not;
  - a file the lint refuses.

A key that has become an alias lands on the product it points at (TK3).

Per name one outcome with a reason (TR9): taken-in (a new product or publisher), in-tax (a product in
TAX is the name, or gets its token or id), no-product, or apart. A name that is taken in, in TAX or no
product leaves its apart list (--lists); a name that stays apart stays on it.

    python tools/settled.py --read referee/import/apart-2026-12-08-read.csv \
        --earlier referee/import/apart-2026-11-24.csv --casks cask.json --out OUT [--write]
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import census  # noqa: E402
import homebrew  # noqa: E402
import homebrew_pairs  # noqa: E402
import keyrule  # noqa: E402
import lint  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
# The apart list of each group: the file, the column that holds the id, and the columns that make it.
LISTS = {"B": ("referee/import/homebrew-2026-12-04-apart.csv", ("token",)),
         "C": ("referee/import/winget-9d5033b7e-apart.csv", ("winget_id",)),
         "D": ("referee/import/csaf-2026-11-23-ai-kind-apart.csv", ("vendor", "name"))}
OFF = ("taken-in", "in-tax", "no-product")  # the outcomes that take a name off its apart list
FIELDS = ["group", "id", "verdict", "outcome", "reason", "product"]


@dataclass
class Name:
    group: str
    id: str
    verdict: str
    key: str = ""
    publisher_key: str = ""
    name: str = ""
    outcome: str = ""
    reason: str = ""
    product: str = ""

    def set(self, outcome: str, reason: str, product: str = "") -> None:
        self.outcome, self.reason, self.product = outcome, reason, product


def read(path: Path) -> list[Name]:
    with path.open(encoding="utf-8", newline="") as f:
        return [Name(**{k: (r.get(k) or "").strip() for k in ("group", "id", "verdict", "key", "publisher_key", "name")})
                for r in csv.DictReader(f)]


def list_id(group: str, row: dict) -> str:
    return " | ".join(row[c] for c in LISTS[group][1])


def read_lists(root: Path) -> dict[str, dict[str, list[dict]]]:
    """Per group the rows of its apart list by id (a CSAF name can stand there for more than one advisory)."""
    out: dict[str, dict[str, list[dict]]] = {}
    for group, (rel, _) in LISTS.items():
        rows: dict[str, list[dict]] = defaultdict(list)
        path = root / rel
        if path.exists():
            with path.open(encoding="utf-8", newline="") as f:
                for r in csv.DictReader(f):
                    if r.get("outcome") in ("apart", "later"):
                        rows[list_id(group, r)].append(r)
        out[group] = rows
    return out


def read_earlier(paths: list[Path]) -> dict[str, str]:
    """Per CSAF name ("vendor | name") the product an earlier round placed it on."""
    out: dict[str, str] = {}
    for path in paths:
        with path.open(encoding="utf-8", newline="") as f:
            for r in csv.DictReader(f):
                if r.get("list") == "csaf" and r.get("outcome") in ("taken-in", "in-tax", "moved") and r.get("product"):
                    out.setdefault(f"{r['vendor']} | {r['name']}", r["product"])
    return out


def with_identifier(text: str, kind: str, value: str, source: str) -> str:
    """The file of a product with one identifier more, at the end of its identifiers (TK4)."""
    lines = text.splitlines(keepends=True)
    entry = [f"- {kind}: {value}\n", f"  source: {source}\n"]
    top = [i for i, line in enumerate(lines) if re.match(r"[a-z_]+:", line)]
    at = next((i for i in top if lines[i].startswith("identifiers:")), None)
    if at is not None and lines[at].strip() == "identifiers:":
        end = next((i for i in top if i > at), len(lines))
        return "".join(lines[:end] + entry + lines[end:])
    end = next((i for i in top if lines[i].startswith("aliases:")), len(lines))
    if lines and not lines[-1].endswith("\n") and end == len(lines):
        lines[-1] += "\n"
    return "".join(lines[:end] + ["identifiers:\n"] + entry + lines[end:])


class Round:
    def __init__(self, root: Path, names: list[Name], earlier: dict[str, str], casks: dict | None = None):
        self.root, self.names, self.earlier = root, names, earlier
        self.casks = casks or {}  # cask.json of Homebrew by token: the party behind a cask (homebrew.party_of)
        self.known = homebrew.Known(root)
        self.known.index_parties([homebrew.Cask(token=t, name="", party=homebrew.party_of(c)) for t, c in self.casks.items()])
        self.tax = self.known.tax
        self.lists = read_lists(root)
        self.winget: dict[str, str] = {}  # winget id -> key of its product
        self.publisher_of: dict[str, str] = {}  # key of a product -> its publisher
        for f in sorted((root / "products").glob("*/*.yaml")):
            d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            self.publisher_of[d.get("key", "")] = d.get("publisher") or f.parent.name
            for ident in d.get("identifiers") or []:
                if "winget" in ident:
                    self.winget[str(ident["winget"])] = d.get("key", "")
        drop = {w.lower() for w in homebrew.load_words().get("words") or []}
        self.without_words: dict[str, list] = defaultdict(list)
        for k in self.tax.publishers:
            bare = "-".join(t for t in k.split("-") if t not in drop)
            if bare and bare != k:
                self.without_words[bare].append(k)
        self.products: dict[str, homebrew.Product] = {}  # new products of casks
        self.extend: dict[str, list] = defaultdict(list)  # products in TAX that get a token
        self.publishers: dict[str, dict] = {}  # new publishers
        self.wingets: dict[str, list] = defaultdict(list)  # products in TAX that get a winget id: (id, page)
        self.new_packages: dict[str, dict] = {}  # new products of winget packages
        self.of_cask: dict[str, Name] = {}

    def product(self, key: str) -> str | None:
        return self.known.owner_of.get(key)

    def row(self, n: Name) -> dict | None:
        rows = self.lists[n.group].get(n.id)
        return rows[0] if rows else None

    # ---------------------------------------------------------------- B, Homebrew
    def cask(self, n: Name) -> None:
        have = self.known.homebrew.get(n.id)
        if have:
            want = self.product(n.key) if n.verdict == "existing-product" else None
            if want and want != have:
                n.set("apart", f"TAX has its token on another product than the readers named ({n.key}): a check by hand", have)
            else:
                n.set("in-tax", "a product of TAX has its token", have)
            return
        row = self.row(n)
        if row is None:
            n.set("apart", "it stands on no apart list of Homebrew")
            return
        raw = self.casks.get(n.id) or {"homepage": row["homepage"]}
        c = homebrew.Cask(token=n.id, name=row["name"], homepage=row["homepage"], party=homebrew.party_of(raw))
        self.of_cask[n.id] = n
        if n.verdict == "existing-product":
            key = self.product(n.key)
            if not key:
                n.set("apart", f"the product the readers named is not in TAX: {n.key}")
                return
            self.extend[key].append(c)
            n.set("in-tax", "the product in TAX the readers named: it gets the token", key)
        elif n.verdict == "existing-publisher":
            pub = self.tax.key_of(n.publisher_key)
            if not pub:
                n.set("apart", f"the publisher the readers named is not in TAX: {n.publisher_key}")
                return
            self.place(n, c, pub)
        elif n.verdict == "new-publisher":
            self.new_publisher(n, c)
        else:
            n.set("apart", f"a verdict this round does not know: {n.verdict}")

    def new_publisher(self, n: Name, c: homebrew.Cask) -> None:
        name = keyrule.without_legal_form(n.name) or n.name
        try:
            pub = keyrule.publisher_part(name)
        except keyrule.KeyRuleError:
            n.set("apart", "the name of its publisher gives no key (TK2)")
            return
        have = self.tax.key_of(pub)
        if have:  # a publisher TAX has, by key or alias
            self.place(n, c, have)
            return
        if pub not in self.publishers:
            party = self.known.same_party(c.party)
            if party:  # the party behind it is a publisher in TAX: no second key for it (TP5)
                n.set("apart", "the party behind it (its GitHub owner or bundle id) is a publisher in TAX, so a new "
                               "publisher is a check by hand: " + ", ".join(sorted(party)[:3]))
                return
            same = self.without_words.get(pub, [])
            near = [k for k in self.tax.publishers if pub.startswith(k + "-") or k.startswith(pub + "-")]
            if same or near:
                n.set("apart", "the key of its new publisher is close to a key in TAX, so one publisher or two "
                               f"is a check by hand: {pub}, {', '.join(sorted(same or near)[:3])}")
                return
            if not c.homepage.startswith("https://"):
                n.set("apart", "its homepage is no https address, so it is no source of a new publisher (TE1)")
                return
            self.publishers[pub] = {"name": name, "page": c.homepage}
        self.place(n, c, pub)

    def place(self, n: Name, c: homebrew.Cask, pub: str) -> None:
        """The cask at publisher `pub`: the one product of it with its name, else a new product."""
        other = self.known.other_party(c.party, pub)
        if other:
            n.set("apart", homebrew.OTHER_PARTY + ", ".join(sorted(other)[:3]))
            return
        name = homebrew.base_name(c.name)
        found = self.known.products(pub, [name, c.name])
        if len(found) == 1:
            key = next(iter(found))
            self.extend[key].append(c)
            n.set("in-tax", "the one product of its publisher with its name: it gets the token", key)
            return
        if found:
            n.set("apart", f"{len(found)} products of its publisher have its name: " + ", ".join(sorted(found)))
            return
        try:
            key = f"{pub}/{keyrule.product_part(name, pub)}"
        except keyrule.KeyRuleError:
            n.set("apart", "its name gives no key (TK2)")
            return
        long = keyrule.long_form(key, name)
        if key not in self.known.owner_of and long in self.known.owner_of:
            key = long
        if key in self.known.owner_of:
            self.extend[self.known.owner_of[key]].append(c)
            n.set("in-tax", "its key is a key or alias in TAX (TK3): the product gets the token", self.known.owner_of[key])
            return
        prod = self.products.setdefault(key, homebrew.Product(key=key, publisher=pub, name=name))
        prod.members.append(c)
        n.set("taken-in", "a new product" + (" of a new publisher" if pub in self.publishers else ""), key)

    # ---------------------------------------------------------------- C, winget
    def package(self, n: Name) -> None:
        have = self.winget.get(n.id)
        if n.verdict == "other":
            prefix = n.id.split(".", 1)[0]
            named = self.tax.publisher([prefix])
            if have and self.publisher_of.get(have) != named:
                n.set("in-tax", "TAX has it at another publisher than its id names", have)
            elif have:
                n.set("apart", "the readers found another party than its id names, and TAX has it at that "
                               "publisher: a check by hand", have)
            else:
                n.set("apart", "the readers found another party than its id names, which TAX does not have: "
                               "a check by hand")
            return
        if n.verdict != "same":
            n.set("apart", f"a verdict this round does not know: {n.verdict}")
            return
        pub = self.tax.key_of(n.publisher_key)
        if not pub:
            n.set("apart", f"the publisher the readers named is not in TAX: {n.publisher_key}")
            return
        if n.key:
            key = self.product(n.key)
            if not key:
                n.set("apart", f"the product the readers named is not in TAX: {n.key}")
            elif have and have != key:
                n.set("apart", f"TAX has its id on another product than the readers named ({n.key}): a check by hand", have)
            elif have:
                n.set("in-tax", "the product in TAX the readers named has its id", key)
            else:
                row = self.row(n)
                if row is None:
                    n.set("apart", "it stands on no apart list of winget")
                    return
                self.wingets[key].append((n.id, row["page"]))
                n.set("in-tax", "the product in TAX the readers named: it gets the id", key)
            return
        if have:
            n.set("in-tax", "a product of TAX has its id", have)
            return
        row = self.row(n)
        if row is None:
            n.set("apart", "it stands on no apart list of winget")
            return
        name = homebrew.base_name(row["name"])
        try:
            key = f"{pub}/{keyrule.product_part(name, pub)}"
        except keyrule.KeyRuleError:
            n.set("apart", "a name outside the Latin script, so no key (TK2)")
            return
        if key in self.known.owner_of or key in self.new_packages:
            n.set("apart", f"its key is a key in TAX, but that product does not have its id: a check by hand", key)
            return
        self.new_packages[key] = {"key": key, "publisher": pub, "name": keyrule.name_without_brand(key, name, pub), "kind": "software",
                                  "source": row["page"], "versions": {"source": row["page"]},
                                  "identifiers": [{"winget": n.id, "source": row["page"]}],
                                  "aliases": [a for a in [keyrule.long_form(key, name)] if a]}
        n.set("taken-in", "a new product of the publisher the readers named", key)

    # ---------------------------------------------------------------- D, CSAF
    def advisory_name(self, n: Name) -> None:
        before = self.earlier.get(n.id)
        before = self.product(before) or before if before else None
        if n.verdict == "no-product":
            if before:
                n.set("apart", f"an earlier round placed it on a product; the readers found no product: a check by hand", before)
            else:
                n.set("no-product", "a list, a series or an explanation, and no one product")
            return
        if n.verdict == "existing":
            key = self.product(n.key)
            if not key:
                n.set("apart", f"the product the readers named is not in TAX: {n.key}")
            elif before and before != key:
                n.set("apart", f"an earlier round placed it on another product than the readers named ({key}): "
                               "a check by hand", before)
            else:
                n.set("in-tax", "the product in TAX the readers named", key)
            return
        if n.verdict != "new":
            n.set("apart", f"a verdict this round does not know: {n.verdict}")
            return
        if before:
            n.set("in-tax", "an earlier round placed it on a product of TAX", before)
            return
        vendor = n.id.split(" | ", 1)[0]
        pub = self.tax.publisher([vendor])
        if not pub:
            n.set("apart", "TAX has no publisher by the name of its vendor")
            return
        try:
            key = f"{pub}/{keyrule.product_part(n.name, pub)}"
        except keyrule.KeyRuleError:
            key = ""
        have = (self.product(key) or self.product(keyrule.long_form(key, n.name) or "")) if key else None
        if have:
            n.set("in-tax", "its key is a key or alias in TAX (TK3)", have)
        else:
            n.set("apart", "a new product of an advisory needs the kind the advisory gives (criterion 4); "
                           "the readers gave a name, not a kind")

    def run(self) -> None:
        for n in self.names:
            {"B": self.cask, "C": self.package, "D": self.advisory_name}.get(
                n.group, lambda n: n.set("apart", f"a group this round does not know: {n.group}"))(n)
        for c in homebrew.withdraw_parties(self.known, self.publishers, self.products, self.extend):
            n = self.of_cask[c.token]
            n.set(c.outcome, c.reason)
        for c in homebrew.withdraw_pairs(self.known, self.products, self.extend):
            self.of_cask[c.token].set(c.outcome, c.reason)
        used = {p.publisher for p in self.products.values()}
        self.publishers = {k: v for k, v in self.publishers.items() if k in used}
        self.guard()

    # ---------------------------------------------------------------- files
    def files(self) -> dict[str, str]:
        files = homebrew.files_of(self.products, dict(self.extend), self.root, self.publishers)
        for key, ids in self.wingets.items():
            rel = f"products/{key}.yaml"
            text = files.get(rel) or (self.root / rel).read_text(encoding="utf-8")
            for ident, page in sorted(ids):
                text = with_identifier(text, "winget", ident, page)
            files[rel] = text
        for key, data in self.new_packages.items():
            files[f"products/{key}.yaml"] = yaml.safe_dump(data, sort_keys=False, allow_unicode=True, width=200)
        return files

    def guard(self) -> None:
        """The lint on every file the round writes, against TAX. A file with an error is not written: its
        names stay apart with that finding, and so does every product of a publisher whose file has one."""
        data = lint.Dataset(self.root, detailed=set())
        while True:
            files = self.files()
            hit: dict[str, lint.Finding] = {}
            for f in data.check(report=set(files), overrides=files):
                if f.level != "signal":
                    hit.setdefault(f.file, f)
            if not hit:
                return
            for rel, f in sorted(hit.items()):
                why = f"{f.rule}: {f.message}"
                if rel.startswith("publishers/"):
                    pub = rel[len("publishers/"):-len(".yaml")]
                    self.publishers.pop(pub, None)
                    for key in [k for k, p in self.products.items() if p.publisher == pub]:
                        for c in self.products.pop(key).members:
                            self.of_cask[c.token].set("apart", f"its publisher: {why}", key)
                    continue
                key = rel[len("products/"):-len(".yaml")]
                for c in self.products.pop(key, homebrew.Product(key, "", "")).members + self.extend.pop(key, []):
                    self.of_cask[c.token].set("apart", why, key)
                new = self.new_packages.pop(key, None)
                gone = [i for i, _ in self.wingets.pop(key, [])] + ([new["identifiers"][0]["winget"]] if new else [])
                for ident in gone:
                    for n in self.names:
                        if n.group == "C" and n.id == ident:
                            n.set("apart", why, key)


def off_lists(root: Path, names: list[Name]) -> dict[str, str]:
    """The apart lists without the names that left them; every other line stays as it was, to the byte."""
    gone = {(n.group, n.id) for n in names if n.outcome in OFF}
    out = {}
    for group, (rel, _) in LISTS.items():
        path = root / rel
        if not path.exists():
            continue
        with path.open(encoding="utf-8", newline="") as f:
            lines = f.read().splitlines(keepends=True)
        if not lines:
            continue
        fields = next(csv.reader([lines[0]]))
        kept = [lines[0]] + [line for line in lines[1:]
                             if (group, list_id(group, dict(zip(fields, next(csv.reader([line])))))) not in gone]
        if len(kept) < len(lines):
            out[rel] = "".join(kept)
    return out


def report(names: list[Name], r: Round) -> str:
    by = Counter((n.group, n.verdict, n.outcome) for n in names)
    lines = ["## Names of the apart lists that readers placed alike", "",
             f"{len(names):,} names. {len(r.products):,} new products, {len(r.publishers):,} new publishers; "
             f"{len(r.new_packages):,} of them of a winget package; {len(r.extend):,} products in TAX get a Homebrew token, {len(r.wingets):,} a winget id. No AI call.", "",
             "| group | verdict | outcome | names |", "| --- | --- | --- | ---: |"]
    lines += [f"| {g} | {v} | {o} | {k:,} |" for (g, v, o), k in sorted(by.items())]
    reasons = Counter((n.group, re.sub(r": [^:]*$", ": …", n.reason)) for n in names if n.outcome == "apart")
    if reasons:
        lines += ["", "| group | why apart | names |", "| --- | --- | ---: |"]
        lines += [f"| {g} | {w} | {k:,} |" for (g, w), k in sorted(reasons.items())]
    pairs = homebrew.new_pairs(n.reason for n in names)
    lines += ["", f"Pairs of publishers that would share a party form after this round and did not before: {len(pairs)}."]
    lines += [f"- {p}" for p in pairs]
    return "\n".join(lines) + "\n"


def run(read_path: Path, out: Path, root: Path = ROOT, write: bool = False, earlier: list[Path] = (),
        casks: Path | None = None) -> dict:
    names = read(read_path)
    r = Round(root, names, read_earlier(list(earlier)), homebrew_pairs.load_casks(casks) if casks else None)
    r.run()
    files = r.files()
    files.update(off_lists(root, names))
    out.mkdir(parents=True, exist_ok=True)
    target = root if write else out / "data"
    for rel, text in files.items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        with (target / rel).open("w", encoding="utf-8", newline="") as f:
            f.write(text)
    text = report(names, r)
    (out / "report.md").write_text(text, encoding="utf-8")
    with (out / "outcome.csv").open("w", newline="", encoding="utf-8") as f:  # for referee/import/
        w = csv.writer(f, lineterminator="\n")
        w.writerow(FIELDS)
        w.writerows([n.group, n.id, n.verdict, n.outcome, n.reason, n.product] for n in names)
    return {"names": names, "round": r, "files": files, "report": text}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--read", required=True, help="the verdicts of the readers, one line per name (CSV)")
    p.add_argument("--earlier", nargs="*", default=[], help="outcome files of earlier rounds over the CSAF names")
    p.add_argument("--casks", help="cask.json of Homebrew: a new publisher is first sought by the party behind a cask")
    p.add_argument("--out", required=True)
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--write", action="store_true", help="write into the dataset (else OUT/data)")
    a = p.parse_args(argv)
    got = run(Path(a.read), Path(a.out), Path(a.root), a.write, [Path(e) for e in a.earlier],
              Path(a.casks) if a.casks else None)
    print(got["report"], end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
