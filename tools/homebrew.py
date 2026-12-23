#!/usr/bin/env python3
"""Homebrew casks as a filler: the casks of `cask.json` become products in TAX, or a reference on a
product TAX has, in one round, with no AI call. A cask names no publisher. A cask whose homepage lies
on the domain of a publisher TAX knows goes to that publisher. For any other cask the publisher comes
from the found file (--found): per homepage the name a reader took from the page, with a quote of
the page that shows it (tools/prompts/homebrew-publisher.md). `check` keeps a name only when its quote
stands on the page and the name stands in the quote; the file keeps what was found, so that a second
round reads no page and asks no one. That name is first looked up in TAX on key and alias, without the
words of tools/prompts/homebrew-publisher.yaml ("The Rocket Developers" is Rocket); a name TAX does not
know becomes a new publisher with the homepage as its source, unless the party behind the cask is a
publisher in TAX: the GitHub owner of its download or homepage, or the vendor part of its bundle ids,
that the casks of the products of one publisher show, or that is its key, name, alias, the owner of its
source or the publisher part of a winget id of its products (TP5: one publisher per party). Then the cask
stays apart: which publisher it is, or whether it is another party after all (a fork that keeps the
bundle id of its origin), is a check by hand.

A cask that would stay apart for a check by hand (its name stands on a product of another publisher,
the key of its publisher is close to a key in TAX, or that name may hold two parties) follows the
decided file (--decided) when it has a line for it (tools/prompts/homebrew-same.md): the product in
TAX it is gets its token; another way of writing a publisher in TAX becomes an alias of it; of two
parties the one the quote shows is the publisher. A cask the reader could not decide stays apart.
Three kinds of line come from a check of the outcome, not from the question: `own-product` (the
cask is a product its publisher in TAX has under another name: that product gets its token),
`publisher` with `other` (the publisher in TAX with that key is another party than the homepage
names: the cask stays apart), and `close-key` with `same-without-alias` (the same publisher, but
its key on the homepage is too common to become an alias, as a first name). A reading of the outcome
(tools/prompts/homebrew-check.md: every Homebrew product next to the candidates tools/homebrew_pairs.py
chooses: all products of its publisher, products of any publisher whose name overlaps or whose name
or winget id is what its casks install, and products of a publisher that is the same party by name,
domain, the vendor part of a bundle id or the publisher part of a winget id) adds `check` lines: with `same` the product in TAX
it is gets the token, at any publisher; `other` and `unsure` change nothing. `check-publisher` lines
hold what that reading found of two publishers with nearly the same name, for a check by hand.

Two casks that install one app (the `app` of cask.json) are one product: a cask whose app the cask of
one product of its publisher installs is that product, under any name.

Which casks the round reads: the living ones. A font (`font-…`) is no software, and a cask that is
deprecated or disabled gets no updates; they are left out and not counted.

Per cask one outcome with a reason (TR9):

    in-tax     a product of TAX has its token, or the one product of its publisher with its name:
               that product gets the token as a `homebrew` identifier and changes no further
    taken-in   it becomes a product of the publisher of its domain, or part of one: a variant of a
               cask (`@beta`, `@nightly`, a language) is the product of the cask it is a variant of
    apart      its homepage lies on a site with many owners, so the domain names no publisher; the
               found file names no publisher for its homepage (not found, unreadable, forbidden by
               robots.txt, refused); more than one product of the publisher fits its name; no key
               can be made from it (TK2); or the lint finds an error in its file
    later      the domain of its homepage is the domain of no publisher in TAX, and the found file
               has no row for its homepage

The page of the cask (`fillers.homebrew` in referee/sites.yaml) is the source of a new product and
of its versions. The rules name no brand and no product (TG4).

    python tools/homebrew.py --casks cask.json --out OUT
    python tools/homebrew.py --casks cask.json --found FOUND.csv --decided DECIDED.csv --out OUT --write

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
import homebrew_pairs  # noqa: E402
import keyrule  # noqa: E402
import lint  # noqa: E402
import models  # noqa: E402
import sites  # noqa: E402
import winget  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PAGE = sites.value("fillers")["homebrew"]  # where Homebrew describes a cask (referee/sites.yaml, TG4)
FONT = "font-"
WORDS = Path(__file__).resolve().parent / "prompts/homebrew-publisher.yaml"  # what a publisher's name sheds
TWO = re.compile(r"\s(and|&)\s", re.I)  # "Ann and Bob": two parties, or one name with "and" in it
QUOTE_MISSING, NAME_MISSING = "the quote does not stand on the page", "the name does not stand in the quote"
CHECKS = (QUOTE_MISSING, NAME_MISSING)  # the reasons of `check`, as against what a reader wrote
FIELDS = ["homepage", "status", "publisher", "quote", "reason"]  # the file of what was found per homepage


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
    apps: tuple = ()  # the apps it installs, by file name in lower case ("charles.app")
    party: tuple = ()  # the forms of the party behind it: the GitHub owner of its download or homepage, the vendor of its ids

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
        data = {"key": self.key, "publisher": self.publisher, "name": keyrule.name_without_brand(self.key, self.name, self.publisher), "kind": "software",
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
                        homepage=(c.get("homepage") or "").strip(), desc=(c.get("desc") or "").strip(),
                        apps=apps_of(c), party=party_of(c)))
    return sorted(out, key=lambda c: c.token)


def apps_of(cask: dict) -> tuple:
    """The apps a cask installs, by file name in lower case: two casks that install one app are one product."""
    out = set()
    for a in cask.get("artifacts") or []:
        if isinstance(a, dict):
            for x in a.get("app") or []:
                if isinstance(x, str) and x.strip():
                    out.add(x.strip().rsplit("/", 1)[-1].lower())
    return tuple(sorted(out))


# words a template leaves in a bundle id, or that only say where something runs: no party
FILLERS = {"yourcompany", "mycompany", "example", "local", "localhost"}
# vendors in a bundle id of a part an app is built from or ships with: a library, a crash reporter, a runtime,
# a file system layer
BLOCKS = {"juce", "bugsnag", "pythonmac", "googlecode", "chromium", "macfuse", "osxfuse"}


def not_a_party() -> set[str]:
    """The forms that name no party: a framework an app was built with (homebrew_pairs.BUILDERS), a part it is
    built from or ships with (BLOCKS), a word a template leaves (FILLERS), and a host of the sites with many owners or an owner per path or host
    (referee/sites.yaml): "sourceforge" of net.sourceforge.aquaskk."""
    hosts = [*sites.value("owner_in_path"), *sites.value("owner_in_host"), *sites.value("many_owners")]
    return {census.fold(h.split(".")[0]) for h in hosts} | homebrew_pairs.BUILDERS | BLOCKS | FILLERS


def github_owner(url: str) -> str:
    """The owner of an address on a site with an owner per path or per host (referee/sites.yaml), folded:
    "aonez" of the releases of aonez/Keka, "foo" of foo.<pages host>. Empty for any other address."""
    owner = census.owner(url or "") if url else None
    if not owner:
        return ""
    if "/" in owner:
        return census.fold(owner.split("/", 1)[1])
    host = owner.split(".", 1)
    if len(host) == 2 and host[1] in sites.value("owner_in_host"):
        return census.fold(host[0])
    return ""


def own_vendors(cask: dict) -> set[str]:
    """The vendor part of the app's own bundle id in the files a cask removes (`zap`): "rambo" of
    ~/Library/Preferences/codes.rambo.VirtualBuddy.plist. An id counts only when it names the cask itself,
    so that a shared file of another vendor (com.apple.…) does not."""
    own = {census.fold(cask.get("token", "").split("@")[0])} | {census.fold(n) for n in cask.get("name") or [] if isinstance(n, str)}
    own = {o for o in own if len(o) >= 4}
    out = set()
    for a in cask.get("artifacts") or []:
        for z in (a.get("zap") or []) if isinstance(a, dict) else []:
            for paths in (z.values() if isinstance(z, dict) else []):
                for path in [paths] if isinstance(paths, str) else paths or []:
                    parts = str(path).rstrip("/").rsplit("/", 1)[-1].split(".")
                    if len(parts) >= 3 and re.fullmatch(r"[a-z]{2,6}", parts[0]) and \
                            any(o in census.fold("".join(parts[2:])) for o in own):
                        out.add(homebrew_pairs.fold(re.sub(r"\d+$", "", parts[1])))
    return {f for f in out if len(f) >= 4 and f not in homebrew_pairs.COMMON and f not in homebrew_pairs.BUILDERS}


def party_of(cask: dict) -> tuple:
    """The forms of the party behind a cask: the owner of its download and of its homepage on a code host, and the
    vendor part of the bundle and package ids it installs or removes ("rambo" of codes.rambo.VirtualBuddy)."""
    owners = {github_owner(cask.get("url") or ""), github_owner(cask.get("homepage") or "")}
    return tuple(sorted({f for f in owners if f} | homebrew_pairs.vendor_forms(cask) | own_vendors(cask)))


def base_name(name: str) -> str:
    """The name without a part that is a version (TP3) or a channel in brackets: "App (Beta)" is "App"."""
    out = re.sub(r"\s*[(\[][^)\]]*[)\]]\s*$", "", name).strip()
    out = winget.base_name(out or name, "")
    return out or name


def load_words(path: Path = WORDS) -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8")) or {}


def publisher_name(name: str, words: dict | None = None) -> str:
    """The name a page gives, without the words that only say it is a group of people or a site
    (`words` in tools/prompts/homebrew-publisher.yaml): "The Rocket Developers" is "Rocket"."""
    words = load_words() if words is None else words
    out = keyrule.without_trademark(winget.without_email(name or "")).strip()
    for end in words.get("endings") or []:
        if out.lower().endswith(end.lower()) and len(out) > len(end):
            out = out[: -len(end)].strip()
    drop = {w.lower() for w in words.get("words") or []}
    kept = [w for w in out.split() if w.lower() not in drop]
    lead = {w.lower() for w in words.get("leading") or []}
    if len(kept) > 1 and kept[0].lower() in lead:
        kept = kept[1:]
    return " ".join(kept).strip(" ,;:-") or out


def _plain(text: str) -> str:
    return re.sub(r"\s+", " ", text or "").strip()


def check(answer: dict, text: str) -> dict:
    """A row of the found file for one homepage from a reader's answer and the text of the page. The
    quote must stand in the text, and the name in the quote; else the publisher counts as not found."""
    row = {"homepage": answer.get("homepage", ""), "status": "not found", "publisher": "", "quote": "",
           "reason": answer.get("reason") or ""}
    name, quote = (answer.get("publisher") or "").strip(), (answer.get("quote") or "").strip()
    if not name:
        return row
    row.update(publisher=name, quote=quote)
    if not quote or _plain(quote) not in _plain(text):
        row.update(status="not found", reason=QUOTE_MISSING)
    elif census.fold(name) not in census.fold(quote):
        row.update(status="not found", reason=NAME_MISSING)
    else:
        row.update(status="found", reason="")
    return row


def read_found(path: Path) -> dict[str, dict]:
    with path.open(encoding="utf-8", newline="") as f:
        return {r["homepage"]: r for r in csv.DictReader(f)}


def write_found(path: Path, rows: list[dict]) -> None:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, FIELDS, lineterminator="\n")
        w.writeheader()
        w.writerows(sorted(({k: r.get(k, "") for k in FIELDS} for r in rows), key=lambda r: r["homepage"]))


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
        self.named: dict[str, set] = defaultdict(set)  # a folded name of any product -> its keys
        self.owner_pub: dict[str, str] = {}  # the key of a product -> its publisher
        self.winget_party: set = set()  # (the publisher part of a winget id, the publisher of its product)
        for key, p in self.tax.publishers.items():
            for n in [key, p.get("name", ""), *(p.get("aliases") or [])]:
                for folded in (census.fold(n), census.fold_company(n)):
                    if folded:
                        self.labels[folded].add(key)
        for f in sorted((root / "products").glob("*/*.yaml")):
            d = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
            key = d.get("key", "")
            for k in [key, *models.other_keys(d)]:
                self.owner_of.setdefault(k, key)
            self.owner_pub[key] = d.get("publisher") or f.parent.name
            for ident in d.get("identifiers") or []:
                if "homebrew" in ident:
                    self.homebrew[str(ident["homebrew"])] = key
                if "winget" in ident and homebrew_pairs.winget_party(str(ident["winget"])):
                    self.winget_party.add((homebrew_pairs.winget_party(str(ident["winget"])), self.owner_pub[key]))
            for n in [d.get("name", ""), key.split("/")[-1], *[a.split("/")[-1] for a in models.other_keys(d)]]:
                if census.fold(n):
                    self.named[census.fold(n)].add(key)
            if d.get("kind") != "software":
                continue
            pub = d.get("publisher") or f.parent.name
            pubname = (self.tax.publishers.get(pub) or {}).get("name", pub)
            for n in [d.get("name", ""), key.split("/")[-1], *[a.split("/")[-1] for a in models.other_keys(d)]]:
                for folded in (census.fold(n), census.fold(f"{pubname} {n}")):
                    if folded:
                        self.names[pub][folded].add(key)

    def index_parties(self, casks: list) -> None:
        """Per form of a party the publishers in TAX it points at: the key, name and aliases of a publisher,
        the GitHub owner of its source, the publisher part of the winget ids of its products, and the party
        of the casks whose token is on its products (`party_of`)."""
        self.parties: dict[str, set] = defaultdict(set)
        self.not_a_party = not_a_party()
        for key, p in self.tax.publishers.items():
            for f in homebrew_pairs.party_forms(key, p.get("name", ""), p.get("aliases") or []):
                self.parties[f].add(key)
            if github_owner(p.get("source") or ""):
                self.parties[github_owner(p["source"])].add(key)
        self.forms: dict[str, set] = defaultdict(set)  # a publisher in TAX -> the party forms of the casks on its products
        for c in casks:
            key = self.homebrew.get(c.token)
            if key:
                for f in c.party:
                    self.parties[f].add(self.owner_pub[key])
                    if f not in self.not_a_party:
                        self.forms[self.owner_pub[key]].add(f)
        self.shown = {f: set(pubs) for f, pubs in self.parties.items()}  # without the winget ids
        for key, pub in self.winget_party:
            self.parties[key].add(pub)

    def same_party(self, forms) -> set[str]:
        """The publishers in TAX that are the party these forms show (`party_of`)."""
        skip = getattr(self, "not_a_party", set())
        return {pub for f in forms if f not in skip for pub in getattr(self, "parties", {}).get(f, ())}

    def other_party(self, forms, pub: str) -> set[str]:
        """The publishers in TAX other than `pub` that the party of a cask points at by a GitHub owner or a bundle
        id: a product of it at `pub` would make two publishers in TAX one party (TP5). The publisher part of a
        winget id does not count here, as it often names the brand of one product only."""
        if pub not in self.tax.publishers:
            return set()
        skip = getattr(self, "not_a_party", set())
        return {p for f in forms if f not in skip for p in getattr(self, "shown", {}).get(f, ())} - {pub}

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

    def other_cask(self, key: str, base: str) -> bool:
        """The product carries the token of another cask than `base` and its variants: it is that cask's."""
        return any(t.split("@")[0] != base for t, k in self.homebrew.items() if k == key)

    def products(self, pub: str, names: list[str]) -> set[str]:
        pubname = (self.tax.publishers.get(pub) or {}).get("name", pub)
        found = set()
        for n in names:
            for folded in (census.fold(n), census.fold(f"{pubname} {n}")):
                found |= self.names[pub].get(folded, set())
        return found


