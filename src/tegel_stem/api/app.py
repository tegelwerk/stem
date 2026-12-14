"""stem HTTP API: health, sessions, clock, utterances, result stream, mock controls."""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Annotated, Any

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from tegel_stem import __version__
from tegel_stem.clock import Clock, MockClock
from tegel_stem.config import Settings
from tegel_stem.contract import CONTRACT_VERSION, Checker
from tegel_stem.pipeline import Hub, Pipeline
from tegel_stem.record import Recorder
from tegel_stem.store import (
    SESSION_SCHEMA,
    UTTERANCE_SCHEMA,
    MemoryStore,
    SessionExists,
    SessionNotFound,
    Store,
    TiledStore,
    UtteranceNotFound,
)
from tegel_stem.transcribe import MockTranscriber, Transcriber, default_kind, make_transcriber

REPO_ROOT = Path(__file__).resolve().parents[3]
PACKAGE_STATIC = Path(__file__).resolve().parents[1] / "static"  # in an installed wheel


def find_static_root(configured: str = "") -> Path | None:
    """Folder containing toys/ and clients/: setting, then cwd, then the source
    tree, then the copy inside the installed package."""
    candidates = [Path(configured)] if configured else []
    candidates += [Path.cwd(), REPO_ROOT, PACKAGE_STATIC]
    for c in candidates:
        if (c / "toys").is_dir() and (c / "clients").is_dir():
            return c.resolve()
    return None


class OntologyRef(BaseModel):
    name: str
    version: str


class SessionCreate(BaseModel):
    session_id: str | None = Field(
        default=None, description="Client-chosen ID, generated if absent"
    )
    name: str | None = None
    ontology: OntologyRef | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)
    contract: str | None = Field(
        default=None, description="Contract version the client was built for; absent means 0.0"
    )


class SessionOut(BaseModel):
    session_id: str
    name: str | None
    created_ms: float
    created_by: str
    ontology: OntologyRef | None
    metadata: dict[str, Any]
    tiled_uri: str | None
    contract: str = CONTRACT_VERSION
    client_contract: str | None = None


class ClockOut(BaseModel):
    """NTP-style timestamps. t0 is echoed from the client; t1 is when the server
    received the request and t2 when it sent the reply, both in server time (UTC ms)."""

    t0: float | None
    t1: float
    t2: float
    mock: bool


class MockClockIn(BaseModel):
    offset_ms: float | None = None
    drift_ppm: float | None = None
    jitter_ms: float | None = None
    delay_ms: float | None = None


class MockTranscriberIn(BaseModel):
    delay_ms: float | None = None
    noise_ms: float | None = None
    drop_rate: float | None = None
    absorb_pauses: float | None = None


class EventIn(BaseModel):
    event_id: str
    type: str
    t_local_ms: float
    payload: dict[str, Any] = Field(default_factory=dict)
    client_id: str | None = None


class EventBatch(BaseModel):
    client_id: str | None = None
    clock_offset_ms: float | None = Field(
        default=None, description="Server minus local for the client that made these events"
    )
    events: list[EventIn]


class TraceIn(BaseModel):
    client_id: str | None = None
    clock_offset_ms: float | None = None
    # [t_local_ms, x, y, item] or [t_local_ms, x, y, item, locus] per sample
    samples: list[list[Any]] = Field(default_factory=list)


class LayerIn(BaseModel):
    """A layer declaration (schemas/v0/layer.schema.json). Fields beyond these are kept."""

    model_config = {"extra": "allow"}

    layer_id: str | None = Field(default=None, description="Must match the path if given")
    uri: str | None = None
    kind: str
    shape: list[int] = Field(default_factory=list)
    dtype: str | None = None
    axes: list[dict[str, Any]]
    spectral: dict[str, Any] | None = None
    displayed: list[str] | None = None
    pyramid: dict[str, Any] | None = None
    segmentation_version: str | None = None
    derived: dict[str, Any] | None = None
    view_group: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


