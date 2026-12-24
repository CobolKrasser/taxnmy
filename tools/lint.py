#!/usr/bin/env python3
"""Lint the TAXNMY data: the writing rule, referee rules TE1, TK2 (the key starts with the brand, TAX-81) and TK3 (with only public addresses as sources, TAX-34) and lookalikes (TV3), where a second source stands (TV4), the parent of a publisher (a publisher in TAXNMY, no cycle), a product's second source that repeats its first, and a publisher name that is a sentence of law or a longer form of its winget id (TP5, a signal), and a trademark sign in a name (TK2, TAX-86), and on a new or changed product a region in its name or an alias that is its key with a version (TP3, a signal, TAX-98), a star in the name of any product (TP3, a signal, TAX-100), and a name that starts with the brand of its publisher (rule 8 of the fill, an error; a signal when the name is only the brand, TAX-101), and the models of a product: one address per model, a source on a model of software, and an earlier key of a model that stands also at its product, and no key of a product as its own alias (TP3, TK3, TAX-102), and the parts of a product, its parent, the pages per alias, and the publisher of a model (TE1, TK3, TP5).

Usage: python tools/lint.py [ROOT] [--changed FILE [--base REV]]

ROOT is the directory that holds products/, publishers/ and schema/
(default: the repository this script is in). With --changed, FILE lists
the changed paths (one per line, relative to ROOT; - for stdin): the lint
then reports only on those files, compared with the whole dataset, so a
pull request sees only what its own files cause. The parent of a product is the exception: it is checked on every
product, because a change that takes a parent out breaks files it does not touch. With --base, a product name
that is the same at the git revision REV is no new name: rule 8 of the fill
(the name without the brand of its publisher) holds only for a new or changed
name. Prints one line per finding:

    <file>:<line>: <rule>: <message>

and exits with 1 if there is at least one error. A signal does not fail.
No network, no AI, no keys.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

import jsonschema
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parent))
import address  # noqa: E402
import guard  # noqa: E402
import keyrule  # noqa: E402
import models  # noqa: E402
import parents  # noqa: E402
import sites  # noqa: E402

REPO = Path(__file__).resolve().parent.parent
LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)  # libyaml when it is there: the same result, faster


@dataclass(frozen=True)
class Finding:
    file: str
    line: int
    rule: str
    message: str
    level: str = "error"  # "error" or "signal"

    def __str__(self) -> str:
        tag = "" if self.level == "error" else " (signal)"
        return f"{self.file}:{self.line}: {self.rule}{tag}: {self.message}"


@dataclass
class Record:
    file: str
    data: dict
    lines: dict  # path tuple -> line number (1-based)

    def line(self, *path) -> int:
        path = tuple(path)
        while path not in self.lines and path:
            path = path[:-1]
        return self.lines.get(path, 1)


def _line_map(node, path=(), out=None) -> dict:
    out = {} if out is None else out
    out.setdefault(path, node.start_mark.line + 1)
    if isinstance(node, yaml.MappingNode):
        for k, v in node.value:
            out[path + (k.value,)] = k.start_mark.line + 1
            _line_map(v, path + (k.value,), out)
            out[path + (k.value,)] = k.start_mark.line + 1
    elif isinstance(node, yaml.SequenceNode):
        for i, v in enumerate(node.value):
            _line_map(v, path + (i,), out)
    return out


def load(path: Path, root: Path, findings: list) -> Record | None:
    return parse(path.relative_to(root).as_posix(), path.read_text(encoding="utf-8"), findings)


def parse(rel: str, text: str, findings: list, lines: bool = True) -> Record | None:
    """A record from the text of a file. Without `lines` no line numbers are kept: for a file whose
    findings are not reported, which is then read in one pass."""
    try:
        node = yaml.compose(text, Loader=LOADER) if lines else None
        data = yaml.load(text, Loader=LOADER)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        findings.append(Finding(rel, mark.line + 1 if mark else 1, "TE1", f"not valid YAML: {exc}"))
        return None
    if not isinstance(data, dict):
        findings.append(Finding(rel, 1, "TE1", "the file must hold a mapping of fields"))
        return None
    for path, first, line in _duplicates(node):
        findings.append(Finding(rel, line, "TE1", f"{'/'.join(map(str, path))}: the key stands twice (first on line {first}); "
                                                  "a reader keeps only the last, so the first is lost"))
    return Record(rel, data, _line_map(node) if node is not None else {})


def _duplicates(node, path=()):
    """(path, line of the first, line of the second) of every key that stands twice in one mapping (TAX-68).
    YAML wants the keys of a mapping to differ; PyYAML reads such a file without a word and keeps the last."""
    if isinstance(node, yaml.MappingNode):
        seen: dict = {}
        for k, v in node.value:
            if k.value in seen:
                yield path + (k.value,), seen[k.value], k.start_mark.line + 1
            seen.setdefault(k.value, k.start_mark.line + 1)
            yield from _duplicates(v, path + (k.value,))
    elif isinstance(node, yaml.SequenceNode):
        for i, v in enumerate(node.value):
            yield from _duplicates(v, path + (i,))


# What a field that takes one of several forms needs, in words: the schema's own message ("is not valid
# under any of the given schemas") does not say it.
ONE_OF = {
    "versions": "needs `source`, the page where the versions are published, or, when the publisher publishes no "
                "versions (TP1, TAX-67), `published: false` with `updates`, the page where the publisher says "
                "itself that the product gets updates, or, for a device of the first fill (rule 6 of the fill, "
                "TAX-74), `assumed: true` with `listed`, the page of the fill source that lists it; next to `source` or "
                "`updates`, `regions` (TAX-80); nothing else",
}

# TAX-74, criterion 4: a source of the versions ends the note that the updates are assumed.
BOTH = ("carries both a source of the versions and the note that its updates are assumed (rule 6 of the fill, "
        "TAX-74); with a source of the versions the note goes: keep `source`, remove `assumed` and `listed`")


# TAX-80, criteria 3 and 5: a region stands only where the publisher itself confirms the updates.
REGION_ASSUMED = ("carries `regions` next to the note that its updates are assumed (rule 6 of the fill, TAX-74); a "
                  "region stands only with a source of the versions or a page of the publisher on its updates (TP3, "
                  "TAX-80): who has the page of the region has the confirmation of the updates")
REGION_FORM = ("`regions` is a list of regions, each with `name`, the name of the region as its source writes it, "
               "and `source`, a page of the publisher itself on which it says that the region gets updates of its "
               "own (TE1, TAX-80); {what}")


def _region_problem(regions) -> str:
    """What is wrong with `regions` in words, or ''."""
    if not isinstance(regions, list) or not regions:
        return "it is not a list with at least one region"
    for i, region in enumerate(regions):
        if not isinstance(region, dict):
            return f"region {i} is not a name with a source"
        missing = [f for f in ("name", "source") if not isinstance(region.get(f), str) or not region[f].strip()]
        if missing:
            return f"region {i} has no {' and no '.join(f'`{f}`' for f in missing)}"
        other = sorted(set(region) - {"name", "source"})
        if other:
            return f"region {i} has {', '.join(f'`{f}`' for f in other)}, which a region does not take"
    return ""


MODEL_VERSIONS = ("needs its own versions source (TP3, TP4): `source`, the page where the versions of this model are "
                  "published, or `published: false` with `updates`, or, for a device of the first fill, `assumed: true` "
                  "with `listed`; nothing else")


MODEL_REGIONS = ("carries `regions`; a model has no regions: a regional edition of a model is a variant, an alias "
                 "(TP3). Remove `regions` from the versions of the model")


def _one_of(where: str, rec: Record) -> str:
    if re.fullmatch(r"models/\d+/versions", where):
        i = int(where.split("/")[1])
        model = (rec.data.get("models") or [{}])[i] if i < len(rec.data.get("models") or []) else {}
        if isinstance(model, dict) and isinstance(model.get("versions"), dict) and "regions" in model["versions"]:
            return MODEL_REGIONS
        return MODEL_VERSIONS
    if where == "versions":
        versions = rec.data.get("versions")
        if isinstance(versions, dict) and "regions" in versions and ("assumed" in versions or "listed" in versions):
            return REGION_ASSUMED
        if isinstance(versions, dict) and "source" in versions and ("assumed" in versions or "listed" in versions):
            return BOTH
        if isinstance(versions, dict) and "regions" in versions:
            what = _region_problem(versions["regions"])
            if what:
                return REGION_FORM.format(what=what)
    return ONE_OF.get(where)


def check_schema(rec: Record, validator, findings: list) -> bool:
    errors = sorted(validator.iter_errors(rec.data), key=lambda e: list(map(str, e.absolute_path)))
    for err in errors:
        where = "/".join(map(str, err.absolute_path))
        message = (_one_of(where, rec) or err.message) if err.validator == "oneOf" else err.message
        msg = f"{where}: {message}" if where else message
        findings.append(Finding(rec.file, rec.line(*err.absolute_path), "TE1", msg))
    return not errors


URL_FIELDS = {"source", "url", "second_source", "updates", "listed"}  # the fields that hold a URL, wherever they are


def _urls(node, path=()):
    """(path, value) of every URL field in a record."""
    if isinstance(node, dict):
        for k, v in node.items():
            yield from _urls(v, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from _urls(v, path + (i,))
    elif isinstance(node, str) and path and path[-1] in URL_FIELDS:
        yield path, node


def check_addresses(rec: Record, findings: list) -> None:
    """TE1 (TAX-34): a source is on a public address: no IP address, no localhost, no internal name.
    The scheme (https) is the schema's; this looks at the host. No network: what a name resolves to is
    checked by the reader when it connects (tools/address.py)."""
    for path, url in _urls(rec.data):
        why = address.problem(url)
        if why and "scheme" not in why:
            findings.append(Finding(rec.file, rec.line(*path), "TE1", f"{'/'.join(map(str, path))}: {url}: {why}"))


def _s2(rec, findings, path, problems):
    for p in problems:
        findings.append(Finding(rec.file, rec.line(*path), "TK2", p))


def check_trademark(rec: Record, findings: list) -> None:
    """TK2 (TAX-86): a trademark sign (™, ®, "(TM)", "(R)") is no part of a name, nor of the key made from it."""
    name = rec.data["name"]
    signs = keyrule.trademark_signs(name)
    if signs:
        _s2(rec, findings, ("name",), [f"name {name!r} holds the trademark sign {', '.join(dict.fromkeys(signs))}; "
                                       f"a trademark sign is no part of a name: {keyrule.without_trademark(name)!r} (TAX-86)"])


def check_publisher(rec: Record, findings: list) -> None:
    key, name = rec.data["key"], rec.data["name"]
    check_trademark(rec, findings)
    problems = keyrule.part_problems(key, "publisher key")
    _s2(rec, findings, ("key",), problems)
    try:
        expected = keyrule.publisher_part(name)
    except keyrule.KeyRuleError as exc:
        _s2(rec, findings, ("name",), [f"name {name!r}: {exc}"])
    else:
        if not problems and key != expected:
            _s2(rec, findings, ("key",), [f"key {key!r} does not follow the writing rule for name {name!r}; expected {expected!r}"])
    if rec.file != f"publishers/{key}.yaml":
        _s2(rec, findings, ("key",), [f"key {key!r} does not match the file name; expected publishers/{key}.yaml"])
    for i, alias in enumerate(rec.data.get("aliases", [])):
        _s2(rec, findings, ("aliases", i), keyrule.part_problems(alias, "alias"))
    wrong = guard.second_source_place(rec.data)
    if wrong:
        findings.append(Finding(rec.file, rec.line("second_source"), "TV4", wrong))


# TP5: a sentence of law in a publisher name, not a name the publisher uses for itself (TAX-72). Generic: the
# words of a copyright line or of a legal relation, no brand (TG4).
LEGAL_SENTENCE = re.compile(
    r"\bor its (?:subsidiaries|affiliates)\b|\bcopyright\b|\(c\)|©|\ball rights reserved\b|\bd\.?\s?b\.?\s?a\b\.?"
    r"|\bformerly\b|\ba (?:subsidiary|part) of\b|\boperating as\b|\band/or\b|#\s*null\b"
    r"|^\s*(?:19|20)\d\d(?:\s*-\s*(?:19|20)\d\d)?\s*,?\s+\w",  # a year in front, as in a copyright line
    re.I)


WINGET_PAGE = sites.value("fillers")["winget"].split("{")[0]  # where winget describes a package (TG4)


# TP3 (TAX-98): a regional edition of a model is not a product of its own. Generic: the names of regions, no
# brand (TG4). A region name counts anywhere in a product name; a short code only between brackets, where it
# qualifies the name ("SCALANCE W1750D (JP)", "Firefox (en-US)") and is no part of a model number.
REGION_WORD = re.compile(r"(?<!\w)(China|Japan|Europe|Asia|India|Korea|Taiwan|USA|North America|Latin America"
                         r"|Asia[- ]Pacific|EMEA|APAC|LATAM)(?!\w)", re.I)
REGION_CODE = re.compile(r"(?<![\w.])(EU|US|UK|U\.S\.|U\.K\.|CN|JP|RoW|ROW|NAM|ME|USA|Global|International|Intl"
                         r"|Australia|Switzerland|Canada)(?![\w])")


def regions_in_name(name: str, owners: tuple = ()) -> list:
    """The regions a product name carries (TP3, TAX-98): a region word anywhere, or a region code between
    brackets. A word that is part of the key of the publisher or the brand (`owners`) is its name, no region."""
    found = [m.group(1) for m in REGION_WORD.finditer(name)
             if not any(f"-{keyrule.product_part(m.group(1))}-" in f"-{owner}-" for owner in owners)]
    for inner in re.findall(r"\(([^()]*)\)", name):
        found += [m.group(1) for m in REGION_CODE.finditer(inner)]
    return list(dict.fromkeys(found))


# TP3, TK2 (TAX-98): a version is no part of a key, so an alias that is the key with a version after it is no
# other name of the product but one of its versions. A version is a release mark (service pack, Java
# update, half-year release, patch or build after a number, a v before a number), or on software a number
# that is no year: a device carries numbers in its model and order numbers, and a year names a release of
# its own ("Office LTSC 2021").
VERSION_MARK = re.compile(r"sp\d+|v\d+|\d+u\d+|\d+h[12]|\d+[pb]\d+[a-z]?\d*")
VERSION_WORD = re.compile(r"\d+|v|sp|update|version|versions|all")


def version_in_alias(key: str, alias: str, kind: str = "software") -> str:
    """The version an alias adds at the end of the key, as words joined by '-', or '' (TAX-98). The parts of
    the alias and of the key are compared without the publisher in front of them."""
    pub, part = key.split("/", 1)
    alias_pub, alias_part = alias.split("/", 1) if alias.count("/") == 1 else ("", alias)
    for owner in (pub, alias_pub):
        alias_part = keyrule.without_publisher(alias_part, owner)
    part = keyrule.without_publisher(part, pub)
    if not alias_part.startswith(part + "-"):
        return ""
    extra = alias_part[len(part) + 1:]
    words = extra.split("-")
    if not all(VERSION_MARK.fullmatch(w) or VERSION_WORD.fullmatch(w) for w in words):
        return ""
    if any(VERSION_MARK.fullmatch(w) for w in words):
        return extra
    numbers = [w for w in words if w.isdigit()]
    if kind != "device" and numbers and not any(re.fullmatch(r"(19|20)\d\d", w) for w in numbers):
        return extra
    return ""


def version_alias(data: dict, alias: str) -> str:
    """The version an alias of a product adds to its key or to another of its aliases, or '' (TAX-98)."""
    for base in [data["key"]] + [a for a in data.get("aliases") or [] if a != alias]:
        if base.count("/") == 1:
            version = version_in_alias(base, alias, data["kind"])
            if version:
                return version
    return ""


def check_variant(rec: Record, findings: list) -> None:
    """TP3 (TAX-98), a signal on a new or changed product: a region in its name, or an alias that is the key
    with a version. A person judges; the whole dataset has been judged (TAX-98)."""
    data = rec.data
    owners = tuple(o for o in (data["publisher"], data.get("brand")) if o)
    regions = regions_in_name(data["name"], owners)
    if regions:
        findings.append(Finding(rec.file, rec.line("name"), "TP3",
                                f"name {data['name']!r} carries the region {', '.join(map(repr, regions))}; a regional "
                                "edition of a model is not a product of its own: it is an alias of the model, unless "
                                "a person judges that the region belongs to the name of the model (TAX-98)", "signal"))
    for i, alias in enumerate(data.get("aliases", [])):
        version = version_alias(data, alias)
        if version:
            findings.append(Finding(rec.file, rec.line("aliases", i), "TP3",
                                    f"alias {alias!r} is the key or another alias with the version {version!r}; a version is no other "
                                    "name of the product and is no alias of it (TAX-98)", "signal"))


def check_brand_name(rec: Record, findings: list) -> None:
    """Rule 8 of the fill (TAX-101), on a new or changed product: a name stands without the brand of its publisher
    at its start. A name that starts with the brand while something is left is an error; a name that is only the
    brand is a signal: a reader judges at the fill whether it is a product (TP1)."""
    data = rec.data
    brands = [data["key"].split("/")[0], data["publisher"], data.get("brand")]
    name = data["name"]
    if keyrule.only_brand(name, brands):
        findings.append(Finding(rec.file, rec.line("name"), "TK2",
                                f"name {name!r} is only the brand; a reader judges at the fill whether it is a product, "
                                "and without evidence it is not in TAX (rule 8 of the fill, TAX-101)", "signal"))
        return
    bare = keyrule.without_brand(name, brands)
    if bare != name.strip():
        _s2(rec, findings, ("name",), [f"name {name!r} starts with the brand {keyrule.brand_at_start(name, brands)!r}; "
                                       f"a name stands without the brand of its publisher: {bare!r} (rule 8 of the fill, TAX-101)"])


def check_pattern(rec: Record, findings: list) -> None:
    """TP3 (TAX-100), a signal on every product: a star in its name. A name with `*` is mostly a pattern of
    model numbers: a series. A series is one product only where a source shows one update for the whole series;
    else its models are the products. A person judges; a star that is no pattern (a censored word) stays."""
    name = str(rec.data["name"])
    if "*" in name:
        findings.append(Finding(rec.file, rec.line("name"), "TP3",
                                f"name {name!r} holds a star, mostly a pattern of models: a series is one product only "
                                "where a source shows one update for the whole series, else its models are the "
                                "products (TAX-100)", "signal"))


def check_publisher_name(rec: Record, winget_heads: set, findings: list) -> None:
    """TP5 (TAX-72, TAX-85), a signal: a person judges whether the publisher carries the name it uses itself.
    The name holds a sentence of law; or it ends in a legal form (the list of the writing rule); or the publisher comes from winget (its source is the page of a
    package) and its key starts with the first part of a winget id of one of its products and is longer
    (the key of a legal name, where the id names the brand)."""
    key, name = rec.data["key"], rec.data["name"]
    hit = LEGAL_SENTENCE.search(name)
    if hit:
        findings.append(Finding(rec.file, rec.line("name"), "TP5",
                                f"name {name!r} holds {hit.group(0)!r}, a sentence of law and not a name the "
                                "publisher uses itself; a person judges the name", "signal"))
    bare = keyrule.without_legal_form(name)
    if bare != name:
        findings.append(Finding(rec.file, rec.line("name"), "TP5",
                                f"name {name!r} ends in a legal form; the publisher's name is without it ({bare!r}), "
                                "unless a person judges that the word belongs to the name (TAX-85)", "signal"))
    for head in sorted(winget_heads) if str(rec.data.get("source", "")).startswith(WINGET_PAGE) else []:
        try:
            part = keyrule.publisher_part(head)
        except keyrule.KeyRuleError:
            continue
        if key != part and key.startswith(part + "-"):
            findings.append(Finding(rec.file, rec.line("key"), "TP5",
                                    f"key {key!r} starts with {part!r}, the first part of the winget id of its product, and "
                                    f"is longer; a person judges whether the publisher uses the name {head!r} itself, "
                                    "with this key as an alias", "signal"))
            break


WORDS = Path(__file__).resolve().parent / "data" / "words.txt.gz"  # the lower-case words of Webster's Second (web2)
_words: set | None = None


def common_words() -> set:
    global _words
    if _words is None:
        import gzip
        _words = set(gzip.decompress(WORDS.read_bytes()).decode("utf-8").split())
    return _words


def check_alias_word(rec: Record, findings: list) -> None:
    """TP5 (TAX-96), a signal: an alias of a publisher that is one common word and no word of its name. Such an
    alias is often the name of a product, and the next publisher of that name would land here; a person
    judges whether it is a name of the party."""
    own = set(re.findall(r"[a-z0-9]+", f"{rec.data['key']} {rec.data.get('name', '')}".lower()))
    for i, alias in enumerate(rec.data.get("aliases") or []):
        if isinstance(alias, str) and alias in common_words() and alias not in own:
            findings.append(Finding(rec.file, rec.line("aliases", i), "TP5",
                                    f"alias {alias!r} is a common word and no word of the name of the publisher; "
                                    "a person judges whether it is a name of the party (TAX-96)", "signal"))


def check_parent(rec: Record, family: "parents.Parents", publishers: set, findings: list) -> None:
    """TE1: the parent of a publisher is a publisher in TAXNMY, and no publisher comes back to itself
    through its parents. What the schema cannot see, the lint checks."""
    key, parent = rec.data["key"], parents.parent_of(rec.data)
    if parent is None:
        return
    if parent not in publishers:
        findings.append(Finding(rec.file, rec.line("parent", "key"), "TE1",
                                f"parent {parent!r} has no file publishers/{parent}.yaml; a parent is a publisher in TAXNMY"))
        return
    ring = family.cycle(key)
    if ring:
        findings.append(Finding(rec.file, rec.line("parent", "key"), "TE1",
                                f"parent {parent!r} makes a cycle: {' -> '.join(ring + [key])}; "
                                "a publisher does not come back to itself through its parents"))


def check_second_source(rec: Record, findings: list) -> None:
    """TE1: a product's second source is another page than its source; the two are equal in rank."""
    second = rec.data.get("second_source")
    if second is not None and second.rstrip("/") == rec.data["source"].rstrip("/"):
        findings.append(Finding(rec.file, rec.line("second_source"), "TE1",
                                f"second_source {second} is the page of `source`; a second source is another page"))


