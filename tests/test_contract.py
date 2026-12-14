from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from tegel_stem import __version__
from tegel_stem.api.app import memory_app
from tegel_stem.contract import CONTRACT_VERSION, load_schema, problems, schema_root

AUTH = {"Authorization": "Bearer dev"}


def test_version_handshake() -> None:
    c = TestClient(memory_app(transcriber="mock", warmup=False))
    h = c.get("/health").json()
    assert h["contract"]["version"] == CONTRACT_VERSION
    assert not problems("health", h)
    s = c.post("/sessions", headers=AUTH, json={"name": "x", "contract": "0.1"}).json()
    assert s["contract"] == CONTRACT_VERSION and s["client_contract"] == "0.1"
    assert not problems("session", s)
    # A v0.0 client (proef today) declares nothing and gets the same reply shape.
    s0 = c.post("/sessions", headers=AUTH, json={"name": "y"}).json()
    assert s0["client_contract"] is None
    assert (
        c.get(f"/sessions/{s0['session_id']}", headers=AUTH).json()["contract"] == CONTRACT_VERSION
    )


def test_package_version_follows_contract() -> None:
    assert __version__.split(".")[:2] == CONTRACT_VERSION.split(".")


def test_mismatches_are_logged_not_rejected() -> None:
    c = TestClient(memory_app(transcriber="mock", warmup=False))
    sid = c.post("/sessions", headers=AUTH, json={}).json()["session_id"]
    ok = {
        "events": [{"event_id": "a", "type": "click", "t_local_ms": 1.0, "payload": {"item": "s1"}}]
    }
    bad = {
        "events": [{"event_id": "b", "type": "click", "t_local_ms": 2.0, "payload": {"item": 7}}]
    }
    assert c.post(f"/sessions/{sid}/events", headers=AUTH, json=ok).status_code == 200
    assert c.post(f"/sessions/{sid}/events", headers=AUTH, json=bad).status_code == 200
    state = c.get("/health").json()["contract"]
    assert state["checked"] == 2 and state["mismatches"] == 1
    assert "payload/item" in state["last"][0]


def test_unknown_fields_and_event_types_are_accepted() -> None:
    batch = {
        "events": [
            {
                "event_id": "r1",
                "type": "lasso-hover",  # a type stem does not know
                "t_local_ms": 5.0,
                "payload": {"item": "s1", "target": {"layer": "tiled://x"}, "view_group": "g"},
            }
        ],
        "future_field": 1,
    }
    assert not problems("event-batch", batch)


def test_schemas_are_well_formed_and_versioned() -> None:
    from jsonschema import Draft202012Validator

    files = sorted((schema_root() / "v0").glob("*.schema.json"))
    assert len(files) >= 13
    for f in files:
        doc = json.loads(f.read_text())
        Draft202012Validator.check_schema(doc)
        assert doc["$id"].endswith(f"/v0/{f.name}")
        assert doc["x-stem-contract"] == CONTRACT_VERSION
    assert json.loads((schema_root() / "v0" / "stem.jsonld").read_text())["@context"]["stem"]


def test_pydantic_models_and_schemas_agree() -> None:
    """Every field the API models accept is in the schema, so the two cannot drift."""
    from tegel_stem.api import app as api

    pairs = {
        "session-create": api.SessionCreate,
        "session": api.SessionOut,
        "clock": api.ClockOut,
        "utterance-meta": api.UtteranceMeta,
        "event-batch": api.EventBatch,
        "event": api.EventIn,
        "trace": api.TraceIn,
    }
    for name, model in pairs.items():
        props = set(load_schema(name)["properties"])
        missing = set(model.model_fields) - props
        assert not missing, f"{name}: schema lacks {sorted(missing)}"


def test_contract_doc_names_every_schema() -> None:
    doc = (Path(__file__).parents[1] / "docs/contract/v0.md").read_text()
    for f in (schema_root() / "v0").glob("*.schema.json"):
        assert f.name in doc, f.name
