"""Replay recorded partner-application sessions (conformance/fixtures/<app>/*.jsonl).

Each fixture is a stem recording (STEM_RECORD_DIR): what the application sent
and every stream message stem answered with. Two checks per fixture:

1. Every request and message matches the contract v0 schemas.
2. Replaying the requests against the current code gives the same links and
   clauses for every utterance (word, item, method, event type), which is what
   proef turns into annotations and edits.

The transcript is replayed exactly: the words of the recorded transcript message
drive the mock transcriber, so a recording made with Whisper replays without it.

A deliberate change to grounding that alters these results needs the fixture
regenerated (conformance/make_proef_fixture.py, or a new recording) in the
same pull request, and a note for proef.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tegel_stem.api.app import create_app
from tegel_stem.config import Settings
from tegel_stem.contract import problems
from tegel_stem.store import MemoryStore

FIXTURES = sorted((Path(__file__).parents[1] / "conformance" / "fixtures").glob("*/*.jsonl"))
AUTH = {"Authorization": "Bearer dev"}


def _lines(path: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in path.read_text().splitlines() if x.strip()]


def _key(links: dict[str, Any]) -> dict[str, Any]:
    return {
        "links": [
            (
                x["word_index"],
                x["word"],
                x["item"],
                x["method"],
                x.get("event_type"),
                json.dumps(x.get("locus"), sort_keys=True),
            )
            for x in links["links"]
        ],  # fmt: skip
        "clauses": [(c["text"], c["links"]) for c in links.get("clauses", [])],
    }


def test_there_are_proef_and_viewer_fixtures() -> None:
    assert {"proef", "spectral-viewer"} <= {p.parent.name for p in FIXTURES}


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_fixture_conforms(path: Path) -> None:
    from tegel_stem.conformance import check_recording

    rep = check_recording(_lines(path))
    assert rep["ok"], rep["findings"]
    if path.parent.name == "spectral-viewer":
        assert rep["level"] == 2 and rep["counts"]["located"] > 0


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_fixture_matches_schemas(path: Path) -> None:
    found = []
    for n, line in enumerate(_lines(path), 1):
        kind, data = line["kind"], line["data"]
        if kind == "session":
            checks = [("session-create", data["request"]), ("session", data["reply"])]
        elif kind == "utterance":
            checks = [("utterance-meta", data["meta"])]
        elif kind == "events":
            checks = [("event-batch", data)]
        elif kind == "layer":
            checks = [("layer", data)]
        else:
            checks = [("message", data)]
        for schema, record in checks:
            found += [f"line {n} ({schema}): {p}" for p in problems(schema, record)]
    assert not found, "\n".join(found)


@pytest.mark.parametrize("path", FIXTURES, ids=lambda p: f"{p.parent.name}/{p.name}")
def test_fixture_replays_to_same_links(path: Path) -> None:
    lines = _lines(path)
    recorded: dict[str, dict[str, Any]] = {}
    transcripts: dict[str, dict[str, Any]] = {}
    for line in lines:
        m = line["data"]
        if line["kind"] == "message" and m["type"] == "links":
            recorded[m["utterance_id"]] = _key(m["links"])  # the last version wins
        if line["kind"] == "message" and m["type"] == "transcript":
            transcripts[m["utterance"]["utterance_id"]] = m["transcript"]

    app = create_app(
        Settings(transcriber="mock", warmup=False, refine_onsets=False), store=MemoryStore()
    )
    replayed: dict[str, dict[str, Any]] = {}
    app.state.pipeline.hub.tap = lambda sid, m: (
        replayed.__setitem__(m["utterance_id"], _key(m["links"])) if m["type"] == "links" else None
    )
    with TestClient(app) as c:
        for line in lines:
            kind, data, sid = line["kind"], line["data"], line["session_id"]
            if kind == "session":
                req = {**data["request"], "session_id": sid}
                assert c.post("/sessions", headers=AUTH, json=req).status_code == 201
            elif kind == "layer":
                url = f"/sessions/{sid}/layers/{data['layer_id']}"
                assert c.put(url, headers=AUTH, json=data).status_code in (200, 201)
            elif kind == "events":
                assert c.post(f"/sessions/{sid}/events", headers=AUTH, json=data).status_code == 200
            elif kind == "utterance":
                uid, meta = data["utterance_id"], json.loads(json.dumps(data["meta"]))
                tr = transcripts.get(uid)
                if tr is not None:  # replay the recorded words exactly
                    words = [
                        {"word": w["word"], "start_ms": w["start_ms"], "end_ms": w["end_ms"]}
                        for w in tr["words"]
                    ]
                    script = {"text": tr["text"], "words": words}
                    meta.setdefault("context", {})["mock_script"] = json.dumps(script)
                r = c.put(
                    f"/sessions/{sid}/utterances/{uid}",
                    headers=AUTH,
                    files={"audio": (f"{uid}.webm", b"replay", data.get("mime") or "audio/webm")},
                    data={"meta": json.dumps(meta)},
                )
                assert r.status_code in (200, 201), r.text
                deadline = time.time() + 10
                while uid not in replayed and time.time() < deadline:
                    time.sleep(0.02)
        assert c.get("/health").json()["contract"]["mismatches"] == 0

    assert recorded, "fixture holds no links messages"
    for uid, want in recorded.items():
        assert replayed.get(uid) == want, f"utterance {uid}"
