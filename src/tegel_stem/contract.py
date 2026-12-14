"""The application contract: its version, its schemas, and log-only checks.

The contract is what a partner application (proef, a viewer, a toy) may rely
on: endpoints, the reference JS clients, the event and trace format, item
grammars, the result messages and the ``stem:`` annotation vocabulary. It is
written down in docs/contract/v0.md and as JSON Schemas in schemas/v0/.

Within v0 the contract only grows: new optional fields, event types, item
grammars and message types. Nothing is renamed or removed until 1.0.

Incoming records are checked against the schemas in log-only mode: a record
that does not match is stored as before, and the mismatch is logged and
counted (``/health`` reports the count), so a drifting client shows up without
anything breaking.
"""

from __future__ import annotations

import json
import logging
from functools import cache
from pathlib import Path
from typing import Any

CONTRACT_VERSION = "0.2"

# Event types stem knows how to read. Others are accepted and stored; grounding
# uses any event that carries payload.item.
EVENT_TYPES = ("click", "select", "box", "view", "range", "roi", "joint")

# Stream message types sent on /sessions/{id}/stream. Clients ignore types they
# do not know.
MESSAGE_TYPES = ("hello", "pong", "utterance", "transcript", "links", "events", "layer")

log = logging.getLogger("stem.contract")

_HERE = Path(__file__).resolve()
_CANDIDATES = (
    _HERE.parents[2] / "schemas",  # source tree: src/tegel_stem/contract.py -> repo/schemas
    _HERE.parent / "static" / "schemas",  # installed wheel
)


def schema_root() -> Path:
    for c in _CANDIDATES:
        if (c / "v0").is_dir():
            return c
    looked = ", ".join(map(str, _CANDIDATES))
    raise FileNotFoundError(f"stem schemas not found (looked in {looked})")


@cache
def load_schema(name: str, version: str = "v0") -> dict[str, Any]:
    """A schema by file stem, e.g. load_schema("event")."""
    return json.loads((schema_root() / version / f"{name}.schema.json").read_text())


@cache
def _validator(name: str) -> Any:
    try:
        from jsonschema import Draft202012Validator
        from referencing import Registry, Resource
    except ImportError:  # pragma: no cover - jsonschema comes with tiled
        return None
    root = schema_root() / "v0"
    resources = []
    for p in root.glob("*.schema.json"):
        doc = json.loads(p.read_text())
        resources.append((doc["$id"], Resource.from_contents(doc)))
    registry = Registry().with_resources(resources)
    return Draft202012Validator(load_schema(name), registry=registry)


def problems(name: str, record: Any) -> list[str]:
    """Where a record departs from schema ``name``; empty if it matches."""
    v = _validator(name)
    if v is None:
        return []
    out = []
    for e in v.iter_errors(record):
        where = "/".join(str(p) for p in e.absolute_path) or "(root)"
        out.append(f"{where}: {e.message}")
    return out


class Checker:
    """Log-only validation with a running count, reported on /health."""

    def __init__(self) -> None:
        self.checked = 0
        self.mismatches = 0
        self.last: list[str] = []

    def check(self, name: str, record: Any, where: str = "") -> list[str]:
        self.checked += 1
        found = problems(name, record)
        if found:
            self.mismatches += 1
            self.last = [f"{where or name}: {p}" for p in found[:5]]
            for p in self.last:
                log.warning("contract mismatch (%s): %s", name, p)
        return found

    def state(self) -> dict[str, Any]:
        return {
            "version": CONTRACT_VERSION,
            "checked": self.checked,
            "mismatches": self.mismatches,
            "last": self.last,
        }
