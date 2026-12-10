"""The writing rule of a TAXNMY key: brand/product@version. The brand is the publisher, unless the
product carries another brand (TK2); the steps call the first part the publisher part.

1. Accented letters become plain letters, and everything becomes lower case.
2. "+" becomes "plus", "#" becomes "sharp", "&" becomes "and", "@" becomes "at".
3. Every other character becomes "-"; runs of dashes become one, and dashes
   at the start or end are dropped.
4. Publisher only: a legal form at the end is dropped, before step 2.
5. Version only: spaces become "-"; ".", "+" and "_" stay; step 2 does not apply.
6. Product only: when the product part starts with the whole publisher part, those words are dropped
   (TAX-54: "adobe/adobe-acrobat" becomes "adobe/acrobat"). When nothing is left, the part stays as it
   is ("dapr/dapr"). The long form can be an alias of the product.

A trademark sign (™, ®, or spelled out as "(TM)" or "(R)") is no part of a name (TAX-86). Before step 1
it becomes a space, so step 3 makes it a dash: "Thunderbolt™ Share" becomes "thunderbolt-share", not
"thunderbolttm-share", and "PSS®E" stays "pss-e".

Only the Latin script is accepted. The rule holds no knowledge of brands or
products (TG4): the only list is one of legal forms.
"""

from __future__ import annotations

import re
import unicodedata

MAX_PART = 64

# Latin letters that Unicode does not decompose into a plain letter.
_LATIN_EXTRA = str.maketrans({
    "ß": "ss", "ẞ": "SS", "æ": "ae", "Æ": "AE", "œ": "oe", "Œ": "OE",
    "ø": "o", "Ø": "O", "ł": "l", "Ł": "L", "đ": "d", "Đ": "D",
    "ð": "d", "Ð": "D", "þ": "th", "Þ": "TH", "ı": "i",
})

_WORDS = {"+": " plus ", "#": " sharp ", "&": " and ", "@": " at "}

# Legal forms, written in lower case without accents. Dots are optional.
_LEGAL_FORMS = [
    "inc", "incorporated", "corp", "corporation", "co", "company",
    "ltd", "limited", "llc", "l l c", "plc", "lp", "llp", "l p",
    "gmbh", "ag", "kg", "kgaa", "ohg", "ug", "e v", "se",
    "sa", "s a", "sas", "s a s", "sarl", "s a r l", "srl", "s r l",
    "spa", "s p a", "sl", "s l", "ltda", "s r o", "a s", "kft", "zrt",
    "bv", "b v", "nv", "n v", "vof", "cv", "c v",
    "oy", "oyj", "ab", "as", "a/s", "aps", "asa",
    "kk", "k k", "pty", "pte", "pvt", "bhd", "sdn",
    "& co", "& cie", "and co", "und co",
    # TAX-88: forms the list missed.
    "d.o.o", "sp. z o.o", "fzco", "ug (haftungsbeschrankt)", "ug (haftungsbeschränkt)",
    "co ltd", "co, ltd", "co limited", "co, limited",
]

# TAX-88: "Company" and "Co." are words of a name, not a legal form such as Inc., Ltd or GmbH. The name keeps
# them ("Oxide Computer Company"); the key still drops them, so no key changes. A compound form that holds
# them ("Co., Ltd.", "& Co.") stays a legal form, also in the name.
_NAME_WORDS = {"co", "company"}


def _form_regex(form: str) -> str:
    """A dot in the form is required ("d.o.o", so that "Scooby Doo" keeps its name); elsewhere dots are optional."""
    parts = []
    for i, ch in enumerate(form):
        if ch == " ":
            parts.append(r"[\s.]*")
        elif ch == "&":
            parts.append(r"&\s*")
        elif ch == ".":
            parts.append(r"\.\s*")
        elif form[i + 1:i + 2] == ".":
            parts.append(re.escape(ch))
        else:
            parts.append(re.escape(ch) + r"\.?")
    return "".join(parts)


def _at_end(forms: list[str]) -> str:
    return r"[\s,]+(?:" + "|".join(_form_regex(f) for f in sorted(forms, key=len, reverse=True)) + r")\.?[\s,.]*$"


_LEGAL_FORM_AT_END = re.compile(_at_end(_LEGAL_FORMS))
_LEGAL_FORM_IN_NAME_AT_END = re.compile(_at_end([f for f in _LEGAL_FORMS if f not in _NAME_WORDS]), re.I)