def correct_events(batch: EventBatch, session_id: str, now_ms: float) -> list[dict[str, Any]]:
    off = batch.clock_offset_ms
    out = []
    for e in batch.events:
        out.append(
            {
                "event_id": e.event_id,
                "session_id": session_id,
                "client_id": e.client_id or batch.client_id,
                "type": e.type,
                "t_local_ms": e.t_local_ms,
                "clock_offset_ms": off,
                "t_ms": e.t_local_ms + off if off is not None else e.t_local_ms,
                "clock_corrected": off is not None,
                "received_ms": now_ms,
                "payload": e.payload,
            }
        )
    return out


def correct_trace(trace: TraceIn) -> list[dict[str, Any]]:
    off = trace.clock_offset_ms or 0.0
    return [
        {
            "t_ms": float(s[0]) + off,
            "x": float(s[1]),
            "y": float(s[2]),
            "item": s[3] if len(s) > 3 else None,
            "locus": s[4] if len(s) > 4 and isinstance(s[4], dict) else None,
        }
        for s in trace.samples
        if len(s) >= 3
    ]


class UtteranceMeta(BaseModel):
    """Sent as the JSON form field 'meta' with each upload."""

    client_id: str | None = None
    mime: str | None = None
    press_start_local_ms: float | None = None
    press_end_local_ms: float | None = None
    audio_start_local_ms: float | None = Field(
        default=None, description="When the recorder actually started (local clock)"
    )
    clock_offset_ms: float | None = Field(
        default=None, description="Server minus local, from the client's clock sync"
    )
    clock_rtt_ms: float | None = None
    context: dict[str, Any] = Field(default_factory=dict)
    # Events and pointer trace around the press (Phase 2), possibly from another
    # device with its own clock offset.
    events: EventBatch | None = None
    trace: TraceIn | None = None


def current_user(
    request: Request,
    authorization: Annotated[str | None, Header()] = None,
    token: Annotated[str | None, Query()] = None,
) -> str:
    """Bearer-token stub: tokens come from settings as token:user pairs.

    A ?token= query parameter is accepted too, for <audio src> and WebSockets,
    which cannot set headers.
    """
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization.split(" ", 1)[1].strip()
    if not token:
        raise HTTPException(401, "missing bearer token")
    user: str | None = request.app.state.tokens.get(token)
    if user is None:
        raise HTTPException(401, "unknown token")
    return user


User = Annotated[str, Depends(current_user)]


