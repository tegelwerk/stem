"""Tiled-backed store.

Layout in Tiled::

    <root>/                         container, spec "stem-root"
      sessions/                     container
        <session-id>/               container, spec "stem-session", metadata["stem"]
          utterances/               container
            <utterance-id>/         container, spec "stem-utterance", metadata["stem"]
              audio                 uint8 array: the encoded clip as uploaded; metadata mime
              transcripts/          container
                v1, v2, ...         container, metadata["stem"] = transcript record

Events from all clients go in <session>/events/ (one table per batch); each
utterance may hold a pointer trace table ("trace") and versioned grounding
results ("links/v1", ...).

Audio is kept as the uploaded bytes (WebM/Opus, MP4/AAC, WAV) so nothing is lost
in re-encoding. Transcripts are versioned children: reprocessing adds a version.

``MemoryStore`` implements the same interface in memory, for unit tests and for
running toys without a Tiled server.
"""

from __future__ import annotations

import copy
from typing import Any, Protocol

SESSION_SPEC = "stem-session"
UTTERANCE_SPEC = "stem-utterance"
ROOT_SPEC = "stem-root"
SESSION_SCHEMA = "stem/session/0.1"
UTTERANCE_SCHEMA = "stem/utterance/0.1"
TRANSCRIPT_SCHEMA = "stem/transcript/0.1"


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

    # Events, traces, links (Phase 2)
    def add_events(self, session_id: str, events: list[dict[str, Any]]) -> int:
        """Append events not seen before (by event_id); return how many were new."""
        ...

    def list_events(
        self, session_id: str, t0: float | None = None, t1: float | None = None
    ) -> list[dict[str, Any]]: ...

    def put_trace(
        self, session_id: str, utterance_id: str, samples: list[dict[str, Any]]
    ) -> None: ...

    def get_trace(self, session_id: str, utterance_id: str) -> list[dict[str, Any]]: ...

    def add_links(self, session_id: str, utterance_id: str, record: dict[str, Any]) -> int: ...

    def get_links(self, session_id: str, utterance_id: str) -> list[dict[str, Any]]: ...

    # Layers (Phase 4): what each view shows, versioned per layer ID
    def put_layer(self, session_id: str, layer_id: str, record: dict[str, Any]) -> int:
        """Store a new version of a layer declaration unless it is unchanged; return
        the current version."""
        ...

    def get_layer_versions(self, session_id: str, layer_id: str) -> list[dict[str, Any]]: ...

    def list_layers(self, session_id: str) -> list[dict[str, Any]]:
        """The latest version of every layer."""
        ...


def _same_layer(a: dict[str, Any], b: dict[str, Any]) -> bool:
    skip = {"version", "declared_ms"}
    return {k: v for k, v in a.items() if k not in skip} == {
        k: v for k, v in b.items() if k not in skip
    }


def _in_window(e: dict[str, Any], t0: float | None, t1: float | None) -> bool:
    t = e.get("t_ms")
    if t is None:
        return t0 is None and t1 is None
    return (t0 is None or t >= t0) and (t1 is None or t <= t1)


class MemoryStore:
    """In-memory store with the same interface as TiledStore."""

    def __init__(self) -> None:
        self._sessions: dict[str, dict[str, Any]] = {}
        self._utts: dict[str, dict[str, dict[str, Any]]] = {}
        self._audio: dict[tuple[str, str], bytes] = {}
        self._transcripts: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self._events: dict[str, dict[str, dict[str, Any]]] = {}
        self._traces: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self._links: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self._layers: dict[str, dict[str, list[dict[str, Any]]]] = {}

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

    def add_events(self, session_id: str, events: list[dict[str, Any]]) -> int:
        self._session_utts(session_id)
        log = self._events.setdefault(session_id, {})
        new = 0
        for e in events:
            if e["event_id"] not in log:
                log[e["event_id"]] = copy.deepcopy(e)
                new += 1
        return new

    def list_events(
        self, session_id: str, t0: float | None = None, t1: float | None = None
    ) -> list[dict[str, Any]]:
        self._session_utts(session_id)
        evs = [e for e in self._events.get(session_id, {}).values() if _in_window(e, t0, t1)]
        return sorted((copy.deepcopy(e) for e in evs), key=lambda e: e.get("t_ms") or 0)

    def put_trace(self, session_id: str, utterance_id: str, samples: list[dict[str, Any]]) -> None:
        self.get_utterance(session_id, utterance_id)
        self._traces[(session_id, utterance_id)] = copy.deepcopy(samples)

    def get_trace(self, session_id: str, utterance_id: str) -> list[dict[str, Any]]:
        return copy.deepcopy(self._traces.get((session_id, utterance_id), []))

    def add_links(self, session_id: str, utterance_id: str, record: dict[str, Any]) -> int:
        lst = self._links.setdefault((session_id, utterance_id), [])
        version = len(lst) + 1
        lst.append({**copy.deepcopy(record), "version": version})
        return version

    def get_links(self, session_id: str, utterance_id: str) -> list[dict[str, Any]]:
        return copy.deepcopy(self._links.get((session_id, utterance_id), []))

    def put_layer(self, session_id: str, layer_id: str, record: dict[str, Any]) -> int:
        self.get_session(session_id)
        versions = self._layers.setdefault(session_id, {}).setdefault(layer_id, [])
        if versions and _same_layer(versions[-1], record):
            return int(versions[-1]["version"])
        versions.append({**copy.deepcopy(record), "version": len(versions) + 1})
        return len(versions)

    def get_layer_versions(self, session_id: str, layer_id: str) -> list[dict[str, Any]]:
        self.get_session(session_id)
        return copy.deepcopy(self._layers.get(session_id, {}).get(layer_id, []))

    def list_layers(self, session_id: str) -> list[dict[str, Any]]:
        self.get_session(session_id)
        return [copy.deepcopy(v[-1]) for v in self._layers.get(session_id, {}).values() if v]


