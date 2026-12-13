from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from tegel_stem.api.app import create_app, memory_app
from tegel_stem.clock import MockClock
from tegel_stem.config import Settings
from tegel_stem.store import MemoryStore, TiledStore

from .conftest import AUTH


@pytest.fixture
def client() -> TestClient:
    return TestClient(memory_app(serve_toys=False))


def test_health(client: TestClient) -> None:
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["store_ok"] is True


def test_auth_required(client: TestClient) -> None:
    assert client.post("/sessions", json={}).status_code == 401
    bad = {"Authorization": "Bearer nope"}
    assert client.post("/sessions", json={}, headers=bad).status_code == 401


def test_session_roundtrip(client: TestClient) -> None:
    r = client.post(
        "/sessions",
        json={"name": "first", "ontology": {"name": "coco", "version": "1"}},
        headers=AUTH,
    )
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["created_by"] == "dev-user"
    assert s["ontology"] == {"name": "coco", "version": "1"}
    r2 = client.get(f"/sessions/{s['session_id']}", headers=AUTH)
    assert r2.json() == s
    assert s["session_id"] in client.get("/sessions", headers=AUTH).json()


def test_client_chosen_id_and_conflict(client: TestClient) -> None:
    body = {"session_id": "fixed-id"}
    assert client.post("/sessions", json=body, headers=AUTH).status_code == 201
    assert client.post("/sessions", json=body, headers=AUTH).status_code == 409
    assert client.get("/sessions/missing", headers=AUTH).status_code == 404


def test_clock_echo(client: TestClient) -> None:
    r = client.get("/sessions/x/clock", params={"t0": 123.5}, headers=AUTH)
    body = r.json()
    assert body["t0"] == 123.5
    assert body["t2"] >= body["t1"]
    assert body["mock"] is False


def test_mock_clock_endpoints() -> None:
    virtual = [1_000_000.0]
    clock = MockClock(offset_ms=500, base=lambda: virtual[0])
    app = create_app(Settings(serve_toys=False), store=MemoryStore(), clock=clock)
    c = TestClient(app)
    t = c.get("/clock").json()
    assert t["t1"] == 1_000_500.0 and t["mock"] is True
    r = c.put("/mock/clock", json={"offset_ms": -200, "jitter_ms": 0}, headers=AUTH)
    assert r.json()["offset_ms"] == -200
    assert c.get("/clock").json()["t1"] == 999_800.0
    assert c.put("/mock/clock", json={"offset_ms": 1}).status_code == 401


def test_mock_endpoints_absent_without_mock(client: TestClient) -> None:
    assert client.get("/mock/clock").status_code == 404


@pytest.mark.tiled
def test_sessions_in_tiled(tiled_server) -> None:
    uri, key = tiled_server
    root = f"stem-test-{uuid.uuid4().hex[:8]}"
    store = TiledStore(uri, key, root=root)
    app = create_app(Settings(serve_toys=False), store=store)
    c = TestClient(app)
    r = c.post("/sessions", json={"name": "tiled", "metadata": {"k": [1, 2]}}, headers=AUTH)
    assert r.status_code == 201, r.text
    s = r.json()
    assert s["tiled_uri"].endswith(f"/{root}/sessions/{s['session_id']}")

    # Read back directly through Tiled, not through stem.
    from tiled.client import from_uri

    node = from_uri(uri, api_key=key)[root]["sessions"][s["session_id"]]
    assert node.metadata["stem"]["name"] == "tiled"
    assert "stem-session" in str(node.specs)
    dup = c.post("/sessions", json={"session_id": s["session_id"]}, headers=AUTH)
    assert dup.status_code == 409

    # A second store instance sees the same sessions (layout is reused, not recreated).
    again = TiledStore(uri, key, root=root)
    assert s["session_id"] in again.list_sessions()
    assert again.get_session(s["session_id"])["metadata"] == {"k": [1, 2]}


def test_toys_served_from_cwd(tmp_path, monkeypatch) -> None:
    (tmp_path / "toys" / "demo").mkdir(parents=True)
    (tmp_path / "toys" / "demo" / "index.html").write_text("<p>demo</p>")
    (tmp_path / "clients").mkdir()
    monkeypatch.chdir(tmp_path)
    c = TestClient(create_app(Settings(), store=MemoryStore()))
    assert c.get("/health").json()["static_root"] == str(tmp_path.resolve())
    assert "demo" in c.get("/").text
    assert c.get("/toys/demo/").text == "<p>demo</p>"


def test_toys_from_setting(tmp_path) -> None:
    (tmp_path / "toys").mkdir()
    (tmp_path / "clients").mkdir()
    s = Settings(static_root=str(tmp_path))
    assert create_app(s, store=MemoryStore()).state.static_root == tmp_path.resolve()
