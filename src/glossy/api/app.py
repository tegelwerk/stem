"""GLOSSY HTTP API (Phase 0: health, sessions, clock, mock controls)."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from glossy import __version__
from glossy.clock import Clock, MockClock
from glossy.config import Settings
from glossy.store import (
    SESSION_SCHEMA,
    MemoryStore,
    SessionExists,
    SessionNotFound,
    Store,
    TiledStore,
)

REPO_ROOT = Path(__file__).resolve().parents[3]


def find_static_root(configured: str = "") -> Path | None:
    """Folder containing toys/ and clients/: setting, then cwd, then the source tree."""
    candidates = [Path(configured)] if configured else []
    candidates += [Path.cwd(), REPO_ROOT]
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


class SessionOut(BaseModel):
    session_id: str
    name: str | None
    created_ms: float
    created_by: str
    ontology: OntologyRef | None
    metadata: dict[str, Any]
    tiled_uri: str | None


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


def current_user(request: Request, authorization: Annotated[str | None, Header()] = None) -> str:
    """Phase 0 bearer-token stub: tokens come from settings as token:user pairs."""
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "missing bearer token")
    token = authorization.split(" ", 1)[1].strip()
    user: str | None = request.app.state.tokens.get(token)
    if user is None:
        raise HTTPException(401, "unknown token")
    return user


User = Annotated[str, Depends(current_user)]


def create_app(
    settings: Settings | None = None,
    store: Store | None = None,
    clock: Clock | None = None,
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

    app = FastAPI(title="GLOSSY", version=__version__)
    app.state.settings = settings
    app.state.store = store
    app.state.clock = clock
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.state.tokens = tokens
    static_root = find_static_root(settings.static_root) if settings.serve_toys else None
    app.state.static_root = static_root

    @app.get("/health")
    def health() -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "store": type(store).__name__,
            "store_ok": store.ping(),
            "mock": isinstance(clock, MockClock),
            "static_root": str(static_root) if static_root else None,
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
            or "<li>No toys found. Run from the repository folder or set GLOSSY_STATIC_ROOT.</li>"
        )
        return f"<!doctype html><title>GLOSSY</title><h1>GLOSSY {__version__}</h1><ul>{note}</ul>"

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
        }
        try:
            store.create_session(session_id, record)
        except SessionExists as e:
            raise HTTPException(409, f"session {session_id} exists") from e
        return _session_out(record, store.session_uri(session_id))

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

    if static_root is not None:
        for prefix, rel in (("/toys", "toys"), ("/clients", "clients")):
            app.mount(prefix, StaticFiles(directory=static_root / rel, html=True), name=rel)

    return app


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
    )


def memory_app(**settings_overrides: Any) -> FastAPI:
    """App with an in-memory store, for tests and Tiled-free demos."""
    return create_app(Settings(**settings_overrides), store=MemoryStore())
