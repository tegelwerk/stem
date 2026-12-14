"""Layer declarations and data coordinates (locus) on events, traces and links."""

from __future__ import annotations

import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from tegel_stem.api.app import create_app, memory_app
from tegel_stem.config import Settings
from tegel_stem.contract import problems
from tegel_stem.store import MemoryStore, TiledStore

from .conftest import AUTH

CUBE = {
    "uri": "http://tiled.example/api/v1/array/full/xfm/leaf1/cube",
    "kind": "spectral_cube",
    "shape": [64, 96, 256],
    "axes": [
        {"name": "y", "type": "space", "unit": "um", "scale": 2.0, "translation": 100.0},
        {"name": "x", "type": "space", "unit": "um", "scale": 2.0, "translation": 50.0},
        {"name": "channel", "type": "spectral", "unit": "keV"},
    ],
    "spectral": {"axis": "channel", "coefficients": [0.0, 0.04], "unit": "keV"},
    "displayed": ["x", "y"],
    "view_group": "g1",
}


@pytest.fixture
def c() -> TestClient:
    return TestClient(memory_app(serve_toys=False, transcriber="mock", warmup=False))


def _session(c: TestClient) -> str:
    return c.post("/sessions", headers=AUTH, json={}).json()["session_id"]


def test_declare_and_version(c: TestClient) -> None:
    sid = _session(c)
    r = c.put(f"/sessions/{sid}/layers/cube", headers=AUTH, json=CUBE)
    assert r.status_code == 201 and r.json()["version"] == 1, r.text
    assert not problems("layer", r.json())
    again = c.put(f"/sessions/{sid}/layers/cube", headers=AUTH, json=CUBE)
    assert again.status_code == 200 and again.json()["version"] == 1  # unchanged: no new version
    changed = {**CUBE, "segmentation_version": "seg-2"}
    assert c.put(f"/sessions/{sid}/layers/cube", headers=AUTH, json=changed).json()["version"] == 2
    got = c.get(f"/sessions/{sid}/layers/cube", headers=AUTH).json()
    assert got["version"] == 2 and got["versions"] == 2
    assert [x["layer_id"] for x in c.get(f"/sessions/{sid}/layers", headers=AUTH).json()] == [
        "cube"
    ]


def test_layer_errors(c: TestClient) -> None:
    sid = _session(c)
    assert c.put(f"/sessions/{sid}/layers/1cube", headers=AUTH, json=CUBE).status_code == 422
    body = {**CUBE, "layer_id": "other"}
    assert c.put(f"/sessions/{sid}/layers/cube", headers=AUTH, json=body).status_code == 422
    assert c.put("/sessions/nope/layers/cube", headers=AUTH, json=CUBE).status_code == 404
    assert c.get(f"/sessions/{sid}/layers/none", headers=AUTH).status_code == 404
    # Schema departures are logged and counted, not rejected.
    loose = {"kind": "image", "axes": [{"unit": "um"}]}
    assert c.put(f"/sessions/{sid}/layers/img", headers=AUTH, json=loose).status_code == 201
    assert c.get("/health").json()["contract"]["mismatches"] == 1


def _upload(
    c: TestClient, sid: str, uid: str, text: str, events: list, trace: list, t0: float = 10_000.0
) -> list:
    words = [
        {"word": w, "start_ms": 300 + 400 * k, "end_ms": 640 + 400 * k}
        for k, w in enumerate(text.split())
    ]
    meta = {
        "press_start_local_ms": t0,
        "press_end_local_ms": t0 + 400 * len(words) + 600,
        "audio_start_local_ms": t0,
        "clock_offset_ms": 0.0,
        "context": {"mock_script": json.dumps({"text": text, "words": words})},
        "events": {"clock_offset_ms": 0.0, "events": events},
        "trace": {"clock_offset_ms": 0.0, "samples": trace},
    }
    r = c.put(
        f"/sessions/{sid}/utterances/{uid}",
        headers=AUTH,
        files={"audio": ("a.webm", b"x", "audio/webm")},
        data={"meta": json.dumps(meta)},
    )
    assert r.status_code == 201, r.text
    for _ in range(200):
        links = c.get(f"/sessions/{sid}/utterances/{uid}", headers=AUTH).json()["links"]
        if links:
            return links[-1]["links"]
        time.sleep(0.02)
    raise AssertionError("no links")