# TAX-86: a trademark sign is no part of a name, written as a sign or spelled out. Without it, NFKD would
# turn "™" into the letters "TM".
TRADEMARK = re.compile(r"[™®]|\((?:TM|R)\)", re.I)


def trademark_signs(name: str) -> list[str]:
    """The trademark signs in a name, as written (TAX-86)."""
    return TRADEMARK.findall(name)


def without_trademark(name: str) -> str:
    """The name without its trademark signs (TAX-86): "Intel® oneAPI Toolkit" becomes "Intel oneAPI Toolkit".
    A sign between two letters or digits becomes a space, as the writing rule reads it: "PSS®E" becomes "PSS E"."""
    if not TRADEMARK.search(name):
        return name
    text = TRADEMARK.sub(lambda m: " " if _between_words(m) else "", name)
    return re.sub(r"\s{2,}", " ", text).strip()


def _between_words(match: re.Match) -> bool:
    text, start, end = match.string, match.start(), match.end()
    return 0 < start and end < len(text) and text[start - 1].isalnum() and text[end].isalnum()


class KeyRuleError(ValueError):
    """A name that cannot become a key part."""


def fold(text: str) -> str:
    """Step 1: plain Latin letters, lower case; a trademark sign becomes a space (TAX-86)."""
    text = TRADEMARK.sub(" ", text).translate(_LATIN_EXTRA)
    text = unicodedata.normalize("NFKD", text)
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.lower()


def non_latin_letters(text: str) -> list[str]:
    """Letters in a script other than Latin, after folding."""
    return [ch for ch in fold(text) if ch.isalpha() and not ch.isascii()]


def _check_latin(text: str) -> None:
    bad = non_latin_letters(text)
    if bad:
        raise KeyRuleError(f"only the Latin script is accepted; found {''.join(dict.fromkeys(bad))!r}")


def _dashes(text: str, keep: str = "") -> str:
    out = re.sub(r"[^a-z0-9" + re.escape(keep) + r"]", "-", text)
    return re.sub(r"-+", "-", out).strip("-")


def strip_legal_form(name: str) -> str:
    """Step 4: drop legal forms at the end, as long as something is left."""
    text = fold(name)
    while True:
        shorter = _LEGAL_FORM_AT_END.sub("", text)
        if shorter == text or not _dashes(shorter):
            return text
        text = shorter


def without_legal_form(name: str) -> str:
    """The name without its legal form at the end, as it is written otherwise (TP5): the same step 4,
    on the name instead of the key. "Synology Inc." becomes "Synology"; a name that would be left
    without a letter or digit stays as it is. "Company" and "Co." stay: words of the name (TAX-88)."""
    text = name.strip()
    while True:
        shorter, found = _LEGAL_FORM_IN_NAME_AT_END.subn("", text)
        shorter = shorter.rstrip(" ,-")  # "EMOJI - FZCO" becomes "EMOJI"
        if not found or not _dashes(fold(shorter)) or shorter.endswith("&"):
            return text
        text = shorter


def legal_form_words() -> set[str]:
    """The legal forms that are one word, for code that compares names word by word (tools/census.py)."""
    return {f for f in _LEGAL_FORMS if re.fullmatch(r"[a-z]+", f)}


def _part(text: str) -> str:
    for ch, word in _WORDS.items():
        text = text.replace(ch, word)
    return _dashes(text)


def publisher_part(name: str) -> str:
    _check_latin(name)
    part = _part(strip_legal_form(name))
    if not part:
        raise KeyRuleError("the name has no Latin letters or digits")
    return part


def without_publisher(part: str, publisher: str) -> str:
    """Step 6: the product part without the publisher part at its start, if something is left."""
    if publisher and part.startswith(publisher + "-"):
        return part[len(publisher) + 1:]
    return part


_BRAND_END = re.compile(r"[\s\-–—:,/()™®]")
_BRAND_REST = " \t-–—:,/™®"