def plan(casks: list[Cask], root: Path = ROOT, found_on: dict | None = None,
         words: dict | None = None, decided: dict | None = None) -> tuple[dict, dict, dict, dict]:
    """(products by key, products in TAX by key: the casks whose token they get, new publishers by key:
    {name, page}, publishers in TAX by key: the keys they get as alias). `decided` holds per token what a
    reader decided for a cask the round would set apart for a check by hand (`read_decided`). Every cask gets its outcome here or in `guard` (the lint). `found_on` holds per
    homepage what a reader found on it (`read_found`); without it a cask whose domain no publisher has
    waits."""
    known = Known(root)
    known.index_parties(casks)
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
    app_on: dict[str, set] = defaultdict(set)  # an app -> the products in TAX whose casks install it
    for c in casks:
        if c.token in on:
            for a in c.apps:
                app_on[a].add(on[c.token])
    publishers: dict[str, dict] = {}  # new publishers: key -> {name, page}
    aliases: dict[str, set] = defaultdict(set)  # publishers in TAX: key -> keys of another way of writing it
    decided = decided or {}
    words = load_words() if words is None else words
    drop = {w.lower() for w in words.get("words") or []}
    without_words: dict[str, list] = defaultdict(list)  # a key in TAX without the words of the file: "rocket-team" is "rocket"
    for k in known.tax.publishers:
        bare = "-".join(t for t in k.split("-") if t not in drop)
        if bare and bare != k:
            without_words[bare].append(k)

    def place(c: Cask, pub: str, whose: str) -> None:
        """The cask at publisher `pub`: the one product of it with its name, else a new product."""
        checked = decided.get(c.token) or {}
        if checked.get("publisher", {}).get("verdict") == "other" and checked["publisher"].get("key") == pub:
            _set(c, "apart", "the publisher in TAX with this key is another party than its homepage names")
            return
        other = known.other_party(c.party, pub)
        if other:
            _set(c, "apart", OTHER_PARTY + ", ".join(sorted(other)[:3]))
            return
        own = checked.get("own-product", {})
        if own.get("verdict") == "same" and known.owner_of.get(own.get("key")) == own.get("key") \
                and own["key"].startswith(pub + "/"):
            in_tax(c, "the product of its publisher in TAX that it is under another name: it gets the token", own["key"])
            return
        name = base_name(c.name)
        found = known.products(pub, [name, c.name, c.base])
        if len(found) == 1:
            in_tax(c, f"the one product of {whose} with its name: it gets the token", next(iter(found)))
            return
        if found:
            _set(c, "apart", f"{len(found)} products of {whose} have its name: " + ", ".join(sorted(found)))
            return
        same_app = {k for a in c.apps for k in app_on.get(a, ()) if k.startswith(pub + "/")} | \
                   {k for k, p in products.items() if p.publisher == pub and any(set(m.apps) & set(c.apps) for m in p.members)}
        if len(same_app) == 1:  # two casks that install one app are one product
            key = next(iter(same_app))
            if key in products:
                products[key].members.append(c)
                _set(c, "taken-in", f"it installs the app of a product of {whose}: part of it", key)
            else:
                in_tax(c, f"it installs the app of a product of {whose}: it gets the token", key)
            return
        if same_app:
            _set(c, "apart", f"{len(same_app)} products of {whose} install its app: " + ", ".join(sorted(same_app)))
            return
        try:
            part = keyrule.product_part(name, pub)
        except keyrule.KeyRuleError:
            _set(c, "apart", "a name outside the Latin script, so no key (TK2)")
            return
        key = f"{pub}/{part}"
        long = keyrule.long_form(key, name)
        if key not in known.owner_of and long in known.owner_of:
            key = long
        if key in known.owner_of:
            in_tax(c, "its key is a key or alias in TAX (TK3): the product gets the token", known.owner_of[key])
            return
        folded = {census.fold(n) for n in (name, c.name, part)} - {""}
        elsewhere = sorted({k for n in folded for k in known.named.get(n, ())} |
                           {k for k, p in products.items() if folded & {census.fold(p.name), census.fold(k.split("/")[-1])}})
        elsewhere = [k for k in elsewhere if not k.startswith(pub + "/")]
        if elsewhere:  # one key per product: which of them it is, is a check by hand
            d = (decided.get(c.token) or {}).get("same-name", {})
            if d.get("group") == "same-name" and d.get("verdict") == "same" and d.get("key") in elsewhere \
                    and d["key"] in known.owner_of:
                in_tax(c, "the product in TAX that a reader found it is: it gets the token", known.owner_of[d["key"]])
                return
            if not (d.get("group") == "same-name" and d.get("verdict") == "other"):
                why = " (a reader could not tell)" if d.get("group") == "same-name" else ""
                _set(c, "apart", f"its name stands on a product in TAX already{why}: " + ", ".join(elsewhere[:3]))
                return
        prod = products.setdefault(key, Product(key=key, publisher=pub, name=name))
        prod.members.append(c)
        _set(c, "taken-in", "", key)

    def from_found(c: Cask, owner: str) -> None:
        """The cask whose domain no publisher in TAX has: the publisher its homepage names, or one this
        round makes on the same domain."""
        row = (found_on or {}).get(c.homepage)
        if (row is None or row["status"] != "found") and new_on.get(owner):
            place(c, min(new_on[owner]), "the publisher of its domain")  # the first key, as census.Tax takes it
            return
        if row is None:
            _set(c, "later", "the domain of its homepage is the domain of no publisher in TAX")
            return
        if row["status"] == "not found":
            own = row.get("reason") if row.get("reason") in CHECKS else ""
            _set(c, "apart", "its homepage names no publisher" + (f": {own}" if own else ""))
            return
        if row["status"] != "found":
            _set(c, "apart", f"its homepage: {row['status']}" + (f" ({row['reason']})" if row.get("reason") else ""))
            return
        d = (decided.get(c.token) or {}).get("two-parties", {})
        close = (decided.get(c.token) or {}).get("close-key", {})
        raw = row["publisher"]
        if d.get("group") == "two-parties" and d.get("verdict") == "party":
            if census.fold(d.get("publisher", "")) not in census.fold(row.get("quote", "")) or not d.get("publisher"):
                _set(c, "apart", "the party a reader named does not stand in the quote")
                return
            raw = d["publisher"]
        name = publisher_name(raw, words)
        pub = known.tax.publisher([name, raw])
        if pub is None:
            try:
                pub = keyrule.publisher_part(name)
            except keyrule.KeyRuleError:
                _set(c, "apart", "the publisher its homepage names is outside the Latin script, so no key (TK2)")
                return
            if pub not in known.tax.publishers and pub not in publishers:
                same = without_words.get(pub, [])
                near = [k for k in known.tax.publishers if pub.startswith(k + "-") or k.startswith(pub + "-")]
                if len(same) == 1:
                    pub = same[0]
                elif close.get("verdict") in ("same", "same-without-alias") and close.get("key") in same + near:
                    if close["verdict"] == "same":  # not a key too common to point at one party, as a first name
                        aliases[close["key"]].add(pub)  # another way of writing a publisher in TAX: its alias
                    pub = close["key"]
                elif (same or near) and close.get("verdict") != "other":
                    _set(c, "apart", "the key of the publisher its homepage names is close to a key in TAX, so one "
                                     f"publisher or two is a check by hand: {pub}, {', '.join(sorted(same or near)[:3])}")
                    return
            if pub not in known.tax.publishers and pub not in publishers:
                same = known.same_party(c.party)
                if same:  # the party behind it is a publisher in TAX: no second key for it (TP5)
                    _set(c, "apart", "the party behind it (its GitHub owner or bundle id) is a publisher in TAX, so "
                                     "a new publisher is a check by hand: " + ", ".join(sorted(same)[:3]))
                    return
            if pub not in known.tax.publishers and pub not in publishers:
                if TWO.search(name) and not (d.get("group") == "two-parties" and d.get("verdict") in ("one", "party")):
                    _set(c, "apart", "the name its homepage names may be two parties in one: a check by hand")
                    return
                if not c.homepage.startswith("https://"):
                    _set(c, "apart", "its homepage is no https address, so it is no source of a new publisher (TE1)")
                    return
                publishers[pub] = {"name": keyrule.without_legal_form(name) or name, "page": c.homepage}
                new_on[owner].add(pub)
        c.publisher = pub
        place(c, pub, "the publisher its homepage names")

    waiting: list = []  # casks whose domain no publisher in TAX has, with the owner of that domain
    new_on: dict[str, set] = defaultdict(set)  # the owner of a domain -> new publishers with their page on it

    for c in casks:
        if c.token in on:
            _set(c, "in-tax", "its token is on a product in TAX", on[c.token])
            continue
        seen = (decided.get(c.token) or {}).get("check", {})
        if seen.get("verdict") == "same" and known.owner_of.get(seen.get("key")):
            in_tax(c, "the product in TAX that a reader of the outcome found it is: it gets the token",
                   known.owner_of[seen["key"]])
            continue
        if c.base != c.token and c.base in tokens:
            variants.append(c)  # after the casks they are a variant of
            continue
        pub, owner = known.publisher(c.homepage)
        c.publisher = pub or ""
        if pub is None and owner and "/" not in owner:
            found = {k for k in known.by_label(owner, [base_name(c.name), c.name, c.base])
                     if not known.other_cask(k, c.base)}
            if len(found) == 1:
                in_tax(c, "the one product with its name of the publisher that the domain names: it gets the token",
                       next(iter(found)))
                continue
        if pub is None and (not owner or "/" in owner):
            _set(c, "apart", "its homepage lies on a site with many owners: the domain names no publisher")
            continue
        if pub is not None:
            place(c, pub, "the publisher of its domain")
            continue
        waiting.append((c, owner))
    found_first = lambda co: ((found_on or {}).get(co[0].homepage, {}).get("status") != "found", co[0].token)
    for c, owner in sorted(waiting, key=found_first):  # first the casks that make a publisher
        from_found(c, owner)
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
    withdraw_parties(known, publishers, products, extend)
    withdraw_pairs(known, products, extend)
    for prod in products.values():
        prod.members.sort(key=lambda c: (c.base != c.token, c.token))
    used = {p.publisher for p in products.values()}
    publishers = {k: v for k, v in publishers.items() if k in used}  # a new publisher without a new product: none
    return products, dict(extend), publishers, {k: sorted(v) for k, v in aliases.items()}