LOCUS = {"layer": "cube", "view": "map", "axes": ["x", "y"], "index": [40.5, 12.25],
         "world": [131.0, 124.5], "px": [0.5, 0.5], "footprint": [2.0, 2.0]}  # fmt: skip


def test_locus_reaches_the_links(c: TestClient) -> None:
    with c:
        sid = _session(c)
        c.put(f"/sessions/{sid}/layers/cube", headers=AUTH, json=CUBE)
        pl = {"item": "cube/px:40,12", "x": 101.0, "y": 44.5, "view": "map", "locus": LOCUS}
        click = {"event_id": "e1", "type": "click", "t_local_ms": 10_340.0, "payload": pl}
        rng = {"event_id": "e2", "type": "range", "t_local_ms": 11_540.0,
               "payload": {"layer": "cube", "axis": "channel", "from": 6.2, "to": 6.6,
                           "view": "spec", "item": "cube/range:6.2..6.6"}}  # fmt: skip
        (a, b) = _upload(c, sid, "u1", "this one and this band", [click, rng], [])
        assert a["item"] == "cube/px:40,12" and a["locus"] == LOCUS
        assert b["item"] == "cube/range:6.2..6.6" and b["event_type"] == "range"
        assert b["locus"] is None
        # A resting pointer: the dwell link takes the locus of the samples it rested on.
        here = {**LOCUS, "index": [7.2, 3.1]}
        rest = [[30_100.0 + 33 * k, 200.0 + k % 2, 80.0, "cube/px:7,3", here] for k in range(20)]
        (d,) = _upload(c, sid, "u2", "that pixel", [], rest, t0=30_000.0)
        assert d["method"] == "dwell" and d["locus"]["index"] == [7.2, 3.1]


def test_layers_and_trace_locus_in_tiled(tiled_server) -> None:
    uri, key = tiled_server
    store = TiledStore(uri, key, root=f"stem-test-{uuid.uuid4().hex[:8]}")
    c = TestClient(create_app(Settings(serve_toys=False), store=store))
    sid = _session(c)
    assert c.put(f"/sessions/{sid}/layers/cube", headers=AUTH, json=CUBE).status_code == 201
    assert c.put(f"/sessions/{sid}/layers/cube", headers=AUTH, json=CUBE).status_code == 200
    more = {**CUBE, "segmentation_version": "s2"}
    assert c.put(f"/sessions/{sid}/layers/cube", headers=AUTH, json=more).json()["version"] == 2
    again = TiledStore(uri, key, root=store._root_key)
    (latest,) = again.list_layers(sid)
    assert latest["version"] == 2 and latest["spectral"]["coefficients"] == [0.0, 0.04]
    store.create_session("t", {"session_id": "t"}) if "t" not in store.list_sessions() else None
    store.put_utterance("t", "u", {"utterance_id": "u", "status": "queued"}, b"x")
    samples = [{"t_ms": 1.0, "x": 1.0, "y": 2.0, "item": "cube/px:1,2", "locus": LOCUS},
               {"t_ms": 2.0, "x": 1.0, "y": 2.0, "item": None, "locus": None}]  # fmt: skip
    store.put_trace("t", "u", samples)
    back = TiledStore(uri, key, root=store._root_key).get_trace("t", "u")
    assert back[0]["locus"] == LOCUS and back[1]["locus"] is None and back[1]["item"] is None


def test_memory_store_layers() -> None:
    s = MemoryStore()
    s.create_session("a", {})
    assert s.put_layer("a", "cube", {"layer_id": "cube", "kind": "image", "axes": []}) == 1
    assert s.put_layer("a", "cube", {"layer_id": "cube", "kind": "image", "axes": []}) == 1
    assert s.put_layer("a", "cube", {"layer_id": "cube", "kind": "label", "axes": []}) == 2
    assert [v["kind"] for v in s.get_layer_versions("a", "cube")] == ["image", "label"]