class TiledStore:
    """Store backed by a writable Tiled server."""

    def __init__(self, uri: str, api_key: str | None = None, root: str = "stem") -> None:
        from tiled.client import from_uri

        self._client = from_uri(uri, api_key=api_key)
        self._root_key = root
        self._sessions = self._ensure_layout()
        # Node handles are cached: every Tiled lookup is an HTTP request.
        self._utt_containers: dict[str, Any] = {}
        self._utt_nodes: dict[tuple[str, str], Any] = {}
        self._tr_nodes: dict[tuple[str, str], Any] = {}
        self._link_nodes: dict[tuple[str, str], Any] = {}
        # Events: kept in memory per session (loaded once), written as tables.
        self._event_cache: dict[str, dict[str, dict[str, Any]]] = {}
        self._event_nodes: dict[str, Any] = {}

    def _ensure_layout(self) -> Any:
        client = self._client
        if self._root_key in client:
            root = client[self._root_key]
        else:
            root = client.create_container(
                self._root_key, metadata={"stem": {"kind": "root"}}, specs=[ROOT_SPEC]
            )
        if "sessions" in root:
            return root["sessions"]
        return root.create_container("sessions", metadata={"stem": {"kind": "sessions"}})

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
                session_id, metadata={"stem": metadata}, specs=[SESSION_SPEC]
            )
        except ClientError as e:
            if "409" in str(e):
                raise SessionExists(session_id) from e
            raise
        self._utt_containers[session_id] = node.create_container(
            "utterances", metadata={"stem": {"kind": "utterances"}}
        )
        return dict(node.metadata["stem"])

    def get_session(self, session_id: str) -> dict[str, Any]:
        return _to_plain(self._session(session_id).metadata["stem"])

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
            session.create_container("utterances", metadata={"stem": {"kind": "utterances"}})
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
            tr = node.create_container("transcripts", metadata={"stem": {"kind": "transcripts"}})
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
                utterance_id, metadata={"stem": record}, specs=[UTTERANCE_SPEC]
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
        return _to_plain(self._utterance(session_id, utterance_id).metadata["stem"])

    def update_utterance(
        self, session_id: str, utterance_id: str, patch: dict[str, Any]
    ) -> dict[str, Any]:
        node = self._utterance(session_id, utterance_id)
        record = _to_plain(node.metadata["stem"])
        record.update(patch)
        node.update_metadata(metadata={"stem": record})
        return record

    def list_utterances(self, session_id: str) -> list[dict[str, Any]]:
        utts = self._utterances(session_id)
        return [_to_plain(node.metadata["stem"]) for node in utts.values()]

    def get_audio(self, session_id: str, utterance_id: str) -> bytes:
        node = self._utterance(session_id, utterance_id)
        return bytes(node["audio"].read().tobytes())

    def add_transcript(self, session_id: str, utterance_id: str, transcript: dict[str, Any]) -> int:
        tr = self._transcripts(session_id, utterance_id, create=True)
        version = len(tr) + 1
        tr.create_container(f"v{version}", metadata={"stem": {**transcript, "version": version}})
        return version

    def get_transcripts(self, session_id: str, utterance_id: str) -> list[dict[str, Any]]:
        tr = self._transcripts(session_id, utterance_id, create=False)
        if tr is None:
            return []
        out = [_to_plain(node.metadata["stem"]) for node in tr.values()]
        return sorted(out, key=lambda t: t["version"])

    def utterance_uri(self, session_id: str, utterance_id: str) -> str | None:
        return f"{self._sessions.uri}/{session_id}/utterances/{utterance_id}"

    # Events: one table per received batch under <session>/events/.

    def _events_node(self, session_id: str) -> Any:
        if session_id in self._event_nodes:
            return self._event_nodes[session_id]
        session = self._session(session_id)
        if "events" not in session:
            session.create_container("events", metadata={"stem": {"kind": "events"}})
        node = session["events"]
        self._event_nodes[session_id] = node
        return node

    def _events(self, session_id: str) -> dict[str, dict[str, Any]]:
        if session_id in self._event_cache:
            return self._event_cache[session_id]
        import json

        cache: dict[str, dict[str, Any]] = {}
        for batch in self._events_node(session_id).values():
            df = batch.read()
            for row in df.to_dict("records"):
                cache[row["event_id"]] = json.loads(row["json"])
        self._event_cache[session_id] = cache
        return cache

    def add_events(self, session_id: str, events: list[dict[str, Any]]) -> int:
        import json

        import pandas as pd

        cache = self._events(session_id)
        fresh = [e for e in events if e["event_id"] not in cache]
        # Duplicates inside one batch count once.
        uniq: dict[str, dict[str, Any]] = {}
        for e in fresh:
            uniq.setdefault(e["event_id"], e)
        if not uniq:
            return 0
        rows = list(uniq.values())
        df = pd.DataFrame(
            {
                "event_id": [e["event_id"] for e in rows],
                "t_ms": [float(e.get("t_ms") or 0.0) for e in rows],
                "type": [str(e.get("type", "")) for e in rows],
                "client_id": [str(e.get("client_id") or "") for e in rows],
                "json": [json.dumps(e) for e in rows],
            }
        )
        node = self._events_node(session_id)
        node.write_table(df, key=f"b{len(node) + 1:06d}")
        cache.update(uniq)
        return len(uniq)

    def list_events(
        self, session_id: str, t0: float | None = None, t1: float | None = None
    ) -> list[dict[str, Any]]:
        evs = [e for e in self._events(session_id).values() if _in_window(e, t0, t1)]
        return sorted((copy.deepcopy(e) for e in evs), key=lambda e: e.get("t_ms") or 0)

    def put_trace(self, session_id: str, utterance_id: str, samples: list[dict[str, Any]]) -> None:
        import json

        import pandas as pd

        if not samples:
            return
        node = self._utterance(session_id, utterance_id)
        if "trace" in node:
            return  # traces are written once, with the utterance
        df = pd.DataFrame(
            {
                "t_ms": [float(s["t_ms"]) for s in samples],
                "x": [float(s["x"]) for s in samples],
                "y": [float(s["y"]) for s in samples],
                "item": [str(s.get("item") or "") for s in samples],
                "locus": [json.dumps(s["locus"]) if s.get("locus") else "" for s in samples],
            }
        )
        node.write_table(df, key="trace")

    def get_trace(self, session_id: str, utterance_id: str) -> list[dict[str, Any]]:
        import json

        node = self._utterance(session_id, utterance_id)
        if "trace" not in node:
            return []
        rows = node["trace"].read().to_dict("records")
        out = []
        for r in rows:
            loc = r.pop("locus", "") or ""
            out.append({**r, "item": r["item"] or None, "locus": json.loads(loc) if loc else None})
        return out

    def add_links(self, session_id: str, utterance_id: str, record: dict[str, Any]) -> int:
        key = (session_id, utterance_id)
        if key not in self._link_nodes:
            node = self._utterance(session_id, utterance_id)
            if "links" not in node:
                node.create_container("links", metadata={"stem": {"kind": "links"}})
            self._link_nodes[key] = node["links"]
        ln = self._link_nodes[key]
        version = len(ln) + 1
        ln.create_container(f"v{version}", metadata={"stem": {**record, "version": version}})
        return version

    def get_links(self, session_id: str, utterance_id: str) -> list[dict[str, Any]]:
        node = self._utterance(session_id, utterance_id)
        if "links" not in node:
            return []
        out = [_to_plain(n.metadata["stem"]) for n in node["links"].values()]
        return sorted(out, key=lambda r: r["version"])

    # Layers: <session>/layers/<layer_id>/v<n>, the declaration in metadata.

    def _layers_node(self, session_id: str) -> Any:
        session = self._session(session_id)
        if "layers" not in session:
            session.create_container("layers", metadata={"stem": {"kind": "layers"}})
        return session["layers"]

    def put_layer(self, session_id: str, layer_id: str, record: dict[str, Any]) -> int:
        node = self._layers_node(session_id)
        if layer_id not in node:
            node.create_container(layer_id, metadata={"stem": {"kind": "layer"}})
        ln = node[layer_id]
        versions = sorted(
            (_to_plain(n.metadata["stem"]) for n in ln.values()), key=lambda r: r["version"]
        )
        if versions and _same_layer(versions[-1], record):
            return int(versions[-1]["version"])
        version = len(versions) + 1
        ln.create_container(f"v{version}", metadata={"stem": {**record, "version": version}})
        return version

    def get_layer_versions(self, session_id: str, layer_id: str) -> list[dict[str, Any]]:
        node = self._layers_node(session_id)
        if layer_id not in node:
            return []
        out = [_to_plain(n.metadata["stem"]) for n in node[layer_id].values()]
        return sorted(out, key=lambda r: r["version"])

    def list_layers(self, session_id: str) -> list[dict[str, Any]]:
        node = self._layers_node(session_id)
        out = []
        for layer_id in node:
            versions = self.get_layer_versions(session_id, layer_id)
            if versions:
                out.append(versions[-1])
        return out


def _to_plain(obj: Any) -> Any:
    """Convert Tiled's read-only metadata views to plain dicts and lists."""
    if hasattr(obj, "items"):
        return {k: _to_plain(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)) or type(obj).__name__ == "ListView":
        return [_to_plain(v) for v in obj]
    return obj