def publisher_domains(publisher: dict) -> set:
    """The domains TAXNMY holds as the publisher's own: of its `source` and its sources for machines."""
    urls = [publisher.get("source")]
    urls += [e.get("url") for e in publisher.get("machine_sources") or [] if isinstance(e, dict)]
    return {o for u in urls if isinstance(u, str) and (o := guard.owner(u))}


def check_regions(rec: Record, publishers: dict, findings: list) -> None:
    """TE1 (TAX-80): the source of a region is a page of the publisher itself, on a domain TAXNMY holds
    as its own (or as that of the brand the product carries). Two regions do not carry one name.
    Whether the page says the region gets updates of its own is for the referee (TE1)."""
    regions = rec.data["versions"].get("regions") or []
    owners = [rec.data["publisher"]] + ([rec.data["brand"]] if rec.data.get("brand") else [])
    own = set().union(*(publisher_domains(publishers.get(o) or {}) for o in owners))
    seen: dict = {}
    for i, region in enumerate(regions):
        name, url = region["name"], region["source"]
        if name.casefold() in seen:
            findings.append(Finding(rec.file, rec.line("versions", "regions", i, "name"), "TE1",
                                    f"versions/regions/{i}: region {name!r} stands twice (also region {seen[name.casefold()]})"))
        seen.setdefault(name.casefold(), i)
        if not own:
            findings.append(Finding(rec.file, rec.line("versions", "regions", i, "source"), "TE1",
                                    f"versions/regions/{i}: TAXNMY holds no domain of the publisher {rec.data['publisher']!r}: "
                                    "its source is a page of many owners. A region needs a page of the publisher itself "
                                    "(TAX-80); propose the publisher's own source first"))
        elif guard.owner(url) not in own:
            findings.append(Finding(rec.file, rec.line("versions", "regions", i, "source"), "TE1",
                                    f"versions/regions/{i}: {url} is not on a domain of the publisher "
                                    f"({', '.join(sorted(own))}); the source of a region is a page of the publisher "
                                    "itself (TAX-80)"))


