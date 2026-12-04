#!/usr/bin/env python3
"""The parent of a publisher: the publisher of which it is a part (schema field `parent`).

A publisher records at most one parent, with a source (TE1). The list of the publishers that are part
of a parent is not recorded: it follows from this field, so a fact stands in one place.

Two uses:

- the lint refuses a parent that is not in TAXNMY and a cycle (`cycle`);
- a fill round treats a product at the parent and the same product at a part of it as one product
  (`same_keys`): a round that proposes `parent/product` finds `part/product`, and the other way round.
  The product stays with the publisher that publishes its updates (TP5); a round does not move it.

Code here names no publisher (TG4): the bonds are data, in publishers/.
"""

from __future__ import annotations

from pathlib import Path

import yaml

import keyrule

LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)


def parent_of(publisher: dict) -> str | None:
    """The key of the parent a publisher file gives, or None."""
    parent = publisher.get("parent") if isinstance(publisher, dict) else None
    key = parent.get("key") if isinstance(parent, dict) else None
    return key if isinstance(key, str) and key else None


def read(root: Path) -> dict[str, str]:
    """publisher key -> the key of its parent, for every publisher in `root`/publishers that has one."""
    out = {}
    for f in sorted((root / "publishers").glob("*.yaml")):
        data = yaml.load(f.read_text(encoding="utf-8"), Loader=LOADER) or {}
        parent = parent_of(data)
        if parent:
            out[data.get("key") or f.stem] = parent
    return out


class Parents:
    """The bonds between publishers: publisher key -> the key of its parent."""

    def __init__(self, parent: dict[str, str] | None = None):
        self.parent = dict(parent or {})
        self.parts: dict[str, set[str]] = {}
        for child, par in self.parent.items():
            self.parts.setdefault(par, set()).add(child)

    def ancestors(self, pub: str) -> list[str]:
        """The parent, its parent and so on, nearest first. Stops where a cycle would repeat."""
        out, seen = [], {pub}
        while (pub := self.parent.get(pub)) and pub not in seen:
            out.append(pub)
            seen.add(pub)
        return out

    def descendants(self, pub: str) -> set[str]:
        """Every publisher that is a part of `pub`, directly or through others."""
        out, todo = set(), [pub]
        while todo:
            for child in self.parts.get(todo.pop(), ()):
                if child not in out and child != pub:
                    out.add(child)
                    todo.append(child)
        return out

    def related(self, pub: str) -> set[str]:
        """`pub`, its parents and the publishers that are part of it: the publishers at which one product
        counts as the same product. Two parts of one parent are not related through that parent."""
        return {pub, *self.ancestors(pub), *self.descendants(pub)}

    def cycle(self, pub: str) -> list[str]:
        """The publishers through which `pub` comes back to itself, starting at `pub`; [] when it does not."""
        path, seen = [pub], {pub}
        cur = pub
        while (cur := self.parent.get(cur)) is not None:
            if cur == pub:
                return path
            if cur in seen:
                return []  # a cycle further on, which `pub` is not part of
            path.append(cur)
            seen.add(cur)
        return []

    def find(self, keys: dict, *candidates: str | None) -> str:
        """The product in `keys` (a key or alias -> the key of its product) that one of the candidate keys
        is at a related publisher, or ''. The candidates themselves are the caller's to look up first."""
        for key in candidates:
            for other in self.same_keys(key) if key else []:
                if other in keys:
                    return keys[other]
        return ""

    def same_keys(self, key: str) -> list[str]:
        """The keys the same product can have at a related publisher, in a fixed order; [] when the
        publisher has none. For `parent/part-product` this gives `part/product`, and for `part/product`
        it gives `parent/product` and `parent/part-product` (the writing rule drops a publisher part
        at the start of the product part, step 6)."""
        pub, _, prod = key.partition("/")
        if not pub or not prod:
            return []
        out = []
        for other in sorted(self.related(pub) - {pub}):
            for cand in (f"{other}/{prod}", f"{other}/{keyrule.without_publisher(prod, other)}",
                         f"{other}/{pub}-{prod}"):
                if cand != key and cand not in out:
                    out.append(cand)
        return out
