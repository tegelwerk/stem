"""Write conformance/fixtures/spectral-viewer/synthetic.jsonl.

The session comes from stem's own browser clients (conformance/viewer_session.mjs,
run with node): a map of a spectral cube and a spectrum view, four spoken
remarks on a pixel, a band, a region with a band, and a resting pointer. This
script declares the layers, sends the events and the four uploads to stem with
the mock transcriber and the recorder on, and keeps the recording.

    python conformance/make_viewer_fixture.py
"""

from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from fastapi.testclient import TestClient

from tegel_stem.api.app import create_app
from tegel_stem.config import Settings
from tegel_stem.store import MemoryStore

HERE = Path(__file__).parent
OUT = HERE / "fixtures" / "spectral-viewer" / "synthetic.jsonl"
AUTH = {"Authorization": "Bearer dev"}
SID = "viewer-fixture"


def session() -> dict:
    out = subprocess.run(
        ["node", str(HERE / "viewer_session.mjs")], check=True, capture_output=True, text=True
    )
    return json.loads(out.stdout)


def _synced(batch: dict) -> dict:
    return {**batch, "clock_offset_ms": 0.0}  # one machine, one clock


def main() -> None:
    plan = session()
    tmp = Path(tempfile.mkdtemp())
    app = create_app(
        Settings(transcriber="mock", warmup=False, refine_onsets=False, record_dir=str(tmp)),
        store=MemoryStore(),
    )
    with TestClient(app) as c:
        c.post(
            "/sessions",
            headers=AUTH,
            json={"session_id": SID, "name": "spectral viewer", "contract": "0.2",
                  "metadata": {"app": "spectral-cube-toy"}},
        ).raise_for_status()  # fmt: skip
        for layer in plan["layers"]:
            c.put(
                f"/sessions/{SID}/layers/{layer['layer_id']}", headers=AUTH, json=layer
            ).raise_for_status()
        batch = {"client_id": "pointer", "clock_offset_ms": 0.0, "events": plan["events"]}
        c.post(f"/sessions/{SID}/events", headers=AUTH, json=batch).raise_for_status()
        for u in plan["utterances"]:
            meta = {
                "client_id": "microphone",
                "mime": "audio/webm",
                "press_start_local_ms": u["press"],
                "press_end_local_ms": u["end"],
                "audio_start_local_ms": u["press"],
                "clock_offset_ms": 0.0,
                "context": {"mock_script": json.dumps(u["script"])},
                "events": _synced(u["window"]["events"]),
                "trace": _synced(u["window"]["trace"]),
            }
            c.put(
                f"/sessions/{SID}/utterances/{u['id']}",
                headers=AUTH,
                files={"audio": (f"{u['id']}.webm", b"mock", "audio/webm")},
                data={"meta": json.dumps(meta)},
            ).raise_for_status()
            for _ in range(500):
                if c.get(f"/sessions/{SID}/utterances/{u['id']}", headers=AUTH).json()["links"]:
                    break
                time.sleep(0.02)
            else:
                raise SystemExit(f"no links for {u['id']}")
        report = c.get(f"/sessions/{SID}/conformance", headers=AUTH).json()
    (rec,) = tmp.glob("*.jsonl")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(rec, OUT)
    print(f"wrote {OUT}: conformance level {report['level']}, worst {report['worst_px']} px")
    for f in report["findings"]:
        print("  ", f)


if __name__ == "__main__":
    main()