OTHER_PARTY = "the party behind it (its GitHub owner or bundle id) is another publisher in TAX than the one " \
              "it would join, so its publisher is a check by hand: "


def withdraw_parties(known: Known, publishers: dict, products: dict, extend: dict) -> list:
    """A new publisher whose party one of its casks shows to be a publisher in TAX is not made (TP5), nor are
    new publishers of the round that show one party between them: their casks stay apart for a check by hand.
    Checked over all the casks of a publisher together, as a cask without a bundle id can come first. Gives
    the casks set apart."""
    out = []

    def keys_of(pub: str) -> list:
        return [k for k, p in products.items() if p.publisher == pub] + [k for k in extend if k.startswith(pub + "/")]

    def members_of(pub: str) -> list:
        return [c for k in keys_of(pub) for c in (products[k].members if k in products else extend[k])]

    def withdraw(pub: str, reason: str) -> None:
        members = members_of(pub)
        publishers.pop(pub)
        for k in keys_of(pub):
            products.pop(k, None)
            extend.pop(k, None)
        for c in members:
            _set(c, "apart", reason)
            out.append(c)

    for pub in list(publishers):
        members = members_of(pub)
        same = sorted(set().union(*(known.same_party(c.party) for c in members)) - {pub}) if members else []
        if same:
            withdraw(pub, "the party behind it (its GitHub owner or bundle id) is a publisher in TAX, so a new "
                          "publisher is a check by hand: " + ", ".join(same[:3]))
    skip = getattr(known, "not_a_party", set())
    by_form: dict[str, set] = defaultdict(set)  # a form of a party -> the new publishers that show it
    for pub in publishers:
        for c in members_of(pub):
            for f in c.party:
                if f not in skip:
                    by_form[f].add(pub)
    shared: dict[str, set] = defaultdict(set)  # a new publisher -> the other new publishers of its party
    for pubs in by_form.values():
        for pub in pubs:
            shared[pub] |= pubs - {pub}
    for pub in sorted(p for p in shared if shared[p]):
        withdraw(pub, "the party behind it (its GitHub owner or bundle id) is that of another new publisher of "
                      "this round, so one publisher or two is a check by hand: " + ", ".join(sorted(shared[pub])[:3]))
    return out


