"""Write conformance/fixtures/proef/synthetic.jsonl.

A proef session built from proef's own request shapes (dashboard/src/voice.ts,
and stem's Uploader and EventLogger as proef configures them): session creation
with proef's name and metadata, then three push-to-talk utterances with mock
speech, each carrying the events and pointer trace around the press. Targets
use every item grammar proef writes: a text span selection, a figure click, a
drawn box, and a word under a resting pointer.

The file is a stem recording (STEM_RECORD_DIR), so a recording of a real proef
session (`stem serve --record DIR`, then a few spoken edits) can be dropped in
beside it and is replayed the same way.

    python conformance/make_proef_fixture.py
"""

from __future__ import annotations

import json
import shutil
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from tegel_stem.api.app import create_app
from tegel_stem.config import Settings
from tegel_stem.store import MemoryStore

OUT = Path(__file__).parent / "fixtures" / "proef" / "synthetic.jsonl"
AUTH = {"Authorization": "Bearer dev"}
T0 = 1_765_700_000_000.0  # local clock of the browser, ms
OFFSET = 42.5  # server minus local, from ClockSync


def script(text: str, start: float = 300.0, wpm: float = 150.0) -> dict:
    words, t = [], start
    for tok in text.split():
        dur = 60000 / wpm - 60
        words.append({"word": tok.strip(".,"), "start_ms": t, "end_ms": t + dur})
        t += dur + 60
    return {"text": text, "words": words, "mock": True}


def utterance(n: int, text: str, events: list, trace: list, context: dict) -> dict:
    press = T0 + n * 20_000
    s = script(text)
    ev = []
    for k, (word_index, typ, payload) in enumerate(events):
        w = s["words"][word_index]
        ev.append(
            {
                "event_id": f"ev{n}{k}",
                "type": typ,
                "t_local_ms": press + w["start_ms"] + 40,
                "payload": payload,
                "client_id": "pointer",
            }
        )
    tr = []
    for word_index, item, x, y in trace:  # a resting pointer: 30 Hz for 600 ms
        w = s["words"][word_index]
        for j in range(18):
            tr.append([press + w["start_ms"] - 200 + j * 33.3, x + (j % 3), y + (j % 2), item])
    return {
        "id": f"u{n}",
        "meta": {
            "client_id": "microphone",
            "mime": "audio/webm;codecs=opus",
            "press_start_local_ms": press,
            "press_end_local_ms": press + s["words"][-1]["end_ms"] + 300,
            "audio_start_local_ms": press + 12,
            "clock_offset_ms": OFFSET,
            "clock_rtt_ms": 3.1,
            "context": {**context, "mock_script": json.dumps(s)},
            "events": {"client_id": "pointer", "clock_offset_ms": OFFSET, "events": ev},
            "trace": {"client_id": "pointer", "clock_offset_ms": OFFSET, "samples": tr},
        },
    }


UTTERANCES = [
    utterance(
        1,
        "this sentence is too long",
        [
            (
                0,
                "select",
                {
                    "item": "p1/t:120-151",
                    "text": "a sentence that runs on",
                    "page": 1,
                    "source": "main.pdf",
                },
            )
        ],
        [],
        {"selection": {"page": 1, "text": "a sentence that runs on"}},
    ),
    utterance(
        2,
        "this figure should be wider and this caption is wrong",
        [
            (0, "click", {"item": "p2/fig:1", "x": 310.0, "y": 220.5}),
            (5, "click", {"item": "p2/t:40-58", "x": 300.0, "y": 470.0}),
        ],
        [],
        {"cursor": {"path": "sections/anatomy.tex", "pos": 1820}},
    ),
    utterance(
        3,
        "label this region with the vessel name",
        [
            (
                1,
                "box",
                {
                    "item": "p2/box:72,96.5,200,80",
                    "page": 2,
                    "rect": [72, 96.5, 200, 80],
                    "figure": "fig:1",
                },
            )
        ],
        [],
        {},
    ),
    utterance(
        4,
        "that word should be fibres",
        [],
        [(0, "p1/t:212-218", 150.0, 300.0)],
        {},
    ),
]


def main() -> None:
    tmp = Path(tempfile.mkdtemp())
    app = create_app(
        Settings(transcriber="mock", warmup=False, refine_onsets=False, record_dir=str(tmp)),
        store=MemoryStore(),
    )
    with TestClient(app) as c:
        r = c.post(
            "/sessions",
            headers=AUTH,
            json={
                "session_id": "proef-fixture",
                "name": "proef: anatomy",
                "metadata": {"app": "proef", "project": "anatomy"},
            },
        )
        r.raise_for_status()
        for u in UTTERANCES:
            r = c.put(
                f"/sessions/proef-fixture/utterances/{u['id']}",
                headers=AUTH,
                files={
                    "audio": (f"{u['id']}.webm", b"\x1aE\xdf\xa3 not really webm", "audio/webm")
                },
                data={"meta": json.dumps(u["meta"])},
            )
            r.raise_for_status()
            deadline = time.time() + 10
            while time.time() < deadline:
                got = c.get(f"/sessions/proef-fixture/utterances/{u['id']}", headers=AUTH).json()
                if got["links"]:
                    break
                time.sleep(0.05)
            else:
                raise SystemExit(f"no links for {u['id']}")
    (rec,) = tmp.glob("*.jsonl")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(rec, OUT)
    print(f"wrote {OUT} ({sum(1 for _ in OUT.open())} lines)")


if __name__ == "__main__":
    main()
