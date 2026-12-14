"""Job queue, transcription workers and the per-session result stream.

Phase 1 runs the queue in-process (asyncio) with N worker tasks; each job runs
the store and the transcriber in threads. The interface is small so a Redis or
Celery queue can replace it later without touching the API.
"""

from __future__ import annotations

import asyncio
import logging
from collections import defaultdict
from collections.abc import Callable
from typing import Any

from fastapi import WebSocket

from tegel_stem.clock import Clock
from tegel_stem.store import TRANSCRIPT_SCHEMA, Store
from tegel_stem.transcribe import Transcriber

log = logging.getLogger("tegel_stem.pipeline")


def _refine(audio: bytes, mime: str | None, words: list[dict[str, Any]], params: dict[str, float]):  # type: ignore[no-untyped-def]  # noqa: E501
    from tegel_stem.onsets import decode_pcm, refine_words

    pcm = decode_pcm(audio, mime)
    if pcm is None:
        return words, {"method": "whisper", "note": "audio not decodable here (ffmpeg missing?)"}
    return refine_words(words, pcm, **params)


def previous_end(store: Store, sid: str, uid: str) -> float | None:
    """End of the latest earlier utterance in the session (server time), if any."""
    me = store.get_utterance(sid, uid)
    start = me.get("press_start_ms")
    if start is None:
        return None
    ends = [
        u["press_end_ms"]
        for u in store.list_utterances(sid)
        if u["utterance_id"] != uid
        and u.get("press_end_ms") is not None
        and u["press_end_ms"] <= start
    ]
    return max(ends) if ends else None


class Hub:
    """Fan-out of JSON messages to the WebSocket clients of each session."""

    def __init__(self) -> None:
        self._clients: dict[str, set[WebSocket]] = defaultdict(set)
        # Optional observer of every published message (the recorder).
        self.tap: Callable[[str, dict[str, Any]], None] | None = None

    def add(self, session_id: str, ws: WebSocket) -> None:
        self._clients[session_id].add(ws)

    def remove(self, session_id: str, ws: WebSocket) -> None:
        self._clients[session_id].discard(ws)

    async def publish(self, session_id: str, message: dict[str, Any]) -> None:
        if self.tap is not None:
            self.tap(session_id, message)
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
        refine_onsets: bool = True,
        warmup: bool = True,
        timing_params: dict[str, float] | None = None,
    ) -> None:
        self.refine_onsets = refine_onsets
        self.timing_params = timing_params or {}
        self.grounding_params: dict[str, float] = {}
        self.warmup = warmup
        self.ready = not warmup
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

    async def _warm(self) -> None:
        """Load the model with a second of silence before taking real work."""
        import io
        import wave

        if self.transcriber is None or self.transcriber.name == "mock":
            self.ready = True
            return
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(16000)
            wf.writeframes(b"\x00\x00" * 16000)
        t0 = self.clock.now_ms()
        try:
            await asyncio.to_thread(
                self.transcriber.transcribe, buf.getvalue(), "audio/wav", None, {}
            )
            log.info("transcriber warm in %.0f ms", self.clock.now_ms() - t0)
        except Exception:
            log.exception("warm-up failed; the first utterance will load the model")
        self.ready = True

    async def _worker(self, i: int) -> None:
        if i == 0 and self.warmup:
            await self._warm()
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
        if self.refine_onsets and record["words"]:
            record["words"], record["timing"] = await asyncio.to_thread(
                _refine, audio, rec.get("mime"), record["words"], self.timing_params
            )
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
        await self.ground(sid, uid, transcript=record)

    async def ground(
        self, sid: str, uid: str, transcript: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Link deictic words to events and pointer trace; store a new links version."""
        from tegel_stem.grounding import DEFAULTS, ground, links_record

        if transcript is None:
            trs = await asyncio.to_thread(self.store.get_transcripts, sid, uid)
            if not trs:
                raise LookupError(f"utterance {uid} has no transcript yet")
            transcript = trs[-1]
        words = transcript.get("words") or []
        # Nothing from before the previous utterance ended may be used: a click
        # made for the last sentence must not be claimed by this one.
        floor = await asyncio.to_thread(previous_end, self.store, sid, uid)
        if words and words[0].get("start_server_ms") is not None:
            t0 = min(w["start_server_ms"] for w in words) - DEFAULTS["before_ms"]
            t1 = max(w["end_server_ms"] for w in words) + DEFAULTS["after_ms"]
            if floor is not None:
                t0 = max(t0, floor)
            events = await asyncio.to_thread(self.store.list_events, sid, t0, t1)
        else:
            events = []
        trace = await asyncio.to_thread(self.store.get_trace, sid, uid)
        if floor is not None:
            trace = [x for x in trace if x["t_ms"] >= floor]
        links = ground(words, events, trace, self.grounding_params)
        record = links_record(links, self.grounding_params)
        from tegel_stem.clauses import segment

        record["clauses"] = segment(words, record["links"])
        record.update(
            {
                "not_before_ms": floor,
                "utterance_id": uid,
                "transcript_version": transcript.get("version"),
                "n_events": len(events),
                "n_trace": len(trace),
                "created_ms": self.clock.now_ms(),
            }
        )
        record["version"] = await asyncio.to_thread(self.store.add_links, sid, uid, record)
        await self.hub.publish(sid, {"type": "links", "utterance_id": uid, "links": record})
        return record