NEW_PAIR = "after this round its publisher would share a party form (GitHub owner or bundle id) with another " \
           "publisher, which it did not before, so one publisher or two is a check by hand: "


def pairs_of(forms: dict) -> dict:
    """The pairs of publishers that share a party form: (a, b) -> the forms they share."""
    by_form: dict[str, set] = defaultdict(set)
    for pub, fs in forms.items():
        for f in fs:
            by_form[f].add(pub)
    out: dict[tuple, set] = defaultdict(set)
    for f, pubs in by_form.items():
        pubs = sorted(pubs)
        for i, a in enumerate(pubs):
            for b in pubs[i + 1:]:
                out[(a, b)].add(f)
    return out


def withdraw_pairs(known: Known, products: dict, extend: dict) -> list:
    """Every pair of publishers that shares a party form after the round and did not before it (TP5), whatever
    put it there: a new publisher, a product at a publisher in TAX, a token on a product in TAX, or two of those in
    one round. The casks of the round that give such a pair its form stay apart, with the pair in the reason;
    repeated until the round makes no new pair. Gives the casks set apart."""
    before = getattr(known, "forms", {})
    old = set(pairs_of(before))
    skip = getattr(known, "not_a_party", set())
    out = []
    while True:
        placed = [(p.publisher, c, ("products", k)) for k, p in products.items() for c in p.members]
        placed += [(known.owner_pub.get(k, k.split("/")[0]), c, ("extend", k)) for k, cs in extend.items() for c in cs]
        after = defaultdict(set, {k: set(v) for k, v in before.items()})
        for pub, c, _ in placed:
            after[pub] |= {f for f in c.party if f not in skip}
        new = {pair: fs for pair, fs in pairs_of(after).items() if pair not in old}
        if not new:
            return out
        hit = []
        for pub, c, where in placed:
            for (a, b), fs in new.items():
                if pub in (a, b) and set(c.party) & fs:
                    hit.append((c, where, f"{a} / {b}: " + ", ".join(sorted(fs))))
                    break
        for c, (kind, key), pair in hit:
            if kind == "products" and key in products:
                products[key].members.remove(c)
                if not products[key].members:
                    products.pop(key)
            elif kind == "extend" and c in extend.get(key, []):
                extend[key].remove(c)
                if not extend[key]:
                    extend.pop(key)
            _set(c, "apart", NEW_PAIR + pair)
            out.append(c)


