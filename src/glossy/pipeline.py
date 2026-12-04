"""Job queue, transcription workers and the per-session result stream.

Phase 1 runs the queue in-process (asyncio) with N worker tasks; each job runs
the store and the transcriber in threads. The interface is small so a Redis or
Celery queue can replace it later without touching the API.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from typing import Any

from fastapi import WebSocket

from glossy.clock import Clock
from glossy.store import TRANSCRIPT_SCHEMA, Store
from glossy.transcribe import Transcriber

log = logging.getLogger("glossy.pipeline")


class Hub:
    """Fan-out of JSON messages to the WebSocket clients of each session."""

    def __init__(self) -> None:
        self._clients: dict[str, set[WebSocket]] = defaultdict(set)

    def add(self, session_id: str, ws: WebSocket) -> None:
        self._clients[session_id].add(ws)

    def remove(self, session_id: str, ws: WebSocket) -> None:
        self._clients[session_id].discard(ws)

    async def publish(self, session_id: str, message: dict[str, Any]) -> None:
        dead = []
        for ws in list(self._clients.get(session_id, ())):
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.remove(session_id, ws)


class Pipeline:
    def __init__(
        self,
        store: Store,
        transcriber: Transcriber | None,
        hub: Hub,
        clock: Clock,
        prompt: str | None = None,
        workers: int = 1,
    ) -> None:
        self.store = store
        self.transcriber = transcriber
        self.hub = hub
        self.clock = clock
        self.prompt = prompt
        self.n_workers = workers
        self.queue: asyncio.Queue[tuple[str, str]] = asyncio.Queue()
        self._tasks: list[asyncio.Task[None]] = []
        # Uploaded audio handed straight to the worker, so it is not read back
        # from the store; after a restart the worker falls back to the store.
        self._audio: dict[tuple[str, str], bytes] = {}
        self._records: dict[tuple[str, str], dict[str, Any]] = {}

    async def start(self) -> None:
        self._tasks = [asyncio.create_task(self._worker(i)) for i in range(self.n_workers)]
        await asyncio.to_thread(self._requeue_unfinished)

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)

    def _requeue_unfinished(self) -> None:
        """After a restart, queue utterances that never got a transcript."""
        for sid in self.store.list_sessions():
            try:
                for u in self.store.list_utterances(sid):
                    if u.get("status") in ("queued", "processing"):
                        self.queue.put_nowait((sid, u["utterance_id"]))
            except Exception:  # pragma: no cover - a broken session must not block startup
                log.exception("requeue failed for session %s", sid)

    async def submit(
        self,
        session_id: str,
        utterance_id: str,
        audio: bytes | None = None,
        record: dict[str, Any] | None = None,
    ) -> None:
        if audio is not None:
            self._audio[(session_id, utterance_id)] = audio
        if record is not None:
            self._records[(session_id, utterance_id)] = record
        await self.queue.put((session_id, utterance_id))

    async def join(self) -> None:
        await self.queue.join()

    async def _worker(self, i: int) -> None:
        while True:
            sid, uid = await self.queue.get()
            try:
                await self._process(sid, uid)
            except Exception as e:  # keep the worker alive
                log.exception("transcription failed for %s/%s", sid, uid)
                rec = await asyncio.to_thread(
                    self.store.update_utterance, sid, uid, {"status": "failed", "error": str(e)}
                )
                await self.hub.publish(sid, {"type": "utterance", "utterance": rec})
            finally:
                self.queue.task_done()

    async def _process(self, sid: str, uid: str) -> None:
        if self.transcriber is None:
            raise RuntimeError("no transcriber configured")
        key = (sid, uid)
        rec = self._records.pop(key, None)
        if rec is None:
            rec = await asyncio.to_thread(self.store.get_utterance, sid, uid)
        audio = self._audio.pop(key, None)
        if audio is None:
            audio = await asyncio.to_thread(self.store.get_audio, sid, uid)
        # "processing" is announced but not written to the store: a restart
        # re-queues anything still "queued" there, which covers it.
        started = self.clock.now_ms()
        rec = {**rec, "status": "processing", "started_ms": started}
        await self.hub.publish(sid, {"type": "utterance", "utterance": rec})
        tr = await asyncio.to_thread(
            self.transcriber.transcribe,
            audio,
            rec.get("mime"),
            self.prompt,
            rec.get("context") or {},
        )
        record = tr.to_record()
        record["schema"] = TRANSCRIPT_SCHEMA
        record["utterance_id"] = uid
        # Absolute server times for each word: the press start (server clock) plus
        # the offset of the word within the clip.
        t0 = rec.get("audio_start_ms") or rec.get("press_start_ms")
        record["t0_server_ms"] = t0
        if t0 is not None:
            for w in record["words"]:
                w["start_server_ms"] = t0 + w["start_ms"]
                w["end_server_ms"] = t0 + w["end_ms"]
        record["created_ms"] = self.clock.now_ms()
        version = await asyncio.to_thread(self.store.add_transcript, sid, uid, record)
        record["version"] = version
        rec = await asyncio.to_thread(
            self.store.update_utterance,
            sid,
            uid,
            {
                "status": "done",
                "transcript_version": version,
                "started_ms": started,
                "done_ms": record["created_ms"],
            },
        )
        await self.hub.publish(sid, {"type": "transcript", "utterance": rec, "transcript": record})