def check_own_key(rec: Record, findings: list) -> None:
    """TK3 (TAX-102): the key of a product is no alias of that product or of one of its models; a lookup of the key
    finds the product, not a model."""
    key = rec.data.get("key")
    for i, alias in enumerate(rec.data.get("aliases") or []):
        if alias == key:
            findings.append(Finding(rec.file, rec.line("aliases", i), "TK3",
                                    f"alias {alias!r} is the key of this product; a key is no alias of itself"))
    for i, model in enumerate(rec.data.get("models") or []):
        for j, alias in enumerate(model.get("aliases") or []):
            if alias == key:
                findings.append(Finding(rec.file, rec.line("models", i, "aliases", j), "TK3",
                                        f"models/{i}: alias {alias!r} of model {model['name']!r} is the key of the "
                                        "product; the key stands for the product, not for one of its models"))


def check_models(rec: Record, findings: list) -> None:
    """TP3 (TAX-102): the models of a product. Two models do not have one address (it follows from their names); a
    model of software or of an operating system names its own source; an earlier key of a model stands also in
    the aliases of the product, so that every lookup and every fill round finds the product; one alias points to
    one model. A model without its own versions source is refused by the schema."""
    data = rec.data
    own = set(data.get("aliases") or [])
    parts: dict = {}
    pointed: dict = {}
    for i, model in enumerate(data.get("models") or []):
        name = model["name"]
        try:
            mpart = models.model_part(data["key"], name)
        except keyrule.KeyRuleError as exc:
            _s2(rec, findings, ("models", i, "name"), [f"models/{i}: name {name!r}: {exc}"])
            continue
        problems = keyrule.part_problems(mpart, "model part")
        _s2(rec, findings, ("models", i, "name"), [f"models/{i}: {p}" for p in problems])
        if mpart in parts:
            findings.append(Finding(rec.file, rec.line("models", i, "name"), "TP3",
                                    f"models/{i}: name {name!r} gives the same address as the name of model {parts[mpart]} "
                                    f"({models.address(data['key'], name)}); two models of one product do not have one address"))
        parts.setdefault(mpart, i)
        if data["kind"] in ("software", "operating-system") and not model.get("source"):
            findings.append(Finding(rec.file, rec.line("models", i), "TE1",
                                    f"models/{i}: model {name!r} of {data['kind']} has no `source`; a model of software or "
                                    "of an operating system names the page where its name can be read"))
        for j, alias in enumerate(model.get("aliases") or []):
            _s2(rec, findings, ("models", i, "aliases", j), keyrule.key_problems(alias))
            if alias not in own:
                findings.append(Finding(rec.file, rec.line("models", i, "aliases", j), "TK3",
                                        f"models/{i}: alias {alias!r} of model {name!r} is no alias of the product; an "
                                        "earlier key of a model stands also in the product's `aliases`, or a lookup "
                                        "of it does not find the product"))
            if alias in pointed:
                findings.append(Finding(rec.file, rec.line("models", i, "aliases", j), "TK3",
                                        f"models/{i}: alias {alias!r} also points to model {pointed[alias]!r}; an alias "
                                        "points to one model"))
            pointed.setdefault(alias, name)
    check_model_codes(rec, findings)


