"""Tiled-backed store.

Layout in Tiled::

    <root>/                     container, spec "glossy-root"
      sessions/                 container
        <session-id>/           container, spec "glossy-session", metadata["glossy"]

Later phases add tables (utterances, events, ...) and audio assets inside each
session container. ``MemoryStore`` implements the same interface in memory, for
unit tests and for running toys without a Tiled server.
"""

from __future__ import annotations

import copy
from typing import Any, Protocol

SESSION_SPEC = "glossy-session"
ROOT_SPEC = "glossy-root"
SESSION_SCHEMA = "glossy/session/0.1"


class SessionExists(Exception):
    pass


class SessionNotFound(Exception):
    pass


class Store(Protocol):
    def create_session(self, session_id: str, metadata: dict[str, Any]) -> dict[str, Any]: ...

    def get_session(self, session_id: str) -> dict[str, Any]: ...

    def list_sessions(self) -> list[str]: ...

    def session_uri(self, session_id: str) -> str | None: ...

    def ping(self) -> bool: ...


class MemoryStore:
    """In-memory store with the same interface as TiledStore."""

    def __init__(self) -> None:
        self._sessions: dict[str, dict[str, Any]] = {}

    def create_session(self, session_id: str, metadata: dict[str, Any]) -> dict[str, Any]:
        if session_id in self._sessions:
            raise SessionExists(session_id)
        self._sessions[session_id] = copy.deepcopy(metadata)
        return copy.deepcopy(metadata)

    def get_session(self, session_id: str) -> dict[str, Any]:
        try:
            return copy.deepcopy(self._sessions[session_id])
        except KeyError as e:
            raise SessionNotFound(session_id) from e

    def list_sessions(self) -> list[str]:
        return list(self._sessions)

    def session_uri(self, session_id: str) -> str | None:
        return None

    def ping(self) -> bool:
        return True


class TiledStore:
    """Store backed by a writable Tiled server."""

    def __init__(self, uri: str, api_key: str | None = None, root: str = "glossy") -> None:
        from tiled.client import from_uri

        self._client = from_uri(uri, api_key=api_key)
        self._root_key = root
        self._sessions = self._ensure_layout()

    def _ensure_layout(self) -> Any:
        client = self._client
        if self._root_key in client:
            root = client[self._root_key]
        else:
            root = client.create_container(
                self._root_key, metadata={"glossy": {"kind": "root"}}, specs=[ROOT_SPEC]
            )
        if "sessions" in root:
            return root["sessions"]
        return root.create_container("sessions", metadata={"glossy": {"kind": "sessions"}})

    def create_session(self, session_id: str, metadata: dict[str, Any]) -> dict[str, Any]:
        from tiled.client.utils import ClientError

        try:
            node = self._sessions.create_container(
                session_id, metadata={"glossy": metadata}, specs=[SESSION_SPEC]
            )
        except ClientError as e:
            if "409" in str(e):
                raise SessionExists(session_id) from e
            raise
        return dict(node.metadata["glossy"])

    def get_session(self, session_id: str) -> dict[str, Any]:
        try:
            node = self._sessions[session_id]
        except KeyError as e:
            raise SessionNotFound(session_id) from e
        return _to_plain(node.metadata["glossy"])

    def list_sessions(self) -> list[str]:
        return list(self._sessions)

    def session_uri(self, session_id: str) -> str | None:
        return f"{self._sessions.uri}/{session_id}"

    def ping(self) -> bool:
        try:
            list(self._client)
            return True
        except Exception:
            return False


def _to_plain(obj: Any) -> Any:
    """Convert Tiled's read-only metadata views to plain dicts and lists."""
    if hasattr(obj, "items"):
        return {k: _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)) or type(obj).__name__ == "ListView":
        return [_to_plain(v) for v in obj]
    return obj
