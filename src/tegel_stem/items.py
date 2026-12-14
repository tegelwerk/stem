"""Item grammars: the strings an application puts in ``payload.item``.

An item names what the pointer was on. Grounding treats it as an opaque key, so
any string works; these grammars are the ones stem defines, so that every
application writes the same target the same way. The JS twin is
``clients/js/items.js``; both are tested against ``schemas/v0/examples/items.json``.

    t:120-151              text span, characters 120..151 of a text surface
    p3/t:120-151           text span on surface "p3" (a PDF page)
    p2/fig:1               Figure 1, on page 2 (numbered from its caption)
    p2/fig@0               the first unnumbered figure on page 2
    p3/box:72,96.5,200,80  a box drawn on page 3: x, y, w, h in PDF points from
                           the page's top left

Strings that match none of these (an image toy's "s3") are application items:
valid, but stem cannot say what they point at.
"""

from __future__ import annotations

import re
from typing import Any

NUM = r"-?\d+(?:\.\d+)?"
TEXT = re.compile(r"^(?:([^/]+)/)?t:(\d+)-(\d+)$")
FIGURE = re.compile(r"^p(\d+)/(fig[:@][^/]+)$")
BOX = re.compile(rf"^p(\d+)/box:({NUM}),({NUM}),({NUM}),({NUM})$")

PATTERNS = {"text": TEXT.pattern, "figure": FIGURE.pattern, "box": BOX.pattern}


def parse_item(item: str | None) -> dict[str, Any] | None:
    """What an item string points at, or None for a missing item.

    Returns a dict with ``kind`` = text, figure, box or app.
    """
    if not item:
        return None
    m = TEXT.match(item)
    if m:
        return {"kind": "text", "surface": m[1], "start": int(m[2]), "end": int(m[3])}
    m = FIGURE.match(item)
    if m:
        return {"kind": "figure", "page": int(m[1]), "figure": m[2]}
    m = BOX.match(item)
    if m:
        return {"kind": "box", "page": int(m[1]), "rect": [float(x) for x in m.groups()[1:]]}
    return {"kind": "app", "item": item}


def span_item(start: int, end: int, surface: str | None = None) -> str:
    return f"{surface + '/' if surface else ''}t:{start}-{end}"


def figure_item(page: int, figure_id: str) -> str:
    return f"p{page}/{figure_id}"


def _num(x: float) -> str:
    """Two decimals at most, no trailing zeros (as JS +x.toFixed(2))."""
    out = f"{x:.2f}".rstrip("0").rstrip(".")
    return "0" if out in ("-0", "") else out


def box_item(page: int, rect: list[float] | tuple[float, ...]) -> str:
    return f"p{page}/box:" + ",".join(_num(float(x)) for x in rect)