def _split_brand(name: str, brands) -> tuple[str, str]:
    """(the brand at the start of the name as the name writes it, the rest), or ('', name). The brand is
    found as the key does (step 6): the first words of the name whose key part is a key part in `brands`
    ("Mitsubishi Electric" for mitsubishi-electric, "Intel®" for intel, "balena" in "balena-cli")."""
    text = name.strip()
    wanted = {b for b in brands if b}
    for m in [*_BRAND_END.finditer(text), None]:
        end = m.start() if m else len(text)
        head = text[:end]
        try:
            part = _part(fold(head)) if head else ""
        except KeyRuleError:
            part = ""
        if part in wanted:
            rest = text[end:].strip(_BRAND_REST)
            rest = re.sub(r"^\((?:TM|R)\)\s*", "", rest, flags=re.I).strip(_BRAND_REST)
            return head, rest
        if len(part) > max((len(b) for b in wanted), default=0):
            break
    return "", text


def brand_at_start(name: str, brands) -> str:
    """The brand a product name starts with, as the name writes it, or '' (rule 8 of the fill, TAX-101).
    `brands` are key parts: the brand of the product and its publisher ("mitsubishi-electric")."""
    return _split_brand(name, brands)[0]


def only_brand(name: str, brands) -> bool:
    """Rule 8 of the fill (TAX-101): the name is the brand and nothing else ("Google" of google/google).
    Whether such a name is a product a reader judges at the fill (TP1); code never decides it."""
    head, rest = _split_brand(name, brands)
    return bool(head) and not re.search(r"[0-9a-z]", fold(rest))


def without_brand(name: str, brands) -> str:
    """Rule 8 of the fill (TAX-101): the product name without the brand of its publisher at its start.
    A name that is only the brand stays as it is: a reader judges it (only_brand)."""
    head, rest = _split_brand(name, brands)
    return rest if head and re.search(r"[0-9a-z]", fold(rest)) else name.strip()


def name_without_brand(key: str, name: str, publisher: str = "") -> str:
    """The name a fill round writes for the product `key` (rule 8 of the fill, TAX-101): without the brand
    of the key, or of its publisher, at its start."""
    return without_brand(name, [key.split("/")[0], publisher])


def product_part(name: str, publisher: str | None = None) -> str:
    """The product part of a key; with `publisher` (a publisher part) step 6 applies."""
    _check_latin(name)
    part = _part(fold(name))
    if not part:
        raise KeyRuleError("the name has no Latin letters or digits")
    return without_publisher(part, publisher or "")


def version_part(version: str) -> str:
    _check_latin(version)
    part = _dashes(fold(version), keep="._+")
    if not part:
        raise KeyRuleError("the version has no Latin letters or digits")
    return part


def long_form(key: str, name: str) -> str | None:
    """The key with the publisher in front, when step 6 made it shorter (TAX-54: an alias of the product)."""
    pub, _, part = key.partition("/")
    try:
        full = product_part(name)
    except KeyRuleError:
        return None
    if full == part or without_publisher(full, pub) != part or len(full) > MAX_PART:
        return None  # no shorter key, or a long form that is no valid key part
    return f"{pub}/{full}"


def make_key(publisher: str, product: str, version: str | None = None) -> str:
    pub = publisher_part(publisher)
    key = f"{pub}/{product_part(product, pub)}"
    if version is not None:
        key += "@" + version_part(version)
    return key


_PART = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
_VERSION = re.compile(r"^[a-z0-9._+]+(?:-[a-z0-9._+]+)*$")


def part_problems(part: str, what: str) -> list[str]:
    """Why a written key part does not follow the rule (empty if it does)."""
    problems = []
    if not _PART.match(part):
        problems.append(f"{what} {part!r} has characters other than a-z, 0-9 and single inner dashes")
    if len(part) > MAX_PART:
        problems.append(f"{what} {part!r} is {len(part)} characters; the maximum is {MAX_PART}")
    return problems


def key_problems(key: str) -> list[str]:
    """Why a written key does not have the form brand/product[@version]."""
    key, _, version = key.partition("@")
    if key.count("/") != 1:
        return [f"key {key!r} must have the form brand/product"]
    publisher, product = key.split("/")
    problems = part_problems(publisher, "publisher part") + part_problems(product, "product part")
    if version:
        if not _VERSION.match(version):
            problems.append(f"version {version!r} has characters other than a-z, 0-9, '.', '+', '_' and '-'")
        if len(version) > MAX_PART:
            problems.append(f"version {version!r} is {len(version)} characters; the maximum is {MAX_PART}")
    return problems