MAX_PART_NAME = 130  # the key part of the name of a part: a name of a program library is longer than MAX_PART


def _part_key(key: str, name: str) -> str:
    """The name of a part as a key (`models.part_key`), or '' when it gives none."""
    try:
        return models.part_key(key, name)
    except keyrule.KeyRuleError:
        return ""


def check_parts(rec: Record, findings: list) -> None:
    """The parts of one product: a name that gives a key part of at most MAX_PART_NAME characters, and no two parts
    with one name (compared as a key, so without the brand in front: "SAP Kernel" of sap is "Kernel"). An earlier key of a part has the form of a key."""
    seen: dict = {}
    for i, piece in enumerate(rec.data.get("parts") or []):
        name = piece["name"]
        try:
            ppart = models.part_key(rec.data["key"], name).partition("/")[2]
        except keyrule.KeyRuleError as exc:
            _s2(rec, findings, ("parts", i, "name"), [f"parts/{i}: name {name!r}: {exc}"])
            continue
        if len(ppart) > MAX_PART_NAME:
            _s2(rec, findings, ("parts", i, "name"), [f"parts/{i}: the name of the part is {len(ppart)} characters as a key "
                                                      f"part ({ppart!r}); the maximum is {MAX_PART_NAME}"])
        own = _part_key(rec.data["key"], name)
        if own in seen:
            findings.append(Finding(rec.file, rec.line("parts", i, "name"), "TK3",
                                    f"parts/{i}: name {name!r} gives the same key as the name of part {seen[own]} "
                                    f"({own}); two parts of one product do not carry one name"))
        seen.setdefault(own, i)
        for j, alias in enumerate(piece.get("aliases") or []):
            _s2(rec, findings, ("parts", i, "aliases", j), keyrule.key_problems(alias))