def create_app(
    settings: Settings | None = None,
    store: Store | None = None,
    clock: Clock | None = None,
    transcriber: Transcriber | None = None,
) -> FastAPI:
    settings = settings or Settings()
    if store is None:
        store = TiledStore(settings.tiled_uri, settings.tiled_api_key, settings.tiled_root)
    if clock is None:
        clock = (
            MockClock.from_spec(settings.mock_clock)
            if (settings.mock or settings.mock_clock)
            else Clock()
        )
    tokens = settings.token_map()
    if transcriber is None:
        kind = settings.transcriber or default_kind()
        transcriber = make_transcriber(
            kind,
            model=settings.whisper_model,
            device=settings.whisper_device,
            compute_type=settings.whisper_compute_type,
            mock_delay_ms=settings.mock_transcribe_delay_ms,
            mock_noise_ms=settings.mock_transcribe_noise_ms,
            mock_drop_rate=settings.mock_transcribe_drop_rate,
            mock_absorb_pauses=settings.mock_transcribe_absorb_pauses,
        )
    from tegel_stem import calibration

    timing, timing_source = calibration.timing_params(
        transcriber.name, transcriber.model, settings.calibration or None
    )
    hub = Hub()
    pipeline = Pipeline(
        store,
        transcriber,
        hub,
        clock,
        prompt=settings.transcribe_prompt or None,
        workers=settings.workers,
        refine_onsets=settings.refine_onsets,
        warmup=settings.warmup,
        timing_params=timing,
    )

    @asynccontextmanager
    async def lifespan(app: FastAPI):  # type: ignore[no-untyped-def]
        await pipeline.start()
        yield
        await pipeline.stop()

    app = FastAPI(title="stem", version=__version__, lifespan=lifespan)
    app.state.settings = settings
    app.state.pipeline = pipeline
    app.state.transcriber = transcriber
    app.state.store = store
    app.state.clock = clock
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.tokens = tokens
    checker = Checker()
    app.state.contract = checker
    recorder = Recorder(settings.record_dir) if settings.record_dir else None
    app.state.recorder = recorder
    if recorder:
        hub.tap = lambda sid, msg: recorder.write("message", msg, sid)
    static_root = find_static_root(settings.static_root) if settings.serve_toys else None
    app.state.static_root = static_root

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "contract": checker.state(),
            "store": type(store).__name__,
            "store_ok": store.ping(),
            "mock": isinstance(clock, MockClock),
            "static_root": str(static_root) if static_root else None,
            "transcriber": {
                "backend": transcriber.name,
                "model": transcriber.model,
                "ready": pipeline.ready,
            },
            "timing": {
                "refine_onsets": settings.refine_onsets,
                "source": timing_source,
                "params": timing,
            },
            "queue": pipeline.queue.qsize(),
        }

    @app.get("/", response_class=HTMLResponse)
    def index() -> str:
        toys = (
            sorted(p.name for p in (static_root / "toys").iterdir() if p.is_dir())
            if static_root
            else []
        )
        items = "".join(f'<li><a href="/toys/{t}/">{t}</a></li>' for t in toys)
        note = (
            items
            or "<li>No toys found. Run from the repository folder or set STEM_STATIC_ROOT.</li>"
        )
        return f"<!doctype html><title>stem</title><h1>stem {__version__}</h1><ul>{note}</ul>"

    @app.post("/sessions", response_model=SessionOut, status_code=201)
    def create_session(body: SessionCreate, user: User) -> SessionOut:
        session_id = body.session_id or str(uuid.uuid4())
        record: dict[str, Any] = {
            "schema": SESSION_SCHEMA,
            "session_id": session_id,
            "name": body.name,
            "created_ms": clock.now_ms(),
            "created_by": user,
            "ontology": body.ontology.model_dump() if body.ontology else None,
            "metadata": body.metadata,
            "clients": [],
            "client_contract": body.contract,
        }
        try:
            store.create_session(session_id, record)
        except SessionExists as e:
            raise HTTPException(409, f"session {session_id} exists") from e
        out = _session_out(record, store.session_uri(session_id))
        if recorder:
            recorder.write(
                "session",
                {"request": body.model_dump(), "reply": out.model_dump()},
                session_id,
            )
        return out

    @app.get("/sessions", response_model=list[str])
    def list_sessions(user: User) -> list[str]:
        return store.list_sessions()

    @app.get("/sessions/{session_id}", response_model=SessionOut)
    def get_session(session_id: str, user: User) -> SessionOut:
        try:
            record = store.get_session(session_id)
        except SessionNotFound as e:
            raise HTTPException(404, f"session {session_id} not found") from e
        return _session_out(record, store.session_uri(session_id))

    @app.get("/sessions/{session_id}/clock", response_model=ClockOut)
    async def session_clock(
        session_id: str, user: User, t0: Annotated[float | None, Query()] = None
    ) -> ClockOut:
        # The session is not looked up on every ping: clock pings must be cheap.
        return await _clock_reply(clock, t0)

    @app.get("/clock", response_model=ClockOut)
    async def global_clock(t0: Annotated[float | None, Query()] = None) -> ClockOut:
        return await _clock_reply(clock, t0)

    # Utterances

    @app.put("/sessions/{session_id}/utterances/{utterance_id}")
    async def put_utterance(
        session_id: str,
        utterance_id: str,
        user: User,
        audio: Annotated[UploadFile, File()],
        meta: Annotated[str, Form()] = "{}",
    ) -> JSONResponse:
        try:
            raw_meta = json.loads(meta or "{}")
            m = UtteranceMeta.model_validate(raw_meta)
        except Exception as e:
            raise HTTPException(422, f"bad meta: {e}") from e
        checker.check("utterance-meta", raw_meta, f"utterance {utterance_id}")
        _check_id(utterance_id)
        data = await audio.read()
        if not data:
            raise HTTPException(422, "empty audio")
        off = m.clock_offset_ms

        def corr(t: float | None) -> float | None:
            return None if t is None or off is None else t + off

        record: dict[str, Any] = {
            "schema": UTTERANCE_SCHEMA,
            "utterance_id": utterance_id,
            "session_id": session_id,
            "speaker": user,
            "client_id": m.client_id,
            "mime": m.mime or audio.content_type,
            "bytes": len(data),
            "press_start_local_ms": m.press_start_local_ms,
            "press_end_local_ms": m.press_end_local_ms,
            "audio_start_local_ms": m.audio_start_local_ms,
            "clock_offset_ms": off,
            "clock_rtt_ms": m.clock_rtt_ms,
            "press_start_ms": corr(m.press_start_local_ms),
            "press_end_ms": corr(m.press_end_local_ms),
            "audio_start_ms": corr(m.audio_start_local_ms),
            "received_ms": clock.now_ms(),
            "status": "queued",
            "context": m.context,
            "n_events": len(m.events.events) if m.events else 0,
            "n_trace": len(m.trace.samples) if m.trace else 0,
        }
        try:
            stored, created = await asyncio.to_thread(
                store.put_utterance, session_id, utterance_id, record, data
            )
        except SessionNotFound as e:
            raise HTTPException(404, f"session {session_id} not found") from e
        if recorder and created:
            recorder.write(
                "utterance",
                {"utterance_id": utterance_id, "mime": audio.content_type, "meta": raw_meta},
                session_id,
            )
        if created:
            if m.events and m.events.events:
                evs = correct_events(m.events, session_id, clock.now_ms())
                await asyncio.to_thread(store.add_events, session_id, evs)
            if m.trace and m.trace.samples:
                await asyncio.to_thread(
                    store.put_trace, session_id, utterance_id, correct_trace(m.trace)
                )
            await hub.publish(session_id, {"type": "utterance", "utterance": stored})
            await pipeline.submit(session_id, utterance_id, audio=data, record=stored)
        stored["tiled_uri"] = store.utterance_uri(session_id, utterance_id)
        return JSONResponse(stored, status_code=201 if created else 200)

    @app.get("/sessions/{session_id}/utterances")
    async def list_utterances(session_id: str, user: User) -> list[dict[str, Any]]:
        try:
            utts = await asyncio.to_thread(store.list_utterances, session_id)
        except SessionNotFound as e:
            raise HTTPException(404, f"session {session_id} not found") from e
        return sorted(utts, key=lambda u: u.get("received_ms") or 0)

    @app.get("/sessions/{session_id}/utterances/{utterance_id}")
    async def get_utterance(session_id: str, utterance_id: str, user: User) -> dict[str, Any]:
        try:
            rec = await asyncio.to_thread(store.get_utterance, session_id, utterance_id)
            trs = await asyncio.to_thread(store.get_transcripts, session_id, utterance_id)
            links = await asyncio.to_thread(store.get_links, session_id, utterance_id)
        except (SessionNotFound, UtteranceNotFound) as e:
            raise HTTPException(404, str(e)) from e
        rec["tiled_uri"] = store.utterance_uri(session_id, utterance_id)
        return {"utterance": rec, "transcripts": trs, "links": links}

    @app.get("/sessions/{session_id}/utterances/{utterance_id}/trace")
    async def get_trace(session_id: str, utterance_id: str, user: User) -> list[dict[str, Any]]:
        try:
            return await asyncio.to_thread(store.get_trace, session_id, utterance_id)
        except (SessionNotFound, UtteranceNotFound) as e:
            raise HTTPException(404, str(e)) from e

    @app.post("/sessions/{session_id}/utterances/{utterance_id}/ground")
    async def reground(session_id: str, utterance_id: str, user: User) -> dict[str, Any]:
        """Run grounding again on the latest transcript, e.g. after late events."""
        try:
            return await pipeline.ground(session_id, utterance_id)
        except (SessionNotFound, UtteranceNotFound) as e:
            raise HTTPException(404, str(e)) from e
        except LookupError as e:
            raise HTTPException(409, str(e)) from e

    # Events

    @app.post("/sessions/{session_id}/events")
    async def post_events(session_id: str, batch: EventBatch, user: User) -> dict[str, Any]:
        checker.check("event-batch", batch.model_dump(exclude_unset=True), "events")
        if recorder:
            recorder.write("events", batch.model_dump(exclude_unset=True), session_id)
        evs = correct_events(batch, session_id, clock.now_ms())
        try:
            new = await asyncio.to_thread(store.add_events, session_id, evs)
        except SessionNotFound as e:
            raise HTTPException(404, f"session {session_id} not found") from e
        await hub.publish(session_id, {"type": "events", "n": new})
        return {"received": len(evs), "new": new}

    @app.get("/sessions/{session_id}/events")
    async def get_events(
        session_id: str,
        user: User,
        t0: Annotated[float | None, Query()] = None,
        t1: Annotated[float | None, Query()] = None,
    ) -> list[dict[str, Any]]:
        try:
            return await asyncio.to_thread(store.list_events, session_id, t0, t1)
        except SessionNotFound as e:
            raise HTTPException(404, f"session {session_id} not found") from e

    # Layers (Phase 4): what each view shows

    @app.put("/sessions/{session_id}/layers/{layer_id}")
    async def put_layer(session_id: str, layer_id: str, body: LayerIn, user: User) -> JSONResponse:
        _check_layer_id(layer_id)
        if body.layer_id not in (None, layer_id):
            raise HTTPException(422, f"layer_id {body.layer_id} does not match the path")
        raw = {**body.model_dump(exclude_none=True), "layer_id": layer_id}
        checker.check("layer", raw, f"layer {layer_id}")
        record = {**raw, "declared_ms": clock.now_ms(), "declared_by": user}
        try:
            before = await asyncio.to_thread(store.get_layer_versions, session_id, layer_id)
            version = await asyncio.to_thread(store.put_layer, session_id, layer_id, record)
        except SessionNotFound as e:
            raise HTTPException(404, f"session {session_id} not found") from e
        created = version > (before[-1]["version"] if before else 0)
        stored = (await asyncio.to_thread(store.get_layer_versions, session_id, layer_id))[-1]
        if created:
            if recorder:
                recorder.write("layer", raw, session_id)
            await hub.publish(session_id, {"type": "layer", "layer": stored})
        return JSONResponse(stored, status_code=201 if created else 200)

    @app.get("/sessions/{session_id}/layers")
    async def list_layers(session_id: str, user: User) -> list[dict[str, Any]]:
        try:
            return await asyncio.to_thread(store.list_layers, session_id)
        except SessionNotFound as e:
            raise HTTPException(404, f"session {session_id} not found") from e

    @app.get("/sessions/{session_id}/layers/{layer_id}")
    async def get_layer(session_id: str, layer_id: str, user: User) -> dict[str, Any]:
        try:
            versions = await asyncio.to_thread(store.get_layer_versions, session_id, layer_id)
        except SessionNotFound as e:
            raise HTTPException(404, f"session {session_id} not found") from e
        if not versions:
            raise HTTPException(404, f"layer {layer_id} not declared")
        return {**versions[-1], "versions": len(versions)}

    @app.get("/sessions/{session_id}/conformance")
    async def conformance(session_id: str, user: User) -> dict[str, Any]:
        """Replay the session's view states and loci against its declared layers."""
        from tegel_stem.conformance import check

        def gather() -> dict[str, Any]:
            events = store.list_events(session_id)
            layers = store.list_layers(session_id)
            traces = {
                u["utterance_id"]: store.get_trace(session_id, u["utterance_id"])
                for u in store.list_utterances(session_id)
            }
            return check(events, layers, traces)

        try:
            return await asyncio.to_thread(gather)
        except SessionNotFound as e:
            raise HTTPException(404, f"session {session_id} not found") from e

    @app.get("/sessions/{session_id}/utterances/{utterance_id}/audio")
    async def get_audio(session_id: str, utterance_id: str, user: User) -> Response:
        try:
            rec = await asyncio.to_thread(store.get_utterance, session_id, utterance_id)
            data = await asyncio.to_thread(store.get_audio, session_id, utterance_id)
        except (SessionNotFound, UtteranceNotFound) as e:
            raise HTTPException(404, str(e)) from e
        mime = (rec.get("mime") or "application/octet-stream").split(";")[0]
        return Response(data, media_type=mime)

    @app.post("/sessions/{session_id}/utterances/{utterance_id}/transcribe", status_code=202)
    async def retranscribe(session_id: str, utterance_id: str, user: User) -> dict[str, Any]:
        try:
            rec = await asyncio.to_thread(
                store.update_utterance, session_id, utterance_id, {"status": "queued"}
            )
        except (SessionNotFound, UtteranceNotFound) as e:
            raise HTTPException(404, str(e)) from e
        await pipeline.submit(session_id, utterance_id)
        return rec

    @app.websocket("/sessions/{session_id}/stream")
    async def stream(ws: WebSocket, session_id: str, token: str | None = None) -> None:
        if token is None or token not in tokens:
            await ws.close(code=4401)
            return
        await ws.accept()
        hub.add(session_id, ws)
        await ws.send_json({"type": "hello", "session_id": session_id, "server_ms": clock.now_ms()})
        try:
            while True:
                msg = await ws.receive_text()
                if msg == "ping":
                    await ws.send_json({"type": "pong", "server_ms": clock.now_ms()})
        except WebSocketDisconnect:
            pass
        finally:
            hub.remove(session_id, ws)

    # Mock controls, only when the clock is a MockClock.
    if isinstance(clock, MockClock):
        mock_clock = clock

        @app.get("/mock/clock")
        def get_mock_clock() -> dict[str, float]:
            return mock_clock.state()

        @app.put("/mock/clock")
        def set_mock_clock(body: MockClockIn, user: User) -> dict[str, float]:
            mock_clock.configure(**body.model_dump(exclude_none=True))
            return mock_clock.state()

    if isinstance(transcriber, MockTranscriber):
        mock_tr = transcriber

        @app.get("/mock/transcriber")
        def get_mock_transcriber() -> dict[str, float]:
            return mock_tr.state()

        @app.put("/mock/transcriber")
        def set_mock_transcriber(body: MockTranscriberIn, user: User) -> dict[str, float]:
            mock_tr.configure(**body.model_dump(exclude_none=True))
            return mock_tr.state()

    if static_root is not None:
        for prefix, rel in (("/toys", "toys"), ("/clients", "clients")):
            app.mount(prefix, StaticFiles(directory=static_root / rel, html=True), name=rel)

    return app