def new_pairs(reasons) -> list[str]:
    """The pairs a round did not make, from the reasons of its outcomes."""
    return sorted({r[len(NEW_PAIR):] for r in reasons if r.startswith(NEW_PAIR)})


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


def with_aliases(text: str, keys: list) -> str:
    """The file of a publisher in TAX with `keys` added to its aliases."""
    lines = text.splitlines(keepends=True)
    at = next((i for i, line in enumerate(lines) if line.startswith("aliases:")), None)
    have = set()
    if at is not None:
        end = at + 1
        while end < len(lines) and lines[end].startswith("- "):
            have.add(lines[end][2:].strip())
            end += 1
    new = [f"- {k}\n" for k in keys if k not in have]
    if at is None:
        return text + ("" if text.endswith("\n") else "\n") + "aliases:\n" + "".join(new)
    return "".join(lines[:at] + ["aliases:\n"] + lines[at + 1:end] + new + lines[end:])


def publisher_text(key: str, pub: dict) -> str:
    return yaml.safe_dump({"key": key, "name": pub["name"], "source": pub["page"], "aliases": []},
                          sort_keys=False, allow_unicode=True, width=200)


def files_of(products: dict, extend: dict, root: Path = ROOT, publishers: dict | None = None,
             aliases: dict | None = None) -> dict[str, str]:
    files = {f"publishers/{k}.yaml": publisher_text(k, v) for k, v in (publishers or {}).items()}
    for key, keys in (aliases or {}).items():
        rel = f"publishers/{key}.yaml"
        files[rel] = with_aliases((root / rel).read_text(encoding="utf-8"), keys)
    files.update({f"products/{k}.yaml": p.text() for k, p in products.items()})
    for key, members in extend.items():
        rel = f"products/{key}.yaml"
        files[rel] = with_homebrew((root / rel).read_text(encoding="utf-8"), members)
    return files