def check_part_keys(products: list, findings: list, wanted) -> None:
    """TK3: a part is no product and no alias. Its name as a key, and every earlier key of it, is no key and no alias of
    a product; and an earlier key stands at one part and is not the name of another. The same part (one name as a key) may stand at more products,
    also with the same earlier key. Every record is compared; a finding is made on each side that `wanted` holds."""
    holders = [rec for rec in products if rec.data.get("parts")]
    if not holders:
        return
    at: dict[str, list] = {}  # the name of a part as a key, or an earlier key of it -> where it stands
    for rec in holders:
        for i, piece in enumerate(rec.data["parts"]):
            own = _part_key(rec.data["key"], piece["name"])
            if own:
                at.setdefault(own, []).append((rec, ("parts", i, "name"), f"the name {piece['name']!r} of a part, as a key", own))
            for j, alias in enumerate(piece.get("aliases") or []):
                at.setdefault(alias, []).append((rec, ("parts", i, "aliases", j), "an earlier key of a part", own or f"{rec.file} {i}"))
    for rec in products:
        for value, path, what in [(rec.data["key"], ("key",), "key"),
                                  *((a, ("aliases", i), "alias") for i, a in enumerate(rec.data.get("aliases") or []))]:
            for other, opath, owhat, _ in at.get(value, ()):
                if wanted(other):
                    findings.append(Finding(other.file, other.line(*opath), "TK3",
                                            f"{owhat} ({value!r}) is the {what} of {rec.file}; a part is no product and no alias"))
                if wanted(rec) and rec is not other:
                    findings.append(Finding(rec.file, rec.line(*path), "TK3",
                                            f"{what} {value!r} is {owhat}, in {other.file}; a part is no product and no alias"))
    for value, places in at.items():
        for rec, path, what, own in places:  # two names that give one key are one part, so one of two others is an earlier key
            others = sorted({f"{owhat}, in {r.file} ({r.data['parts'][p[1]]['name']})" for r, p, owhat, o in places if o != own})
            if others and wanted(rec):
                findings.append(Finding(rec.file, rec.line(*path), "TK3",
                                        f"{'/'.join(map(str, path))}: {value!r}, {what}, is also {'; '.join(others)}; "
                                        "an earlier key stands at one part and is not the name of another"))


def check_product_parents(products: list, findings: list) -> None:
    """TE1: the parent of a product is a product in TAXNMY, by its key, and no product comes back to itself through its
    parents. Checked on every product, whatever files changed: a parent that is taken out or becomes an alias breaks
    a file that the change does not touch."""
    bonds = {rec.data["key"]: p for rec in products if (p := parents.parent_of(rec.data))}
    if not bonds:
        return
    keys = {rec.data["key"] for rec in products}
    leads: dict = {}  # an alias, or a key of a part -> the product it leads to
    for rec in products:
        for alias in models.other_keys(rec.data):
            leads.setdefault(alias, rec.data["key"])
    family = parents.Parents(bonds)
    for rec in products:
        key, parent = rec.data["key"], parents.parent_of(rec.data)
        if parent is None:
            continue
        if parent not in keys:
            what = (f"is an alias, or a part of a product; the key of that product is {leads[parent]!r}" if parent in leads
                    else f"has no file products/{parent}.yaml; a parent is a product in TAXNMY")
            findings.append(Finding(rec.file, rec.line("parent", "key"), "TE1", f"parent {parent!r} {what}"))
            continue
        ring = family.cycle(key)
        if ring:
            findings.append(Finding(rec.file, rec.line("parent", "key"), "TE1",
                                    f"parent {parent!r} makes a cycle: {' -> '.join(ring + [key])}; "
                                    "a product does not come back to itself through its parents"))


def check_alias_sources(rec: Record, findings: list) -> None:
    """TE1: a page per alias stands where the alias does: at the model whose alias it is, else at the product. No alias
    stands twice with one page."""
    of_model = {a: m["name"] for m in rec.data.get("models") or [] for a in m.get("aliases") or []}
    places = [((), "the product", rec.data)]
    places += [(("models", j), f"model {m['name']!r}", m) for j, m in enumerate(rec.data.get("models") or [])]
    for at, who, holder in places:
        seen = set()
        for i, entry in enumerate(holder.get("alias_sources") or []):
            alias, path = entry["alias"], (*at, "alias_sources", i)
            where = "/".join(map(str, path))
            if alias not in (holder.get("aliases") or []):
                findings.append(Finding(rec.file, rec.line(*path), "TE1",
                                        f"{where}: {alias!r} is no alias of {who}; a page of an alias stands where the alias stands"))
            elif not at and alias in of_model:
                findings.append(Finding(rec.file, rec.line(*path), "TE1",
                                        f"{where}: {alias!r} is an alias of model {of_model[alias]!r}; its page stands in the "
                                        "`alias_sources` of that model"))
            pair = (alias, entry["source"].rstrip("/"))
            if pair in seen:
                findings.append(Finding(rec.file, rec.line(*path), "TE1",
                                        f"{where}: {alias!r} stands twice with the page {entry['source']}"))
            seen.add(pair)


def check_model_publishers(rec: Record, publishers: set, findings: list) -> None:
    """TP5: a model carries a publisher of its own only where that is another than the publisher of the product; it has a
    file in publishers/ (TE1)."""
    for i, model in enumerate(rec.data.get("models") or []):
        publisher = model.get("publisher")
        if publisher is None:
            continue
        if publisher == rec.data["publisher"]:
            findings.append(Finding(rec.file, rec.line("models", i, "publisher"), "TP5",
                                    f"models/{i}: publisher {publisher!r} is the publisher of the product; a model carries one "
                                    "only where it is another"))
        elif publisher not in publishers:
            findings.append(Finding(rec.file, rec.line("models", i, "publisher"), "TE1",
                                    f"models/{i}: publisher {publisher!r} has no file publishers/{publisher}.yaml"))