def _check_layer_id(layer_id: str) -> None:
    from tegel_stem.items import LAYER

    if not re.fullmatch(LAYER, layer_id):
        raise HTTPException(
            422, "layer id must start with a letter: 1-64 letters, digits, _ . or -"
        )


def _check_id(utterance_id: str) -> None:
    if (
        not utterance_id
        or len(utterance_id) > 64
        or not all(c.isalnum() or c in "-_" for c in utterance_id)
    ):
        raise HTTPException(422, "utterance id must be 1-64 letters, digits, - or _")


async def _clock_reply(clock: Clock, t0: float | None) -> ClockOut:
    await clock.response_delay()
    t1 = clock.now_ms()
    t2 = clock.now_ms()
    await clock.response_delay()
    return ClockOut(t0=t0, t1=t1, t2=t2, mock=isinstance(clock, MockClock))


def _session_out(record: dict[str, Any], uri: str | None) -> SessionOut:
    return SessionOut(
        session_id=record["session_id"],
        name=record.get("name"),
        created_ms=record["created_ms"],
        created_by=record["created_by"],
        ontology=record.get("ontology"),
        metadata=record.get("metadata") or {},
        tiled_uri=uri,
        client_contract=record.get("client_contract"),
    )


def memory_app(**settings_overrides: Any) -> FastAPI:
    """App with an in-memory store, for tests and Tiled-free demos."""
    return create_app(Settings(**settings_overrides), store=MemoryStore())
