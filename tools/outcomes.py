#!/usr/bin/env python3
"""Names that already have an outcome in referee/import/ (TAX-97): a next round of a fill tool takes none of
them in as a new product file.

A round remembers what it took in through the dataset: a key, an alias, a CPE or purl, or the name with its
source. What a reader, the referee or a person decided after the round (apart, a duplicate, placed on another
product, taken out) stands only in the outcome files of referee/import/. This module reads those files, so a
round can hold such a name apart instead of writing it again.

A row counts when it has an outcome (`outcome`, `verdict` or `uitkomst` is filled in) and names a vendor and a
name: the columns `vendor`, `developer` or `brand` with `name` or `model`, or an `id` of the form
"vendor | name". Names are compared with case and runs of white space folded; nothing else is cut off, so a
name with another version bound is another name.

    python tools/outcomes.py "Vendor" "Name"     # the file that holds an outcome for the name, if any
"""

from __future__ import annotations

import csv
import io
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
VENDOR = ("vendor", "developer", "brand")
NAME = ("name", "model")
OUTCOME = ("outcome", "verdict", "uitkomst")


def fold(text: str) -> str:
    return " ".join(str(text).split()).casefold()


def pairs(row: dict) -> list[tuple[str, str]]:
    """The (vendor, name) pairs a row of an outcome file names."""
    out = []
    for v in VENDOR:
        for n in NAME:
            if (row.get(v) or "").strip() and (row.get(n) or "").strip():
                out.append((row[v], row[n]))
    vendor, sep, name = (row.get("id") or "").partition(" | ")
    if sep and vendor.strip() and name.strip():
        out.append((vendor, name))
    return out


def rows(path: Path) -> list[dict]:
    text = path.read_text(encoding="utf-8-sig")
    head = text.split("\n", 1)[0]
    return list(csv.DictReader(io.StringIO(text), delimiter=";" if head.count(";") > head.count(",") else ","))


class Outcomes:
    """(vendor, name) -> the first outcome file in referee/import/ that names it, in the order of the file names."""

    def __init__(self, root: Path = ROOT):
        self.names: dict[tuple[str, str], str] = {}
        for f in sorted((root / "referee/import").glob("*.csv")):
            for r in rows(f):
                if not any((r.get(c) or "").strip() for c in OUTCOME):
                    continue
                for vendor, name in pairs(r):
                    self.names.setdefault((fold(vendor), fold(name)), f.name)

    def of(self, vendor: str, name: str) -> str:
        """The outcome file that holds this name of this vendor, or ''."""
        return self.names.get((fold(vendor), fold(name)), "")

    def __len__(self) -> int:
        return len(self.names)


def main(argv=None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 2:
        print(__doc__.strip().splitlines()[-1].strip())
        return 2
    found = Outcomes().of(*args)
    print(f"referee/import/{found}" if found else "no outcome")
    return 0 if found else 1


if __name__ == "__main__":
    raise SystemExit(main())
