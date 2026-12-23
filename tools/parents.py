#!/usr/bin/env python3
"""The parent of a publisher: the publisher of which it is a part (schema field `parent`), and the parent of a
product: the product it runs on (the same field of a product). The lint checks both.

A publisher records at most one parent, with a source (TE1). The list of the publishers that are part
of a parent is not recorded: it follows from this field, so a fact stands in one place.

The field records the bond and nothing more. A fill round does not use it to take a product at the
parent and a product at a part of it for one product: a brand of a parent can carry devices of its
own under the same short name as the parent's. The lint refuses a parent that is not in TAXNMY and a
cycle (`cycle`).

Code here names no publisher (TG4): the bonds are data, in publishers/.
"""

from __future__ import annotations


def parent_of(publisher: dict) -> str | None:
    """The key of the parent a publisher file or a product file gives, or None."""
    parent = publisher.get("parent") if isinstance(publisher, dict) else None
    key = parent.get("key") if isinstance(parent, dict) else None
    return key if isinstance(key, str) and key else None


class Parents:
    """The bonds between publishers, or between products: key -> the key of its parent."""

    def __init__(self, parent: dict[str, str] | None = None):
        self.parent = dict(parent or {})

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
