"""Tiled-backed store.

Layout in Tiled::

    <root>/                         container, spec "glossy-root"
      sessions/                     container
        <session-id>/               container, spec "glossy-session", metadata["glossy"]
          utterances/               container
            <utterance-id>/         container, spec "glossy-utterance", metadata["glossy"]
              audio                 uint8 array: the encoded clip as uploaded; metadata mime
              transcripts/          container
                v1, v2, ...         container, metadata["glossy"] = transcript record

Audio is kept as the uploaded bytes (WebM/Opus, MP4/AAC, WAV) so nothing is lost
in re-encoding. Transcripts are versioned children: reprocessing adds a version.

``MemoryStore`` implements the same interface in memory, for unit tests and for
running toys without a Tiled server.
"""

from __future__ import annotations

import copy
from typing import Any, Protocol

SESSION_SPEC = "glossy-session"
UTTERANCE_SPEC = "glossy-utterance"
ROOT_SPEC = "glossy-root"
SESSION_SCHEMA = "glossy/session/0.1"
UTTERANCE_SCHEMA = "glossy/utterance/0.1"
TRANSCRIPT_SCHEMA = "glossy/transcript/0.1"


class SessionExists(Exception):
    pass


class SessionNotFound(Exception):
    pass


class UtteranceNotFound(Exception):
    pass


class Store(Protocol):
    def create_session(self, session_id: str, metadata: dict[str, Any]) -> dict[str, Any]: ...

    def get_session(self, session_id: str) -> dict[str, Any]: ...

    def list_sessions(self) -> list[str]: ...

    def session_uri(self, session_id: str) -> str | None: ...

    def ping(self) -> bool: ...

    # Utterances (Phase 1)
    def put_utterance(
        self, session_id: str, utterance_id: str, record: dict[str, Any], audio: bytes
    ) -> tuple[dict[str, Any], bool]:
        """Store a new utterance; if it exists, return the stored record and False."""
        ...

    def get_utterance(self, session_id: str, utterance_id: str) -> dict[str, Any]: ...

    def update_utterance(
        self, session_id: str, utterance_id: str, patch: dict[str, Any]
    ) -> dict[str, Any]: ...

    def list_utterances(self, session_id: str) -> list[dict[str, Any]]: ...

    def get_audio(self, session_id: str, utterance_id: str) -> bytes: ...

    def add_transcript(
        self, session_id: str, utterance_id: str, transcript: dict[str, Any]
    ) -> int: ...

    def get_transcripts(self, session_id: str, utterance_id: str) -> list[dict[str, Any]]: ...

    def utterance_uri(self, session_id: str, utterance_id: str) -> str | None: ...


class MemoryStore:
    """In-memory store with the same interface as TiledStore."""

    def __init__(self) -> None:
        self._sessions: dict[str, dict[str, Any]] = {}
        self._utts: dict[str, dict[str, dict[str, Any]]] = {}
        self._audio: dict[tuple[str, str], bytes] = {}
        self._transcripts: dict[tuple[str, str], list[dict[str, Any]]] = {}

    def create_session(self, session_id: str, metadata: dict[str, Any]) -> dict[str, Any]:
        if session_id in self._sessions:
            raise SessionExists(session_id)
        self._sessions[session_id] = copy.deepcopy(metadata)
        self._utts[session_id] = {}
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

    def _session_utts(self, session_id: str) -> dict[str, dict[str, Any]]:
        if session_id not in self._sessions:
            raise SessionNotFound(session_id)
        return self._utts[session_id]

    def put_utterance(
        self, session_id: str, utterance_id: str, record: dict[str, Any], audio: bytes
    ) -> tuple[dict[str, Any], bool]:
        utts = self._session_utts(session_id)
        if utterance_id in utts:
            return copy.deepcopy(utts[utterance_id]), False
        utts[utterance_id] = copy.deepcopy(record)
        self._audio[(session_id, utterance_id)] = bytes(audio)
        self._transcripts[(session_id, utterance_id)] = []
        return copy.deepcopy(record), True

    def get_utterance(self, session_id: str, utterance_id: str) -> dict[str, Any]:
        try:
            return copy.deepcopy(self._session_utts(session_id)[utterance_id])
        except KeyError as e:
            raise UtteranceNotFound(utterance_id) from e

    def update_utterance(
        self, session_id: str, utterance_id: str, patch: dict[str, Any]
    ) -> dict[str, Any]:
        utts = self._session_utts(session_id)
        if utterance_id not in utts:
            raise UtteranceNotFound(utterance_id)
        utts[utterance_id].update(copy.deepcopy(patch))
        return copy.deepcopy(utts[utterance_id])

    def list_utterances(self, session_id: str) -> list[dict[str, Any]]:
        return [copy.deepcopy(r) for r in self._session_utts(session_id).values()]

    def get_audio(self, session_id: str, utterance_id: str) -> bytes:
        try:
            return self._audio[(session_id, utterance_id)]
        except KeyError as e:
            raise UtteranceNotFound(utterance_id) from e

    def add_transcript(self, session_id: str, utterance_id: str, transcript: dict[str, Any]) -> int:
        lst = self._transcripts[(session_id, utterance_id)]
        version = len(lst) + 1
        lst.append({**copy.deepcopy(transcript), "version": version})
        return version

    def get_transcripts(self, session_id: str, utterance_id: str) -> list[dict[str, Any]]:
        self.get_utterance(session_id, utterance_id)
        return copy.deepcopy(self._transcripts[(session_id, utterance_id)])

    def utterance_uri(self, session_id: str, utterance_id: str) -> str | None:
        return None


