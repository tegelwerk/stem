from __future__ import annotations

import json
from pathlib import Path

from tegel_stem.items import box_item, figure_item, parse_item, span_item

CASES = json.loads((Path(__file__).parents[1] / "schemas/v0/examples/items.json").read_text())[
    "cases"
]


def test_shared_examples() -> None:
    for c in CASES:
        assert parse_item(c["item"]) == c["parsed"], c["item"]


def test_builders_round_trip() -> None:
    assert parse_item(span_item(3, 9, "p2")) == {
        "kind": "text",
        "surface": "p2",
        "start": 3,
        "end": 9,
    }
    assert parse_item(figure_item(4, "fig:2"))["figure"] == "fig:2"
    assert box_item(3, [72, 96.5, 200.004, 80.129]) == "p3/box:72,96.5,200,80.13"
    assert parse_item(box_item(3, [72, 96.5, 200, 80]))["rect"] == [72, 96.5, 200, 80]


def test_layer_builders_round_trip() -> None:
    from tegel_stem.items import joint_item, pixel_item, range_item, region_item, segment_item

    assert parse_item(pixel_item("cube", [120, 88])) == {
        "kind": "pixel",
        "layer": "cube",
        "index": [120, 88],
    }
    assert parse_item(segment_item("labels", 204))["label"] == "204"
    assert parse_item(region_item("cube", "r3"))["roi"] == "r3"
    assert range_item("cube", 6.2, 6.6049) == "cube/range:6.2..6.6"
    assert parse_item(joint_item("cube", "r3", 6.2, 6.6)) == {
        "kind": "joint",
        "layer": "cube",
        "roi": "r3",
        "from": 6.2,
        "to": 6.6,
    }


def test_python_and_schema_patterns_agree() -> None:
    from tegel_stem.contract import load_schema
    from tegel_stem.items import PATTERNS

    defs = load_schema("common")["$defs"]
    for kind in ("text", "figure", "box", "pixel", "segment", "region", "range", "joint"):
        assert PATTERNS[kind] == defs[f"item_{kind}"]["pattern"], kind