def guard(products: dict, extend: dict, root: Path = ROOT, data: lint.Dataset | None = None,
          publishers: dict | None = None, aliases: dict | None = None) -> list:
    """The lint on everything the round writes, against TAX. Only an error stops a file: its casks are
    set apart with that finding, and so is every product of a publisher whose file has one. Repeated
    until the lint finds no error."""
    data = data or lint.Dataset(root, detailed=set())
    publishers = publishers if publishers is not None else {}
    apart = []
    while True:
        files = files_of(products, extend, root, publishers, aliases)
        hit: dict[str, lint.Finding] = {}
        for f in data.check(report=set(files), overrides=files):
            if f.level != "signal":
                hit.setdefault(f.file, f)
        if not hit:
            return apart
        for rel, f in sorted(hit.items(), key=lambda kv: (not kv[0].startswith("publishers/"), kv[0])):
            apart.append(f)
            if rel.startswith("publishers/"):
                pub = rel[len("publishers/"):-len(".yaml")]
                publishers.pop(pub, None)
                if aliases:
                    aliases.pop(pub, None)  # an alias the lint refuses: the products under it go below
                for key in [k for k, p in products.items() if p.publisher == pub]:
                    for c in products.pop(key).members:
                        _set(c, "apart", f"its publisher: {f.rule}: {f.message}", key)
                continue
            key = rel[len("products/"):-len(".yaml")]
            for c in products.pop(key, Product(key, "", "")).members + extend.pop(key, []):
                _set(c, "apart", f"{f.rule}: {f.message}", key)