class TiledStore:
    """Store backed by a writable Tiled server."""

    def __init__(self, uri: str, api_key: str | None = None, root: str = "glossy") -> None:
        from tiled.client import from_uri

        self._client = from_uri(uri, api_key=api_key)
        self._root_key = root
        self._sessions = self._ensure_layout()
        # Node handles are cached: every Tiled lookup is an HTTP request.
        self._utt_containers: dict[str, Any] = {}
        self._utt_nodes: dict[tuple[str, str], Any] = {}
        self._tr_nodes: dict[tuple[str, str], Any] = {}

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

    # Sessions

    def _session(self, session_id: str) -> Any:
        try:
            return self._sessions[session_id]
        except KeyError as e:
            raise SessionNotFound(session_id) from e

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
        self._utt_containers[session_id] = node.create_container(
            "utterances", metadata={"glossy": {"kind": "utterances"}}
        )
        return dict(node.metadata["glossy"])

    def get_session(self, session_id: str) -> dict[str, Any]:
        return _to_plain(self._session(session_id).metadata["glossy"])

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

    # Utterances

    def _utterances(self, session_id: str) -> Any:
        if session_id in self._utt_containers:
            return self._utt_containers[session_id]
        session = self._session(session_id)
        if "utterances" not in session:
            session.create_container("utterances", metadata={"glossy": {"kind": "utterances"}})
        node = session["utterances"]
        self._utt_containers[session_id] = node
        return node

    def _utterance(self, session_id: str, utterance_id: str) -> Any:
        key = (session_id, utterance_id)
        if key in self._utt_nodes:
            return self._utt_nodes[key]
        try:
            node = self._utterances(session_id)[utterance_id]
        except KeyError as e:
            raise UtteranceNotFound(utterance_id) from e
        self._utt_nodes[key] = node
        return node

    def _transcripts(self, session_id: str, utterance_id: str, create: bool) -> Any:
        key = (session_id, utterance_id)
        if key in self._tr_nodes:
            return self._tr_nodes[key]
        node = self._utterance(session_id, utterance_id)
        if "transcripts" in node:
            tr = node["transcripts"]
        elif create:
            tr = node.create_container("transcripts", metadata={"glossy": {"kind": "transcripts"}})
        else:
            return None
        self._tr_nodes[key] = tr
        return tr

    def put_utterance(
        self, session_id: str, utterance_id: str, record: dict[str, Any], audio: bytes
    ) -> tuple[dict[str, Any], bool]:
        import numpy as np
        from tiled.client.utils import ClientError

        utts = self._utterances(session_id)
        try:
            # Create first and treat a conflict as "already uploaded": one request
            # in the common case instead of a lookup followed by a create.
            node = utts.create_container(
                utterance_id, metadata={"glossy": record}, specs=[UTTERANCE_SPEC]
            )
        except ClientError as e:
            if "409" in str(e):
                return self.get_utterance(session_id, utterance_id), False
            raise
        node.write_array(
            np.frombuffer(audio, dtype=np.uint8),
            key="audio",
            metadata={"mime": record.get("mime"), "bytes": len(audio)},
        )
        self._utt_nodes[(session_id, utterance_id)] = node
        return dict(record), True

    def get_utterance(self, session_id: str, utterance_id: str) -> dict[str, Any]:
        return _to_plain(self._utterance(session_id, utterance_id).metadata["glossy"])

    def update_utterance(
        self, session_id: str, utterance_id: str, patch: dict[str, Any]
    ) -> dict[str, Any]:
        node = self._utterance(session_id, utterance_id)
        record = _to_plain(node.metadata["glossy"])
        record.update(patch)
        node.update_metadata(metadata={"glossy": record})
        return record

    def list_utterances(self, session_id: str) -> list[dict[str, Any]]:
        utts = self._utterances(session_id)
        return [_to_plain(node.metadata["glossy"]) for node in utts.values()]

    def get_audio(self, session_id: str, utterance_id: str) -> bytes:
        node = self._utterance(session_id, utterance_id)
        return bytes(node["audio"].read().tobytes())

    def add_transcript(self, session_id: str, utterance_id: str, transcript: dict[str, Any]) -> int:
        tr = self._transcripts(session_id, utterance_id, create=True)
        version = len(tr) + 1
        tr.create_container(f"v{version}", metadata={"glossy": {**transcript, "version": version}})
        return version

    def get_transcripts(self, session_id: str, utterance_id: str) -> list[dict[str, Any]]:
        tr = self._transcripts(session_id, utterance_id, create=False)
        if tr is None:
            return []
        out = [_to_plain(node.metadata["glossy"]) for node in tr.values()]
        return sorted(out, key=lambda t: t["version"])

    def utterance_uri(self, session_id: str, utterance_id: str) -> str | None:
        return f"{self._sessions.uri}/{session_id}/utterances/{utterance_id}"


def _to_plain(obj: Any) -> Any:
    """Convert Tiled's read-only metadata views to plain dicts and lists."""
    if hasattr(obj, "items"):
        return {k: _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)) or type(obj).__name__ == "ListView":
        return [_to_plain(v) for v in obj]
    return obj
