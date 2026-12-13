from __future__ import annotations

import json
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from tegel_stem.api.app import create_app
from tegel_stem.clock import MockClock
from tegel_stem.config import Settings
from tegel_stem.mock import scripted_utterance
from tegel_stem.store import MemoryStore, TiledStore
from tegel_stem.transcribe import MockTranscriber

from .conftest import AUTH

SCRIPT = "this is a cat and that one is a dog"


def make_client(store=None, transcriber=None, clock=None) -> TestClient:
    app = create_app(
        Settings(serve_toys=False),
        store=store or MemoryStore(),
        clock=clock,
        transcriber=transcriber or MockTranscriber(),
    )
    return TestClient(app)


def open_session(c: TestClient) -> str:
    r = c.post("/sessions", json={"name": "phase1"}, headers=AUTH)
    assert r.status_code == 201, r.text
    return r.json()["session_id"]


def upload(c: TestClient, sid: str, uid: str, text: str = SCRIPT, offset: float = 0.0, **kw):
    u = scripted_utterance(text, **kw)
    meta = {
        "client_id": "test",
        "mime": "audio/wav",
        "press_start_local_ms": 1_000_000.0,
        "press_end_local_ms": 1_000_000.0 + u.duration_ms,
        "audio_start_local_ms": 1_000_000.0,
        "clock_offset_ms": offset,
        "context": {"mock_script": u.script_json()},
    }
    r = c.put(
        f"/sessions/{sid}/utterances/{uid}",
        files={"audio": ("u.wav", u.to_wav_bytes(), "audio/wav")},
        data={"meta": json.dumps(meta)},
        headers=AUTH,
    )
    return r, u


def wait_done(c: TestClient, sid: str, uid: str, timeout: float = 10.0) -> dict:
    deadline = time.time() + timeout
    while time.time() < deadline:
        body = c.get(f"/sessions/{sid}/utterances/{uid}", headers=AUTH).json()
        if body["utterance"]["status"] in ("done", "failed"):
            return body
        time.sleep(0.02)
    raise AssertionError("transcription did not finish")


def test_upload_transcribe_roundtrip() -> None:
    with make_client() as c:
        sid = open_session(c)
        uid = str(uuid.uuid4())
        r, u = upload(c, sid, uid, offset=250.0)
        assert r.status_code == 201, r.text
        assert r.json()["press_start_ms"] == 1_000_250.0  # local + offset
        body = wait_done(c, sid, uid)
        assert body["utterance"]["status"] == "done"
        tr = body["transcripts"][-1]
        assert tr["text"] == SCRIPT
        assert [w["word"] for w in tr["words"]] == SCRIPT.split()
        for got, exp in zip(tr["words"], u.words, strict=True):
            assert got["whisper_start_ms"] == exp.start_ms  # as the transcriber reported
            assert abs(got["start_ms"] - exp.start_ms) <= 10  # refined to 10 ms frames
            assert got["start_server_ms"] == 1_000_250.0 + got["start_ms"]
        assert tr["timing"]["method"] == "energy-onset"
        assert tr["backend"] == "mock" and tr["version"] == 1


def test_duplicate_upload_is_idempotent() -> None:
    with make_client() as c:
        sid = open_session(c)
        uid = "dup-1"
        r1, _ = upload(c, sid, uid)
        r2, _ = upload(c, sid, uid, text="something else entirely")
        assert (r1.status_code, r2.status_code) == (201, 200)
        assert r2.json()["received_ms"] == r1.json()["received_ms"]
        wait_done(c, sid, uid)
        body = c.get(f"/sessions/{sid}/utterances/{uid}", headers=AUTH).json()
        assert len(body["transcripts"]) == 1
        assert body["transcripts"][0]["text"] == SCRIPT
        assert len(c.get(f"/sessions/{sid}/utterances", headers=AUTH).json()) == 1


def test_audio_roundtrip_and_token_query() -> None:
    with make_client() as c:
        sid = open_session(c)
        r, u = upload(c, sid, "a1")
        audio = c.get(f"/sessions/{sid}/utterances/a1/audio", params={"token": "dev"})
        assert audio.status_code == 200
        assert audio.content == u.to_wav_bytes()
        assert audio.headers["content-type"] == "audio/wav"
        assert c.get(f"/sessions/{sid}/utterances/a1/audio").status_code == 401


def test_validation() -> None:
    with make_client() as c:
        sid = open_session(c)
        r = c.put(
            f"/sessions/{sid}/utterances/bad id!",
            files={"audio": ("u.wav", b"x", "audio/wav")},
            headers=AUTH,
        )
        assert r.status_code == 422
        r = c.put(
            f"/sessions/{sid}/utterances/empty",
            files={"audio": ("u.wav", b"", "audio/wav")},
            headers=AUTH,
        )
        assert r.status_code == 422
        r, _ = upload(c, "no-such-session", "x1")
        assert r.status_code == 404


