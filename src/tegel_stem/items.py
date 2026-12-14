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

Items of declared layers (``PUT /sessions/{id}/layers/{layer_id}``) start with
the layer ID:

    cube/px:120,88         a pixel: integer level-0 indices in the layer's axis order
    labels/seg:204         segment 204 of a label layer
    cube/roi:r3            region r3 (from the roi event with roi_id r3)
    cube/range:6.2..6.6    a range on the layer's spectral axis, in world units
    cube/roi:r3/range:6.2..6.6   a region and a spectral range together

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

LAYER = r"[A-Za-z][A-Za-z0-9_.-]{0,63}"
PIXEL = re.compile(rf"^({LAYER})/px:(\d+(?:,\d+)*)$")
SEGMENT = re.compile(rf"^({LAYER})/seg:([^/]+)$")
REGION = re.compile(rf"^({LAYER})/roi:([^/]+)$")
RANGE = re.compile(rf"^({LAYER})/range:({NUM})\.\.({NUM})$")
JOINT = re.compile(rf"^({LAYER})/roi:([^/]+)/range:({NUM})\.\.({NUM})$")

PATTERNS = {
    "text": TEXT.pattern,
    "figure": FIGURE.pattern,
    "box": BOX.pattern,
    "pixel": PIXEL.pattern,
    "segment": SEGMENT.pattern,
    "region": REGION.pattern,
    "range": RANGE.pattern,
    "joint": JOINT.pattern,
}


def parse_item(item: str | None) -> dict[str, Any] | None:
    """What an item string points at, or None for a missing item.

    Returns a dict with ``kind`` = text, figure, box, pixel, segment, region,
    range, joint or app.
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
    m = PIXEL.match(item)
    if m:
        return {"kind": "pixel", "layer": m[1], "index": [int(x) for x in m[2].split(",")]}
    m = SEGMENT.match(item)
    if m:
        return {"kind": "segment", "layer": m[1], "label": m[2]}
    m = JOINT.match(item)
    if m:
        return {"kind": "joint", "layer": m[1], "roi": m[2], "from": float(m[3]), "to": float(m[4])}
    m = REGION.match(item)
    if m:
        return {"kind": "region", "layer": m[1], "roi": m[2]}
    m = RANGE.match(item)
    if m:
        return {"kind": "range", "layer": m[1], "from": float(m[2]), "to": float(m[3])}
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


def pixel_item(layer: str, index: list[int] | tuple[int, ...]) -> str:
    return f"{layer}/px:" + ",".join(str(int(i)) for i in index)


def segment_item(layer: str, label: int | str) -> str:
    return f"{layer}/seg:{label}"


def region_item(layer: str, roi_id: str) -> str:
    return f"{layer}/roi:{roi_id}"


def range_item(layer: str, lo: float, hi: float) -> str:
    return f"{layer}/range:{_num(lo)}..{_num(hi)}"


def joint_item(layer: str, roi_id: str, lo: float, hi: float) -> str:
    return f"{region_item(layer, roi_id)}/range:{_num(lo)}..{_num(hi)}"
