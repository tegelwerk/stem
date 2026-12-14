"""The viewer conformance check: a good session passes, and each fault is named.

Faults are injected into the synthetic viewer recording (made with stem's own
browser clients, conformance/viewer_session.mjs), as a broken viewer would make
them: a view state that does not match what was drawn, a layer transform that
does not match the data coordinates sent, an undeclared layer, a joint without
its region, a pixel outside the layer, a range whose item disagrees with it.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from tegel_stem.api.app import memory_app
from tegel_stem.cli import main as cli
from tegel_stem.conformance import check, check_recording, to_world, world_per_index

from .conftest import AUTH

FIXTURE = Path(__file__).parents[1] / "conformance/fixtures/spectral-viewer/synthetic.jsonl"


def _lines() -> list[dict[str, Any]]:
    return [json.loads(x) for x in FIXTURE.read_text().splitlines() if x.strip()]


def _kinds(rep: dict[str, Any]) -> set[str]:
    return {f["kind"] for f in rep["findings"]}


def _events(lines: list[dict[str, Any]]):
    for line in lines:
        if line["kind"] == "events":
            yield from line["data"]["events"]
        if line["kind"] == "utterance":
            yield from (line["data"]["meta"].get("events") or {}).get("events", [])


def test_good_session_reaches_level_2() -> None:
    rep = check_recording(_lines())
    assert rep["ok"] and rep["level"] == 2, rep["findings"]
    assert rep["worst_px"] < 1e-6
    assert rep["counts"] == {**rep["counts"], "layers": 2, "views": 3, "annotations": 3}


def test_wrong_view_scale_is_named() -> None:
    lines = _lines()
    for e in _events(lines):
        if e["type"] == "view" and e["payload"]["view"] == "map":
            e["payload"]["scale"] = [s * 1.01 for s in e["payload"]["scale"]]
    rep = check_recording(lines)
    assert not rep["ok"] and "screen-to-index" in _kinds(rep) and "pixel-size" in _kinds(rep)
    assert rep["level"] == 0


def test_wrong_layer_transform_is_named() -> None:
    lines = _lines()
    for line in lines:
        if line["kind"] == "layer" and line["data"]["layer_id"] == "cube":
            line["data"]["axes"][1]["translation"] += 3.0  # x: 1.5 pixels off
    assert "index-to-world" in _kinds(check_recording(lines))


def test_half_pixel_tolerance() -> None:
    lines = _lines()
    for line in lines:
        if line["kind"] == "layer" and line["data"]["layer_id"] == "cube":
            line["data"]["axes"][1]["translation"] += 0.1  # 0.05 index units: well under
    assert check_recording(lines)["ok"]


def test_undeclared_layer_unknown_region_bad_item() -> None:
    lines = [x for x in _lines() if not (x["kind"] == "layer" and x["data"]["layer_id"] == "cube")]
    assert "undeclared-layer" in _kinds(check_recording(lines))

    lines = _lines()
    for e in _events(lines):
        if e["type"] == "joint":
            e["payload"]["roi_id"] = "r9"
        if e["type"] == "range":
            e["payload"]["from"] += 0.5
        if e["type"] == "click":
            e["payload"]["item"] = "cube/px:400,20"
    kinds = _kinds(check_recording(lines))
    assert {"unknown-roi", "item-mismatch", "outside-layer"} <= kinds


def test_view_without_state_and_layer_mismatch() -> None:
    lines = _lines()
    for e in _events(lines):
        if e["type"] == "click":
            e["payload"]["locus"]["view"] = "elsewhere"
    assert "no-view-state" in _kinds(check_recording(lines))


def test_endpoint_matches_the_recording() -> None:
    lines = _lines()
    c = TestClient(memory_app(serve_toys=False, transcriber="mock", warmup=False))
    sid = c.post("/sessions", headers=AUTH, json={}).json()["session_id"]
    for line in lines:
        if line["kind"] == "layer":
            c.put(
                f"/sessions/{sid}/layers/{line['data']['layer_id']}",
                headers=AUTH,
                json=line["data"],
            )
        if line["kind"] == "events":
            c.post(f"/sessions/{sid}/events", headers=AUTH, json=line["data"])
    rep = c.get(f"/sessions/{sid}/conformance", headers=AUTH).json()
    assert rep["ok"] and rep["level"] == 2
    assert c.get("/sessions/nope/conformance", headers=AUTH).status_code == 404


def test_capture_only_is_level_0() -> None:
    proef = Path(__file__).parents[1] / "conformance/fixtures/proef/synthetic.jsonl"
    rep = check_recording([json.loads(x) for x in proef.read_text().splitlines()])
    assert rep["ok"] and rep["level"] == 0


def test_spectral_calibration() -> None:
    layer = {"layer_id": "s", "axes": [{"name": "channel"}],
             "spectral": {"axis": "channel", "coefficients": [0.05, 0.039, 2e-6]}}  # fmt: skip
    assert abs(to_world(layer, "channel", 100) - (0.05 + 3.9 + 0.02)) < 1e-12
    assert abs(world_per_index(layer, "channel", 100) - (0.039 + 4e-4)) < 1e-12
    assert check([], [layer])["level"] == 0


def test_cli(tmp_path, capsys) -> None:
    assert cli(["conform", str(FIXTURE)]) == 0
    assert "level 2" in capsys.readouterr().out
    bad = copy.deepcopy(_lines())
    for e in _events(bad):
        if e["type"] == "joint":
            e["payload"]["roi_id"] = "nope"
    f = tmp_path / "bad.jsonl"
    f.write_text("\n".join(json.dumps(x) for x in bad))
    assert cli(["conform", str(f)]) == 1
    assert "unknown-roi" in capsys.readouterr().out


def test_pixel_item_in_screen_order_is_named() -> None:
    """A viewer that writes x, y instead of the layer's y, x order is caught."""
    lines = _lines()
    for e in _events(lines):
        if e["type"] == "click":
            y, x = e["payload"]["item"].split(":")[1].split(",")
            e["payload"]["item"] = f"cube/px:{x},{y}"
    assert "item-locus-mismatch" in _kinds(check_recording(lines))
