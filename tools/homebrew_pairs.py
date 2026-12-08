#!/usr/bin/env python3
"""Which products in TAX a reader reads next to a Homebrew product (tools/prompts/homebrew-check.md).

A Homebrew product may be a product TAX already has, under another name or at another publisher.
A reader can only find that when the product in TAX lies next to it: the choice of candidates
decides what can be found. Four comparisons choose them; the last three over all publishers:

    publisher  every other product of its own publisher
    name       the name of the product (its name, the part of its key, its aliases, the publisher
               plus the name, and those without common words such as Desktop or Client) is the name
               of a software product in TAX in one of those forms
    installs   what its casks install (the app, the package, the installer, the bundle id it quits
               or the package id it removes, in cask.json) is the name of a product in TAX in one of
               those forms, the package part of one of its winget ids ("Fork" of Fork.Fork), or what
               the casks of that product install
    party      the party behind it (the key, name and aliases of its publisher, with and without
               words that only say it is a company; the domain of the homepage of its casks; the
               vendor part of the bundle and package ids they install, "kairos" of com.kairos.duetMac)
               is the party of another publisher in one of those forms, or the publisher part of a
               winget id of one of its products ("Tarma" of Tarma.PublishOrPerish): the products of
               that publisher, or of a publisher with more than fifteen products those that share a
               word of the name

A name compares as letters and digits only, in lower case. Numbers that are a version or a build
and words that only name a platform (arm64, mac) fall away from what a cask installs: the package
"R-4.6.2-arm64.pkg" is R, the package id "net.temurin.27.jdk" is Temurin JDK. A form of fewer than
four characters only counts against the package part of a winget id or what a cask installs, never
against a name alone. A form that more than fifteen products go by ("connect", "updater") names none
of them and chooses nothing.

The known pairs (--known: a JSON file of products as they were before they were merged, and the
product in TAX they are) measure the choice: each pair must be offered, by the comparisons
together. Turning one comparison off makes the count drop; that shows each one finds pairs the
others do not.

    python tools/homebrew_pairs.py --casks cask.json --out pairs.json
    python tools/homebrew_pairs.py --casks cask.json --known tests/fixtures/homebrew-known-pairs.json
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import census  # noqa: E402
import sites  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
PAGE = sites.value("fillers")["homebrew"]  # where Homebrew describes a cask (referee/sites.yaml, TG4)
COMPARISONS = ("publisher", "name", "installs", "party")
MANY = 15  # a form that more products than this go by names none of them ("connect", "updater")
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)

# words that say what kind of thing it is, not which one: a name without them is still the name
COMMON = set("""app apps application desktop client server cli tool tools the for and of a an by pro plus lite free
studio player editor manager mac macos osx os x launcher helper driver drivers utility utilities software
edition version beta preview community suite online cloud web mobile assistant browser viewer reader
converter monitor menubar menu bar new my open inc llc ltd gmbh co corp corporation company labs lab team
project technologies technology systems installer install setup uninstaller pkg mpkg dmg component
plugin plugins core main common resources support daemon agent service package packages product
components engine ui edit com data update updater xpc helpertool shipit vst vst3 au aax clap v2 v3 next""".split())
# the vendor part of a bundle id that names the tool an app was built with, not its maker
BUILDERS = {"electron", "github", "install4j", "todesktop", "sparkle", "squirrel", "itch", "wails"}
# words in a file name that only say for which machine it is built
PLATFORM = set("arm arm64 aarch64 x64 x86 x8664 amd64 intel universal mac macos macosx osx darwin apple silicon".split())


def fold(text: str) -> str:
    return census.fold(text)


def words(text: str) -> list[str]:
    text = unicodedata.normalize("NFKD", text or "").lower().replace("&", " ")
    return re.findall(r"[a-z0-9]+", text)


def name_forms(name: str, key: str, publisher_name: str = "", aliases: list | None = None) -> set[str]:
    """The forms a product's name goes by: the name, the part of the key, the aliases, the publisher
    plus the name, the name without the publisher's words, and each of those without common words."""
    nw, kw, pw = words(name), words(key.split("/")[-1].replace("-", " ")), words(publisher_name)
    lists = [nw, kw, pw + nw, [w for w in nw if w not in pw]]
    lists += [words(a.split("/")[-1].replace("-", " ")) for a in aliases or []]
    out = set()
    for ws in lists:
        out.add("".join(ws))
        out.add("".join(w for w in ws if w not in COMMON))
    return {f for f in out if len(f) >= 4 and f not in COMMON}