def report(casks: list[Cask], products: dict, extend: dict, source: str, publishers: dict | None = None,
           aliases: dict | None = None) -> str:
    by = Counter(c.outcome for c in casks)
    reasons = Counter(winget.kind_of(re.sub(r": [a-z0-9-]+(/[a-z0-9-]+)?(, [a-z0-9-]+(/[a-z0-9-]+)?)*$", ": …", c.reason))
                      for c in casks if c.reason)
    total = len(casks)
    lines = [f"## Homebrew casks as a filler ({source})", "",
             f"{total:,} living casks (no font, nothing deprecated or disabled). {len(products):,} new products "
             f"({sum(p.publisher not in (publishers or {}) for p in products.values()):,} at a publisher in TAX, "
             f"{sum(p.publisher in (publishers or {}) for p in products.values()):,} at a new publisher); "
             f"{len(extend):,} products in TAX get a token; {len(publishers or {}):,} new publishers; "
             f"{len(aliases or {}):,} publishers in TAX get an alias. "
             "No AI call: a publisher not known by domain comes from the found file, a check by hand from the "
             "decided file.", "",
             "| outcome | casks | share |", "| --- | ---: | ---: |"]
    for o in ("taken-in", "in-tax", "apart", "later"):
        lines.append(f"| {o} | {by[o]:,} | {by[o] / total:.1%} |" if total else f"| {o} | 0 | |")
    lines += ["", "| reason | casks |", "| --- | ---: |"]
    lines += [f"| {r} | {n:,} |" for r, n in reasons.most_common()]
    pairs = new_pairs(c.reason for c in casks)
    lines += ["", f"Pairs of publishers that would share a party form after this round and did not before: {len(pairs)}."]
    lines += [f"- {p}" for p in pairs]
    return "\n".join(lines) + "\n"


