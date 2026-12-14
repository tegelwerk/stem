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