def winget_forms(ident: str) -> set[str]:
    """The package part of a winget id, without numbers that are a version: Fork of Fork.Fork,
    Temurin JDK of EclipseAdoptium.Temurin.27.JDK; and the first word of that part."""
    parts = [p for p in ident.split(".")[1:] if p and not p.isdigit()]
    if not parts:
        return set()
    return {f for f in {fold("".join(parts)), fold(parts[0])} if f}


def file_forms(name: str) -> set[str]:
    """A file a cask installs, as a name: "Fork.app" is Fork, "R-4.6.2-arm64.pkg" is R."""
    base = name.strip().rstrip("/").rsplit("/", 1)[-1]
    base = re.sub(r"\.(app|pkg|mpkg|prefPane|qlgenerator|plugin|vst3|component|saver|dmg)$", "", base, flags=re.I)
    tokens = re.split(r"[\s_\-.()]+", base)
    keep = [t for t in tokens if t and not re.search(r"\d", t) and fold(t) not in PLATFORM]
    whole = [t for t in tokens if t]
    out = {fold("".join(keep)), fold("".join(w for w in keep if fold(w) not in COMMON))}
    # "OpenJDK27U" keeps its letters when the numbers stand inside a word
    out.add(fold("".join(re.sub(r"\d+[a-z]?\b", "", t) for t in whole if fold(t) not in PLATFORM)))
    return {f for f in out if f}


def bundle_forms(ident: str) -> set[str]:
    """A bundle id or package id as a name: the parts after the domain, without numbers;
    "com.logos.Logos" is Logos, "net.temurin.27.jdk" is Temurin JDK."""
    parts = [p for p in ident.rstrip("*").split(".") if p and not p.isdigit()]
    if len(parts) < 2:
        return set()
    out = {fold("".join(parts[1:]))}
    out |= {fold(p) for p in parts[2:]}
    return {f for f in out if f and f not in COMMON}


def installs_of(cask: dict) -> list[str]:
    """What a cask puts on the computer, by file name or id."""
    out = []
    for a in cask.get("artifacts") or []:
        if not isinstance(a, dict):
            continue
        for kind in ("app", "pkg", "suite"):
            for x in a.get(kind) or []:
                if isinstance(x, str):
                    out.append(x)
                elif isinstance(x, dict) and isinstance(x.get("target"), str):
                    out.append(x["target"])
        for x in a.get("installer") or []:
            if isinstance(x, dict) and isinstance(x.get("manual"), str):
                out.append(x["manual"])
        for u in a.get("uninstall") or []:
            if isinstance(u, dict):
                for k in ("quit", "pkgutil", "launchctl"):
                    v = u.get(k)
                    for x in [v] if isinstance(v, str) else v or []:
                        if isinstance(x, str):
                            out.append("id:" + x)
    return out


def party_forms(key: str, name: str = "", aliases: list | None = None) -> set[str]:
    """The forms a party goes by: its key, name and aliases, each also without the words that only
    say it is a company ("NICE Software" is NICE)."""
    out = set()
    for n in [key.replace("-", " "), name, *[a.replace("-", " ") for a in aliases or []]]:
        out |= {census.fold(n), census.fold_company(n)}
    return {f for f in out if len(f) >= 4 and f not in COMMON}


def domain_form(url: str) -> str:
    """The party a homepage or source shows by its domain: "duetdisplay" of www.duetdisplay.com.
    None for a site with many owners."""
    owner = census.owner(url or "") if url else None
    if not owner or "/" in owner:
        return ""
    return census.fold(owner.split(".")[0])


def vendor_forms(cask: dict) -> set[str]:
    """The vendor part of the ids a cask installs or removes: "kairos" of com.kairos.duetMac."""
    out = set()
    for x in installs_of(cask):
        if x.startswith("id:"):
            parts = x[3:].rstrip("*").split(".")
            if len(parts) >= 3:
                out.add(fold(re.sub(r"\d+$", "", parts[1])))
    return {f for f in out if len(f) >= 4 and f not in COMMON and f not in BUILDERS}