def _code(ident: dict) -> tuple | None:
    """(field, normalized value) of an identifier, as TK4 compares them, or None."""
    for field, norm in CODE_FIELDS:
        if field in ident:
            return field, norm(ident[field])
    return None


def check_model_codes(rec: Record, findings: list) -> None:
    """TK4 (TAX-102): within one product a code stands once, at the product or at one model. A code at the
    product and at a model, at two models, or twice at one place, is refused: a code of the whole product stands
    at the product."""
    seen: dict = {}
    places = [(("identifiers",), "the product", rec.data)]
    places += [(("models", j, "identifiers"), f"model {m['name']!r}", m) for j, m in enumerate(rec.data.get("models") or [])]
    for at, who, holder in places:
        for i, ident in enumerate(holder.get("identifiers") or []):
            code = _code(ident) if isinstance(ident, dict) else None
            if code is None:
                continue
            if code in seen:
                where = "twice at " + who if seen[code] == who else f"of {who} also stands at {seen[code]}"
                findings.append(Finding(rec.file, rec.line(*at, i), "TK4",
                                        f"{code[0]} {code[1]!r} {where}; within one product a "
                                        "code stands once: at the product when it is a code of the whole product, else at "
                                        "the one model it names"))
            seen.setdefault(code, who)


def check_product(rec: Record, publishers: set, findings: list) -> None:
    key, name, publisher = rec.data["key"], rec.data["name"], rec.data["publisher"]
    check_trademark(rec, findings)
    if rec.data["versions"].get("assumed") and rec.data["kind"] != "device":
        findings.append(Finding(rec.file, rec.line("versions", "assumed"), "TP1",
                                f"kind {rec.data['kind']!r}: only a device can carry the note that its updates are "
                                "assumed (rule 6 of the fill, TAX-74)"))
    problems = keyrule.key_problems(key)
    if "@" in key:
        problems.append(f"key {key!r} must not hold a version")
    _s2(rec, findings, ("key",), problems)
    if publisher not in publishers:
        findings.append(Finding(rec.file, rec.line("publisher"), "TE1", f"publisher {publisher!r} has no file publishers/{publisher}.yaml"))
    brand = rec.data.get("brand")  # TK2 (TAX-81): the brand is the publisher, unless the product carries another brand
    if brand is not None and brand not in publishers:
        findings.append(Finding(rec.file, rec.line("brand"), "TE1", f"brand {brand!r} has no file publishers/{brand}.yaml"))
    if brand == publisher:
        _s2(rec, findings, ("brand",), [f"brand {brand!r} is the publisher; `brand` is recorded only where it is another name than the publisher's"])
    if problems:
        return
    pub_part, prod_part = key.split("/")
    if pub_part != (brand or publisher):
        what = f"the brand {brand!r}" if brand else f"the publisher {publisher!r}"
        _s2(rec, findings, ("key",), [f"key {key!r} does not start with {what}"])
    try:
        expected = keyrule.product_part(name, pub_part)
    except keyrule.KeyRuleError as exc:
        _s2(rec, findings, ("name",), [f"name {name!r}: {exc}"])
    else:
        if prod_part != expected and keyrule.without_publisher(prod_part, pub_part) != prod_part:
            _s2(rec, findings, ("key",), [f"key {key!r} starts with its publisher {pub_part!r}; expected {pub_part}/{expected}, with {key!r} as an alias (TAX-54)"])
        elif prod_part != expected:
            _s2(rec, findings, ("key",), [f"key {key!r} does not follow the writing rule for name {name!r}; expected {pub_part}/{expected}"])
    if rec.file != f"products/{key}.yaml":
        _s2(rec, findings, ("key",), [f"key {key!r} does not match the file name; expected products/{key}.yaml"])
    for i, alias in enumerate(rec.data.get("aliases", [])):
        _s2(rec, findings, ("aliases", i), keyrule.key_problems(alias))


def _norm_purl(purl: str) -> str:
    for sep in "#?@":
        purl = purl.split(sep, 1)[0]
    return purl.rstrip("/").lower()


def _norm_cpe(cpe: str) -> str:
    fields = cpe.lower().split(":")
    return ":".join(fields[3:5])  # vendor:product


def _norm_gtin(gtin: str) -> str:
    return gtin.zfill(14)


def _norm_cve(name) -> str:
    """The name of vendor and product of a CVE record (TAX-95), compared without case."""
    if not isinstance(name, dict):
        return str(name)
    return f"{str(name.get('vendor', '')).casefold()}: {str(name.get('product', '')).casefold()}"


# The codes TK4 compares, each with the form in which two codes count as the same.
CODE_FIELDS = (("purl", _norm_purl), ("cpe", _norm_cpe), ("gtin", _norm_gtin), ("winget", str.lower), ("homebrew", str.lower),
               ("lvfs", str.lower), ("endoflife", str), ("ordernumber", str.upper), ("matter", str.upper), ("cve", _norm_cve))


def check_unique(records: list, kind: str, findings: list, report: set | None = None) -> None:
    """TK3: no match on key or alias. TK4: the same identifier on another product is a signal. Every record is compared;
    findings are made only for the files in `report` (None: all files)."""
    if report is not None:
        kept: list = []
        check_unique_all(records, kind, kept, lambda rec: rec.file in report)
        findings += kept
        return
    check_unique_all(records, kind, findings, lambda rec: True)