def test_stream_pushes_transcripts() -> None:
    with make_client(transcriber=MockTranscriber(delay_ms=50)) as c:
        sid = open_session(c)
        with c.websocket_connect(f"/sessions/{sid}/stream?token=dev") as ws:
            assert ws.receive_json()["type"] == "hello"
            upload(c, sid, "s1")
            kinds = []
            while True:
                m = ws.receive_json()
                kinds.append((m["type"], m["utterance"]["status"]))
                if m["type"] == "transcript":
                    assert m["transcript"]["text"] == SCRIPT
                    break
        assert kinds == [
            ("utterance", "queued"),
            ("utterance", "processing"),
            ("transcript", "done"),
        ]


def test_stream_rejects_bad_token() -> None:
    from starlette.websockets import WebSocketDisconnect

    with make_client() as c:
        sid = open_session(c)
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect(f"/sessions/{sid}/stream?token=nope") as ws:
                ws.receive_json()


def test_mock_transcriber_faults_and_retranscribe() -> None:
    tr = MockTranscriber()
    with make_client(transcriber=tr, clock=MockClock()) as c:
        sid = open_session(c)
        upload(c, sid, "n1")
        wait_done(c, sid, "n1")
        r = c.put("/mock/transcriber", json={"noise_ms": 40, "drop_rate": 0.3}, headers=AUTH)
        assert r.json() == {
            "delay_ms": 0.0,
            "noise_ms": 40.0,
            "drop_rate": 0.3,
            "absorb_pauses": 0.0,
        }
        assert c.post(f"/sessions/{sid}/utterances/n1/transcribe", headers=AUTH).status_code == 202
        time.sleep(0.05)
        body = wait_done(c, sid, "n1")
        assert len(body["transcripts"]) == 2
        clean, noisy = body["transcripts"]
        assert len(noisy["words"]) < len(clean["words"])
        assert body["utterance"]["transcript_version"] == 2


def test_requeue_after_restart() -> None:
    store = MemoryStore()
    with make_client(store=store, transcriber=MockTranscriber(delay_ms=1500)) as c:
        sid = open_session(c)
        upload(c, sid, "r1")
        time.sleep(0.1)  # the slow worker has picked it up and is still busy
    # The first app is gone; the utterance is stuck in processing.
    assert store.get_utterance(sid, "r1")["status"] in ("queued", "processing")
    with make_client(store=store) as c2:
        body = wait_done(c2, sid, "r1")
        assert body["transcripts"][-1]["text"] == SCRIPT


@pytest.mark.tiled
def test_utterances_in_tiled(tiled_server) -> None:
    uri, key = tiled_server
    store = TiledStore(uri, key, root=f"stem-test-{uuid.uuid4().hex[:8]}")
    with make_client(store=store) as c:
        sid = open_session(c)
        r, u = upload(c, sid, "t1")
        assert r.status_code == 201
        assert r.json()["tiled_uri"].endswith(f"/sessions/{sid}/utterances/t1")
        body = wait_done(c, sid, "t1")
        assert body["transcripts"][-1]["text"] == SCRIPT
        assert upload(c, sid, "t1")[0].status_code == 200
        audio = c.get(f"/sessions/{sid}/utterances/t1/audio", headers=AUTH).content
        assert audio == u.to_wav_bytes()
    # Read back directly through Tiled.
    again = TiledStore(uri, key, root=store._root_key)
    assert again.get_transcripts(sid, "t1")[0]["words"][0]["word"] == "this"


@pytest.mark.parametrize("refine", [True, False])
def test_swallowed_pauses_are_corrected(refine: bool) -> None:
    """Whisper-like timestamps (pauses absorbed into the next word) and the fix."""
    app = create_app(
        Settings(serve_toys=False, refine_onsets=refine),
        store=MemoryStore(),
        transcriber=MockTranscriber(absorb_pauses=1),
    )
    with TestClient(app) as c:
        sid = open_session(c)
        # Long pauses before "that" and "dog", as when pointing between phrases.
        r, u = upload(c, sid, "p1", pauses={5: 700, 9: 500})
        tr = wait_done(c, sid, "p1")["transcripts"][-1]
        errs = [abs(g["start_ms"] - e.start_ms) for g, e in zip(tr["words"], u.words, strict=True)]
        if refine:
            assert max(errs) <= 20, errs
        else:
            assert max(errs) >= 700, errs  # the swallowed pause shows up as a late start