def winget_party(ident: str) -> str:
    """The publisher part of a winget id: Tarma of Tarma.PublishOrPerish."""
    return fold(ident.split(".")[0]) if "." in ident else ""


def install_forms(cask: dict) -> set[str]:
    out = set()
    for x in installs_of(cask):
        out |= bundle_forms(x[3:]) if x.startswith("id:") else file_forms(x)
    return {f for f in out if f not in COMMON}


class Field:
    """The products a Homebrew product is compared with, by form."""

    def __init__(self, products: list[dict], casks: dict[str, dict]):
        self.products = {p["key"]: p for p in products}
        self.by_name = defaultdict(set)      # name form -> software products
        self.by_identity = defaultdict(set)  # winget package form or install form -> products
        self.tokens = {}
        self.by_publisher = defaultdict(set)
        self.by_party = defaultdict(set)  # party form -> publishers
        for p in products:
            toks = tokens_of(p)
            self.tokens[p["key"]] = set(toks)
            self.by_publisher[p.get("publisher", "")].add(p["key"])
            names = name_forms(p.get("name", ""), p["key"], p.get("publisher_name", ""), p.get("aliases"))
            if p.get("kind", "software") == "software":
                for f in names:
                    self.by_name[f].add(p["key"])
            for i in p.get("identifiers") or []:
                if "winget" in i:
                    for f in winget_forms(str(i["winget"])):
                        self.by_identity[f].add(p["key"])
            for t in toks:
                for f in install_forms(casks.get(t) or {}):
                    self.by_identity[f].add(p["key"])
            pub = p.get("publisher", "")
            forms = party_forms(pub, p.get("publisher_name", ""), p.get("publisher_aliases"))
            forms.add(domain_form(p.get("publisher_source", "")))
            for i in p.get("identifiers") or []:
                if "winget" in i:
                    forms.add(winget_party(str(i["winget"])))
            for t in toks:
                forms |= vendor_forms(casks.get(t) or {})
            for f in forms:
                if len(f) >= 4 and f not in COMMON:
                    self.by_party[f].add(pub)

    def candidates(self, product: dict, casks: dict[str, dict], use=COMPARISONS) -> dict[str, str]:
        """The products in TAX to read next to this one, each with why it was chosen."""
        out: dict[str, str] = {}
        names = name_forms(product.get("name", ""), product["key"], product.get("publisher_name", ""),
                           product.get("aliases"))
        if "publisher" in use:
            for k in sorted(self.by_publisher.get(product.get("publisher", ""), ())):
                out.setdefault(k, "a product of the same publisher")
        if "name" in use:
            for f in sorted(names):
                if len(self.by_name.get(f, ())) > MANY:
                    continue
                for k in self.by_name.get(f, ()):
                    out.setdefault(k, f"the same name ({f})")
        if "installs" in use:
            for t in tokens_of(product):
                for f in sorted(install_forms(casks.get(t) or {})):
                    hits = set(self.by_identity.get(f, ()))
                    if len(f) >= 4:
                        hits |= self.by_name.get(f, set())
                    if len(hits) > MANY:
                        continue
                    for k in sorted(hits):
                        out.setdefault(k, f"the cask {t} installs {f}")
        if "party" in use:
            pub = product.get("publisher", "")
            forms = party_forms(pub, product.get("publisher_name", ""), product.get("publisher_aliases"))
            for t in tokens_of(product):
                c = casks.get(t) or {}
                forms.add(domain_form(c.get("homepage", "")))
                forms |= vendor_forms(c)
            words = {w for w in name_words(product.get("name", "")) if len(w) >= 3}
            for f in sorted(x for x in forms if len(x) >= 4):
                others = self.by_party.get(f, set()) - {pub}
                if len(others) > MANY:
                    continue
                for other in sorted(others):
                    keys = self.by_publisher.get(other, set())
                    if len(keys) > MANY:
                        keys = {k for k in keys if words & set(name_words(self.products[k].get("name", "")))}
                    for k in sorted(keys):
                        out.setdefault(k, f"the party {f} is also the publisher {other}")
        own = set(tokens_of(product))
        return {k: why for k, why in out.items() if k != product["key"] and not (own & self.tokens.get(k, set()))}