def check_unique_all(records: list, kind: str, findings: list, wanted) -> None:
    names: dict[str, list] = {}
    for rec in records:
        names.setdefault(rec.data["key"], []).append((rec, ("key",), "key"))
        for i, alias in enumerate(rec.data.get("aliases", [])):
            names.setdefault(alias, []).append((rec, ("aliases", i), "alias"))
    for value, hits in sorted(names.items()):
        if len({h[0].file for h in hits}) < 2:
            continue
        for rec, path, what in hits:
            if not wanted(rec):
                continue
            others = sorted({h[0].file for h in hits if h[0].file != rec.file})
            findings.append(Finding(rec.file, rec.line(*path), "TK3", f"{what} {value!r} is already used as key or alias by {', '.join(others)}"))

    if kind != "product":
        return

    # Same words in another order, within one publisher: a signal for TP3.
    # Words are the parts between the dashes of the product part of a key.
    orders: dict[tuple, dict] = {}
    for value, hits in names.items():
        if value.count("/") != 1:
            continue
        publisher, product = value.split("/")
        orders.setdefault((publisher, tuple(sorted(product.split("-")))), {})[value] = hits
    for group in orders.values():
        if len(group) < 2:
            continue
        for value, hits in sorted(group.items()):
            for rec, path, what in hits:
                if not wanted(rec):
                    continue
                others = sorted(
                    f"{other!r} ({h[0].file})"
                    for other, other_hits in group.items() if other != value
                    for h in other_hits if h[0].file != rec.file
                )
                if others:
                    findings.append(Finding(
                        rec.file, rec.line(*path), "TK3",
                        f"{what} {value!r} has the same words as {', '.join(others)} in another order; "
                        "the referee checks with TP3 whether this is a product of its own", "signal"))

    # The same product part under two publishers, for what is no device: a signal for TK3 (TAX-97).
    # Devices are left out: the same model name at two makers is mostly two devices.
    parts: dict[str, list] = {}
    for rec in records:
        if rec.data.get("kind") != "device" and rec.data["key"].count("/") == 1:
            parts.setdefault(rec.data["key"].split("/")[1], []).append(rec)
    for part, recs in sorted(parts.items()):
        if len({r.data["key"].split("/")[0] for r in recs}) < 2:
            continue
        for rec in recs:
            if wanted(rec):
                others = ", ".join(sorted(r.data["key"] for r in recs if r is not rec))
                findings.append(Finding(rec.file, rec.line("key"), "TK3",
                                        f"the name {part!r} is also a product of another publisher: {others}; "
                                        "the referee checks with TP3 whether this is one product", "signal"))

    codes: dict[tuple, list] = {}
    for rec in records:
        # The identifiers of the product and of its models (TK4, TAX-102).
        places = [((), rec.data)] + [(("models", j), m) for j, m in enumerate(rec.data.get("models") or [])]
        for at, holder in places:
            for i, ident in enumerate(holder.get("identifiers") or []):
                for field, norm in CODE_FIELDS:
                    if field in ident:
                        codes.setdefault((field, norm(ident[field])), []).append((rec, at + ("identifiers", i, field)))
    for (field, value), hits in sorted(codes.items()):
        if len({h[0].file for h in hits}) < 2:
            continue
        # TK4: an identifier is a property of a product, with a source of its own. The same identifier
        # on another product is a signal for the referee, never a duplicate by itself (TAX-46).
        for rec, path in hits:
            if not wanted(rec):
                continue
            others = ", ".join(sorted({h[0].file for h in hits if h[0].file != rec.file}))
            findings.append(Finding(rec.file, rec.line(*path), "TK4", f"{field} {value!r} also appears in {others}; the referee checks with TP3 whether this is a product of its own", "signal"))


def check_lookalikes(publishers: list, products: list, findings: list, report: set | None = None) -> None:
    """TV3: a key or a domain one or two characters from an existing one, or the same once characters
    that look alike are read as one (tools/guard.py). A signal: the gate holds the proposal for a
    person. Compared with the files outside `report` (None: with every other file)."""
    def existing(files: set, rec) -> bool:
        return bool(files - {rec.file}) if report is None else bool(files - report)

    def wanted(rec) -> bool:
        return report is None or rec.file in report

    def finder(values, questions: int):
        """The lookalikes among `values` of one value: with an index when there are many questions,
        without one when building it would cost more than it saves (a small pull request)."""
        if questions < 25:
            return lambda value: guard.lookalikes(value, values)
        return guard.Index(values).lookalikes

    def note(rec, path, what, value, hits, values):
        for old, why in hits:
            where = ", ".join(sorted(values[old])[:3])
            findings.append(Finding(rec.file, rec.line(*path), "TV3",
                                    f"{what} {value!r} looks like {old!r} ({where}): {why}; a person decides", "signal"))

    keys: dict[str, set] = {}
    for rec in publishers:
        for v in [rec.data["key"], *rec.data.get("aliases", [])]:
            keys.setdefault(v, set()).add(rec.file)
    like = finder(keys, sum(map(wanted, publishers)))
    for rec in publishers:
        if wanted(rec):
            key = rec.data["key"]
            note(rec, ("key",), "publisher", key,
                 [(old, why) for old, why in like(key) if existing(keys[old], rec)], keys)

    parts: dict[str, dict[str, set]] = {}
    for rec in products:
        for v in [rec.data["key"], *rec.data.get("aliases", [])]:
            if v.count("/") == 1:
                pub, part = v.split("/")
                parts.setdefault(pub, {}).setdefault(part, set()).add(rec.file)
    asked: dict[str, list] = {}  # publisher -> its products to report on
    for rec in products:
        if wanted(rec) and rec.data["key"].count("/") == 1:
            asked.setdefault(rec.data["key"].split("/")[0], []).append(rec)
    for pub, recs in asked.items():  # one publisher at a time: its index is dropped after it
        same = parts[pub]
        like = finder(same, len(recs))
        named = {f"{pub}/{v}": f for v, f in same.items()}
        for rec in recs:
            hits = like(rec.data["key"].split("/")[1])
            note(rec, ("key",), "product", rec.data["key"],
                 [(f"{pub}/{old}", why) for old, why in hits if existing(same[old], rec)], named)

    owners: dict[str, set] = {}
    mine: dict[str, set] = {}
    for rec in publishers + products:
        mine[rec.file] = {o for o in map(guard.owner, guard.urls_in(rec.data)) if o}
        for o in mine[rec.file]:
            owners.setdefault(o, set()).add(rec.file)
    # A domain is new when no other file uses it (outside the pull request, with `report`).
    known = set(owners) if report is None else {o for o, f in owners.items() if f - report}
    new = [(rec, o) for rec in publishers + products if wanted(rec) for o in sorted(mine[rec.file])
           if ((owners[o] == {rec.file}) if report is None else (o not in known))]
    like = finder(known, len(new))
    for rec, o in new:
        note(rec, ("source",), "domain", o, [(old, why) for old, why in like(o) if existing(owners[old], rec)], owners)


def validators_for(schema_dir: Path) -> dict:
    return {
        kind: jsonschema.Draft202012Validator(json.loads((schema_dir / f"{kind}.schema.json").read_text(encoding="utf-8")))
        for kind in ("product", "publisher")
    }


def kind_of(rel: str) -> str | None:
    if rel.startswith("publishers/"):
        return "publisher"
    if rel.startswith("products/"):
        return "product"
    return None