def read_decided(path: Path) -> dict[str, dict]:
    """Per token and group what a reader decided (tools/prompts/homebrew-same.md): verdict, key, publisher,
    reason. A cask can wait for two checks, say another way of writing its publisher and then its name."""
    out: dict[str, dict] = defaultdict(dict)
    with path.open(encoding="utf-8", newline="") as f:
        for r in csv.DictReader(f):
            out[r["token"]][r["group"]] = r
    return dict(out)


def run(casks_path: Path, out: Path, root: Path = ROOT, write: bool = False, found: Path | None = None,
        words: dict | None = None, decided: Path | None = None) -> dict:
    casks = read(casks_path)
    products, extend, publishers, aliases = plan(casks, root, read_found(found) if found else None,
                                                 load_words() if words is None else words,
                                                 read_decided(decided) if decided else None)
    guard(products, extend, root, publishers=publishers, aliases=aliases)
    files = files_of(products, extend, root, publishers, aliases)
    out.mkdir(parents=True, exist_ok=True)
    target = root if write else out / "data"
    for rel, text in files.items():
        (target / rel).parent.mkdir(parents=True, exist_ok=True)
        (target / rel).write_text(text, encoding="utf-8")
    text = report(casks, products, extend, casks_path.name, publishers, aliases)
    (out / "report.md").write_text(text, encoding="utf-8")
    (out / "outcomes.json").write_text(json.dumps([asdict(c) for c in casks], indent=0, ensure_ascii=False) + "\n",
                                       encoding="utf-8")
    with (out / "apart.csv").open("w", newline="", encoding="utf-8") as f:  # for referee/import/
        w = csv.writer(f, lineterminator="\n")
        w.writerow(["token", "outcome", "reason", "product", "name", "homepage", "page"])
        w.writerows([c.token, c.outcome, c.reason, c.product, c.name, c.homepage, c.page]
                    for c in casks if c.outcome in ("apart", "later"))
    return {"casks": casks, "products": products, "extend": extend, "publishers": publishers, "aliases": aliases,
            "files": files,
            "report": text}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--casks", required=True, help="cask.json of Homebrew")
    p.add_argument("--out", required=True)
    p.add_argument("--root", default=str(ROOT))
    p.add_argument("--write", action="store_true", help="write into the dataset (else OUT/data)")
    p.add_argument("--found", help="per homepage the publisher a reader found, with its quote (CSV)")
    p.add_argument("--decided", help="per token what a reader decided for a cask that waits for a check (CSV)")
    a = p.parse_args(argv)
    got = run(Path(a.casks), Path(a.out), Path(a.root), a.write, Path(a.found) if a.found else None,
              decided=Path(a.decided) if a.decided else None)
    print(got["report"], end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
