from __future__ import annotations

import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from tegel_stem.api.app import create_app
from tegel_stem.config import Settings
from tegel_stem.mock import scripted_utterance
from tegel_stem.store import MemoryStore, TiledStore
from tegel_stem.transcribe import MockTranscriber

from .conftest import AUTH

T0 = 1_000_000.0  # local clock at audio start


def client(store=None) -> TestClient:
    return TestClient(
        create_app(
            Settings(serve_toys=False), store=store or MemoryStore(), transcriber=MockTranscriber()
        )
    )


def session(c: TestClient) -> str:
    return c.post("/sessions", json={"name": "p2"}, headers=AUTH).json()["session_id"]


def word_t(u, i: int) -> float:
    return T0 + u.words[i].start_ms


def upload(c, sid, uid, u, offset=0.0, events=None, ev_offset=None, trace=None, tr_offset=None):
    meta = {
        "client_id": "test",
        "mime": "audio/wav",
        "press_start_local_ms": T0,
        "press_end_local_ms": T0 + u.duration_ms,
        "audio_start_local_ms": T0,
        "clock_offset_ms": offset,
        "context": {"mock_script": u.script_json()},
    }
    if events is not None:
        meta["events"] = {
            "client_id": "pointer",
            "clock_offset_ms": offset if ev_offset is None else ev_offset,
            "events": events,
        }
    if trace is not None:
        meta["trace"] = {
            "client_id": "pointer",
            "clock_offset_ms": offset if tr_offset is None else tr_offset,
            "samples": trace,
        }
    r = c.put(
        f"/sessions/{sid}/utterances/{uid}",
        files={"audio": ("u.wav", u.to_wav_bytes(), "audio/wav")},
        data={"meta": json.dumps(meta)},
        headers=AUTH,
    )
    assert r.status_code == 201, r.text


def links_for(c, sid, uid, timeout=10.0):
    t = time.time()
    while time.time() - t < timeout:
        b = c.get(f"/sessions/{sid}/utterances/{uid}", headers=AUTH).json()
        if b["links"]:
            return b["links"][-1]["links"]
        time.sleep(0.02)
    raise AssertionError("no links")


def click(eid, t_local, item):
    return {"event_id": eid, "type": "click", "t_local_ms": t_local, "payload": {"item": item}}


def test_event_batch_is_corrected_and_deduplicated() -> None:
    with client() as c:
        sid = session(c)
        body = {"client_id": "tab", "clock_offset_ms": 250.0, "events": [click("e1", 1000.0, "s1")]}
        r = c.post(f"/sessions/{sid}/events", json=body, headers=AUTH).json()
        assert r == {"received": 1, "new": 1}
        assert c.post(f"/sessions/{sid}/events", json=body, headers=AUTH).json()["new"] == 0
        (ev,) = c.get(f"/sessions/{sid}/events", headers=AUTH).json()
        assert ev["t_ms"] == 1250.0 and ev["t_local_ms"] == 1000.0 and ev["clock_corrected"]
        assert c.get(f"/sessions/{sid}/events", params={"t0": 2000}, headers=AUTH).json() == []


def test_two_clicks_link_to_this_and_that() -> None:
    u = scripted_utterance("this one is red and that one is blue", pauses={5: 500})
    with client() as c:
        sid = session(c)
        evs = [click("a", word_t(u, 0) + 80, "s3"), click("b", word_t(u, 5) - 120, "s7")]
        upload(c, sid, "u1", u, offset=250.0, events=evs)
        links = links_for(c, sid, "u1")
        assert [(x["word"], x["item"], x["method"]) for x in links] == [
            ("this", "s3", "click"),
            ("that", "s7", "click"),
        ]
        assert abs(links[0]["gap_ms"] - 80) <= 15 and abs(links[1]["gap_ms"] + 120) <= 15


def test_dwell_without_click() -> None:
    u = scripted_utterance("that one please", lead_ms=500)
    t = word_t(u, 0)
    trace = []
    for k in range(10):  # sweep in from the left
        trace.append([t - 900 + 33 * k, 30.0 * k, 50.0, None])
    for k in range(25):  # rest on s5 through the word
        trace.append([t - 570 + 33 * k, 300.0, 50.0, "s5"])
    with client() as c:
        sid = session(c)
        upload(c, sid, "u2", u, trace=trace)
        (link,) = links_for(c, sid, "u2")
        assert link["method"] == "dwell" and link["item"] == "s5"
        assert len(c.get(f"/sessions/{sid}/utterances/u2/trace", headers=AUTH).json()) == 35