class Dataset:
    """Every file of a data root, read once. `check` then lints chosen files against all the others,
    with files added, changed or taken out (`overrides`) without touching the disk. This is what lets
    a pull request with thousands of files, and a harness with many cases, lint the dataset once."""

    def __init__(self, root: Path, schema_dir: Path | None = None, detailed: set | None = None):
        """`detailed`: the files whose findings may be reported, read with line numbers (None: all)."""
        self.root = root.resolve()
        self.validators = validators_for(schema_dir or (self.root / "schema"))
        self.texts: dict[str, str] = {}
        self.records: dict[str, Record] = {}  # the files that pass the schema
        self.own: dict[str, list] = {}  # findings of reading a file and of the schema, per file
        for part in ("publishers", "products"):
            for path in sorted((self.root / part).glob("**/*")):
                if path.is_file():
                    rel = path.relative_to(self.root).as_posix()
                    self.texts[rel] = path.read_text(encoding="utf-8")
                    self._read(rel, self.texts[rel], detailed is None or rel in detailed, self.records, self.own)

    def _read(self, rel: str, text: str, lines: bool, records: dict, own: dict) -> None:
        found: list = []
        rec = parse(rel, text, found, lines)
        if rec and check_schema(rec, self.validators[kind_of(rel)], found):
            records[rel] = rec
        own[rel] = found

    def files(self, part: str, overrides: dict | None = None) -> list[str]:
        """The files under products/ or publishers/, with the overrides applied."""
        overrides = overrides or {}
        out = {rel for rel in self.texts if rel.startswith(part + "/") and rel not in overrides}
        out |= {rel for rel, text in overrides.items() if text is not None and rel.startswith(part + "/")}
        return sorted(out)

    def text(self, rel: str, overrides: dict | None = None) -> str | None:
        overrides = overrides or {}
        return overrides[rel] if rel in overrides else self.texts.get(rel)

    def check(self, report: set | None = None, overrides: dict | None = None, before: dict | None = None) -> list[Finding]:
        """The findings on the files in `report` (None: all files) and on the parent of any product, against the whole dataset with
        `overrides` (path -> text, or None to take a file out) applied. `before`: per product file its name
        before the change (None: a new file); without it, the name of a file that `overrides` changes is the
        name on disk, and every other file in `report` counts as new (rule 8 of the fill, TAX-101)."""
        overrides = overrides or {}
        before = dict(before or {})
        for rel in overrides:
            if rel not in before and kind_of(rel) == "product":
                before[rel] = self.records[rel].data.get("name") if rel in self.records else None
        records, own = dict(self.records), dict(self.own)
        for rel in overrides:
            records.pop(rel, None)
            own.pop(rel, None)
        for rel, text in overrides.items():
            if text is not None and kind_of(rel):
                self._read(rel, text, True, records, own)
        wanted = (lambda rel: True) if report is None else (lambda rel: rel in report)  # noqa: E731
        findings = [f for rel, found in own.items() if wanted(rel) for f in found]
        publishers = [rec for rel, rec in sorted(records.items()) if kind_of(rel) == "publisher"]
        products = [rec for rel, rec in sorted(records.items()) if kind_of(rel) == "product"]
        known = {rec.data["key"] for rec in publishers}
        by_key = {rec.data["key"]: rec.data for rec in publishers}
        heads: dict[str, set] = {}  # publisher -> the first parts of the winget ids of its products
        if report is not None:
            for rec in products:
                for ident in rec.data.get("identifiers", []):
                    if "winget" in ident:
                        heads.setdefault(rec.data["publisher"], set()).add(str(ident["winget"]).split(".")[0])
        family = parents.Parents({k: p for k, d in by_key.items() if (p := parents.parent_of(d))})
        for rec in publishers:
            if wanted(rec.file):
                check_publisher(rec, findings)
                check_parent(rec, family, known, findings)
                check_addresses(rec, findings)
                check_alias_word(rec, findings)
                if report is not None:  # a new or changed publisher; the dataset as a whole has been judged (TAX-72)
                    check_publisher_name(rec, heads.get(rec.data["key"], set()), findings)
        for rec in products:
            if wanted(rec.file):
                check_product(rec, known, findings)
                check_pattern(rec, findings)
                check_second_source(rec, findings)
                check_addresses(rec, findings)
                check_own_key(rec, findings)
                check_parts(rec, findings)
                check_alias_sources(rec, findings)
                if rec.data.get("models"):
                    check_models(rec, findings)
                    check_model_publishers(rec, known, findings)
                if report is not None:  # a new or changed product; the dataset as a whole has been judged (TAX-98)
                    check_variant(rec, findings)
                    if before.get(rec.file) != rec.data["name"]:  # a new name, or a name that changed
                        check_brand_name(rec, findings)
                if rec.data["versions"].get("regions"):
                    check_regions(rec, by_key, findings)
        check_unique(publishers, "publisher", findings, report)
        check_unique(products, "product", findings, report)
        check_part_keys(products, findings, lambda rec: wanted(rec.file))
        check_product_parents(products, findings)
        check_lookalikes(publishers, products, findings, report)
        return sorted(findings, key=lambda f: (f.file, f.line, f.rule, f.message))


def lint(root: Path, schema_dir: Path | None = None, changed: set | None = None,
         before: dict | None = None) -> list[Finding]:
    """The findings of the dataset in root. With `changed`, only those on the changed files; `before` gives
    the name of a changed product before the change (see Dataset.check)."""
    return Dataset(root, schema_dir, changed).check(changed, before=before)


def names_before(base: str, root: Path, changed: set) -> dict:
    """Per changed product file its name at the git revision `base`, or None when the file is new there."""
    import subprocess
    out = {}
    for rel in sorted(r for r in changed if kind_of(r) == "product"):
        shown = subprocess.run(["git", "-C", str(root), "show", f"{base}:{rel}"], capture_output=True, text=True)
        try:
            out[rel] = (yaml.safe_load(shown.stdout) or {}).get("name") if shown.returncode == 0 else None
        except yaml.YAMLError:
            out[rel] = None
    return out


def read_changed(source: str, root: Path) -> set:
    """The changed data files from a list of paths, relative to the root of the data."""
    text = sys.stdin.read() if source == "-" else Path(source).read_text(encoding="utf-8")
    return {line.strip() for line in text.splitlines()
            if line.strip().startswith(("products/", "publishers/")) and (root / line.strip()).is_file()}


def lookalike_pairs(findings: list) -> int:
    """How many pairs of names look alike (TV3), each pair once. A count for the referee, without a
    limit: the data may hold many (TAX-56)."""
    pairs = set()
    for f in findings:
        m = re.match(r"\w+ '(.+?)' looks like '(.+?)'", f.message) if f.rule == "TV3" else None
        if m:
            pairs.add(frozenset(m.groups()))
    return len(pairs)


def main(argv: list[str]) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("root", nargs="?", default=str(REPO))
    p.add_argument("--changed", help="a file listing the changed paths, one per line (- for stdin)")
    p.add_argument("--base", help="with --changed: the git revision the change starts from; a product name that is "
                                  "the same there is no new name (rule 8 of the fill)")
    args = p.parse_args(argv[1:])
    root = Path(args.root)
    schema_dir = root / "schema" if (root / "schema").is_dir() else REPO / "schema"
    changed = read_changed(args.changed, root) if args.changed else None
    before = names_before(args.base, root, changed) if args.base and changed is not None else None
    findings = lint(root, schema_dir, changed, before)
    annotate = os.environ.get("GITHUB_ACTIONS") == "true"
    for f in findings:
        print(f)
        if annotate:
            level = "error" if f.level == "error" else "warning"
            print(f"::{level} file={f.file},line={f.line},title={f.rule}::{f.message}")
    errors = sum(f.level == "error" for f in findings)
    signals = len(findings) - errors
    files = sum(1 for d in ("products", "publishers") for p in (root / d).glob("**/*") if p.is_file())
    if changed is None:
        print(f"{files} files checked: {errors} errors, {signals} signals")
    else:
        print(f"{len(changed)} changed files checked against {files}: {errors} errors, {signals} signals")
    print(f"pairs of names that look alike (TV3): {lookalike_pairs(findings)}, a count without a limit")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