def name_words(name: str) -> list[str]:
    return [w for w in words(name) if w not in COMMON]


def tokens_of(product: dict) -> list[str]:
    return [str(i["homebrew"]) for i in product.get("identifiers") or [] if "homebrew" in i]


def is_homebrew(product: dict) -> bool:
    """A product the Homebrew round made: its source is the page of one of its casks."""
    return product.get("source") in {PAGE.format(token=t) for t in tokens_of(product)}


def load_tax(root: Path = ROOT) -> list[dict]:
    pubs = {}
    for f in (root / "publishers").glob("*.yaml"):
        d = yaml.load(f.read_text(encoding="utf-8"), Loader=LOADER) or {}
        pubs[d.get("key", f.stem)] = d
    out = []
    for f in sorted((root / "products").glob("*/*.yaml")):
        d = yaml.load(f.read_text(encoding="utf-8"), Loader=LOADER) or {}
        d.setdefault("publisher", f.parent.name)
        pub = pubs.get(d["publisher"]) or {}
        d["publisher_name"] = pub.get("name", d["publisher"])
        d["publisher_aliases"] = pub.get("aliases") or []
        d["publisher_source"] = pub.get("source", "")
        out.append(d)
    return out


def load_casks(path: Path) -> dict[str, dict]:
    return {c["token"]: c for c in json.loads(path.read_text(encoding="utf-8"))}


def offered(known: list[dict], field: Field, casks: dict, use=COMPARISONS) -> list[dict]:
    """The known pairs the choice offers: per pair its product as it was and the product in TAX it is."""
    return [k for k in known if k["same_as"] in field.candidates(k["product"], casks, use)]


def measure(known: list[dict], products: list[dict], casks: dict) -> dict[str, int]:
    """The known pairs offered, by both comparisons and by each alone. The field holds the given
    products, with what a merge left of the known products taken out (their tokens, their keys
    as aliases, and their publishers as aliases of a publisher), and the known products as they were."""
    gone_keys = {k["product"]["key"] for k in known}
    gone_tokens = {t for k in known for t in tokens_of(k["product"])}
    gone_pubs = {k["product"]["publisher"] for k in known}
    field = []
    for p in products:
        if p["key"] in gone_keys:
            continue
        p = dict(p, aliases=[a for a in p.get("aliases") or [] if a not in gone_keys],
                 publisher_aliases=[a for a in p.get("publisher_aliases") or [] if a not in gone_pubs],
                 identifiers=[i for i in p.get("identifiers") or [] if str(i.get("homebrew")) not in gone_tokens])
        field.append(p)
    casks = {**casks, **{c["token"]: c for k in known for c in k.get("casks", [])}}
    found = Field(field + [k["product"] for k in known], casks)
    out = {"+".join(COMPARISONS): len(offered(known, found, casks))}
    for off in COMPARISONS:
        use = tuple(c for c in COMPARISONS if c != off)
        out["without " + off] = len(offered(known, found, casks, use))
    for only in COMPARISONS:
        out["only " + only] = len(offered(known, found, casks, (only,)))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--casks", type=Path, required=True)
    ap.add_argument("--root", type=Path, default=ROOT)
    ap.add_argument("--out", type=Path, help="the pairs as JSON: per Homebrew product its candidates")
    ap.add_argument("--known", type=Path, help="known pairs: count how many the choice offers")
    a = ap.parse_args(argv)
    casks, products = load_casks(a.casks), load_tax(a.root)
    if a.known:
        known = json.loads(a.known.read_text(encoding="utf-8"))
        for use, n in measure(known, products, casks).items():
            print(f"offered, {use}: {n} of {len(known)}")
    if a.out:
        field = Field(products, casks)
        pairs = {}
        for p in products:
            if is_homebrew(p):
                found = field.candidates(p, casks)
                if found:
                    pairs[p["key"]] = found
        a.out.write_text(json.dumps(pairs, indent=1, sort_keys=True), encoding="utf-8")
        print(f"{sum(map(is_homebrew, products))} Homebrew products, {len(pairs)} with candidates, "
              f"{sum(len(v) for v in pairs.values())} pairs")
    return 0


if __name__ == "__main__":
    sys.exit(main())