def test_second_device_with_its_own_clock() -> None:
    """Pointer on another device whose clock runs 900 ms behind the microphone's."""
    u = scripted_utterance("this and this and this", pauses={2: 900, 4: 900})
    skew = -900.0  # pointer device local = mic local - 900
    evs = [click(f"c{i}", word_t(u, i) + skew + 50, f"s{i}") for i in (0, 2, 4)]
    with client() as c:
        sid = session(c)
        # The pointer device knows its own offset: +900 ms to the server (= mic clock).
        upload(c, sid, "u3", u, offset=0.0, events=evs, ev_offset=-skew)
        links = links_for(c, sid, "u3")
        assert [x["item"] for x in links] == ["s0", "s2", "s4"]
        assert all(abs(x["gap_ms"] - 50) <= 15 for x in links)


def test_late_events_and_regrounding() -> None:
    u = scripted_utterance("put this over there", pauses={3: 400})
    with client() as c:
        sid = session(c)
        upload(c, sid, "u4", u)
        assert [x["method"] for x in links_for(c, sid, "u4")] == ["none", "none"]
        body = {
            "client_id": "late",
            "clock_offset_ms": 0.0,
            "events": [click("x", word_t(u, 1), "s1"), click("y", word_t(u, 3), "s9")],
        }
        c.post(f"/sessions/{sid}/events", json=body, headers=AUTH)
        r = c.post(f"/sessions/{sid}/utterances/u4/ground", headers=AUTH).json()
        assert r["version"] == 2
        assert [x["item"] for x in r["links"]] == ["s1", "s9"]


def test_ground_before_transcript_is_conflict() -> None:
    with TestClient(
        create_app(
            Settings(serve_toys=False),
            store=MemoryStore(),
            transcriber=MockTranscriber(delay_ms=2000),
        )
    ) as c:
        sid = session(c)
        upload(c, sid, "u5", scripted_utterance("this"))
        assert c.post(f"/sessions/{sid}/utterances/u5/ground", headers=AUTH).status_code == 409


@pytest.mark.tiled
def test_events_traces_links_in_tiled(tiled_server) -> None:
    uri, key = tiled_server
    store = TiledStore(uri, key, root=f"stem-test-{uuid.uuid4().hex[:8]}")
    u = scripted_utterance("this one and that one", pauses={3: 400})
    with client(store) as c:
        sid = session(c)
        evs = [click("a", word_t(u, 0), "s1"), click("b", word_t(u, 3), "s2")]
        trace = [[word_t(u, 0) + 33 * k, 10.0, 20.0, "s1"] for k in range(5)]
        upload(c, sid, "t1", u, events=evs, trace=trace)
        assert [x["item"] for x in links_for(c, sid, "t1")] == ["s1", "s2"]
        c.post(
            f"/sessions/{sid}/events",
            json={"client_id": "x", "clock_offset_ms": 0, "events": [click("a", 1, "dup")]},
            headers=AUTH,
        )
    again = TiledStore(uri, key, root=store._root_key)
    evs_back = again.list_events(sid)
    assert [e["event_id"] for e in evs_back] == ["a", "b"]  # duplicate id ignored
    assert len(again.get_trace(sid, "t1")) == 5
    assert again.get_links(sid, "t1")[0]["links"][1]["item"] == "s2"
    # clause records survive Tiled metadata ("this one and that one" is one clause, two links)
    assert [c["links"] for c in again.get_links(sid, "t1")[0]["clauses"]] == [[0, 1]]


def test_click_for_previous_utterance_is_not_reused() -> None:
    """A late click for one sentence must not be linked to the next sentence's 'this'."""
    u1 = scripted_utterance("this one")
    u2 = scripted_utterance("this one", lead_ms=300)
    with client() as c:
        sid = session(c)
        # first utterance: click at its word
        upload(c, sid, "a1", u1, events=[click("k1", word_t(u1, 0), "s1")])
        assert links_for(c, sid, "a1")[0]["item"] == "s1"
        # second utterance starts right after; its "this" falls 1.2 s after the first click
        gap = u1.duration_ms + 200
        meta_shift = T0 + gap
        u2_meta = {
            "client_id": "test",
            "mime": "audio/wav",
            "press_start_local_ms": meta_shift,
            "press_end_local_ms": meta_shift + u2.duration_ms,
            "audio_start_local_ms": meta_shift,
            "clock_offset_ms": 0.0,
            "context": {"mock_script": u2.script_json()},
        }
        r = c.put(
            f"/sessions/{sid}/utterances/a2",
            files={"audio": ("u.wav", u2.to_wav_bytes(), "audio/wav")},
            data={"meta": json.dumps(u2_meta)},
            headers=AUTH,
        )
        assert r.status_code == 201
        (link,) = links_for(c, sid, "a2")
        assert link["item"] is None and link["method"] == "none"
