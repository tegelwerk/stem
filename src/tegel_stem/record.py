"""Record what a partner application sends and what stem answers, as JSON lines.

Started with ``STEM_RECORD_DIR`` (or ``stem serve --record DIR``), stem writes
one file per run holding session creations, utterance upload metadata (not the
audio), event batches and every stream message. A recording of a real session
becomes a conformance fixture: conformance/fixtures/<app>/ holds such files,
and tests/test_conformance_fixtures.py replays them against the current code.
"""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from typing import Any


class Recorder:
    def __init__(self, folder: str | Path) -> None:
        self.folder = Path(folder).expanduser()
        self.folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        self.path = self.folder / f"stem-record-{stamp}.jsonl"
        self._lock = threading.Lock()

    def write(self, kind: str, data: dict[str, Any], session_id: str | None = None) -> None:
        line = {"kind": kind, "session_id": session_id, "wall_ms": time.time() * 1000, "data": data}
        with self._lock, self.path.open("a") as f:
            f.write(json.dumps(line, default=str) + "\n")
