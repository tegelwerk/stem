"""GLOSSY ontology files: load, validate, build the transcription prompt, match words.

An ontology is a YAML file (schema ``glossy/ontology/0.1``) with terms,
qualifiers, commands and an output schema; see
``ontologies/petiole-anatomy/0.1.0.yaml`` for the layout. This module covers
what Phase 3 needs first: checking a file, turning its core terms into a
transcription prompt, and finding terms in transcribed text (exact spoken
forms, known mishearings, then close spellings).
"""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

SCHEMA = "glossy/ontology/0.1"
LEVELS = {"organ", "tissue", "cell", "structure", "substance", "space", "artifact", "context"}
CURIE = re.compile(r"^[A-Za-z][A-Za-z0-9_]*:[A-Za-z0-9_.-]+$")


@dataclass
class Term:
    id: str
    label: str
    xref: str | None
    level: str
    parents: list[str]
    spoken: list[str]
    misheard: list[str]
    core: bool
    note: str = ""
    related: list[str] = field(default_factory=list)


@dataclass
class Ontology:
    name: str
    version: str
    title: str
    terms: dict[str, Term]
    qualifiers: dict[str, dict[str, list[str]]]
    commands: list[dict[str, Any]]
    output_schema: dict[str, Any]
    raw: dict[str, Any]

    @property
    def key(self) -> str:
        return f"{self.name}@{self.version}"

    def ancestors(self, term_id: str) -> list[str]:
        out: list[str] = []
        todo = list(self.terms[term_id].parents)
        while todo:
            t = todo.pop(0)
            if t not in out:
                out.append(t)
                todo += self.terms[t].parents
        return out


class OntologyError(ValueError):
    pass


def norm(s: str) -> str:
    s = s.lower().replace("-", " ").replace("’", "'")
    s = re.sub(r"[^a-z0-9' ]+", " ", s)
    return " ".join(s.split())


def load(path: str | Path) -> Ontology:
    data = yaml.safe_load(Path(path).read_text())
    errors = validate(data)
    if errors:
        raise OntologyError(f"{path}: " + "; ".join(errors))
    terms = {
        t["id"]: Term(
            id=t["id"],
            label=t["label"],
            xref=t.get("xref"),
            level=t["level"],
            parents=list(t.get("parents") or []),
            spoken=list(t.get("spoken") or []),
            misheard=list(t.get("misheard") or []),
            core=bool(t.get("core", False)),
            note=t.get("note", "") or "",
            related=list(t.get("related") or []),
        )
        for t in data["terms"]
    }
    return Ontology(
        name=data["name"],
        version=str(data["version"]),
        title=data.get("title", data["name"]),
        terms=terms,
        qualifiers=data.get("qualifiers") or {},
        commands=data.get("commands") or [],
        output_schema=data.get("output_schema") or {},
        raw=data,
    )


def validate(data: dict[str, Any]) -> list[str]:
    """Problems with an ontology file, as messages; empty when it is fine."""
    errs: list[str] = []
    if data.get("schema") != SCHEMA:
        errs.append(f"schema must be {SCHEMA!r}")
    for k in ("name", "version", "terms"):
        if not data.get(k):
            errs.append(f"missing {k}")
    terms = data.get("terms") or []
    ids = [t.get("id") for t in terms]
    dup = {i for i in ids if ids.count(i) > 1}
    if dup:
        errs.append(f"duplicate term ids: {sorted(dup)}")
    known = set(ids)
    xrefs: dict[str, str] = {}
    forms: dict[str, str] = {}
    for t in terms:
        tid = t.get("id", "?")
        if not t.get("label"):
            errs.append(f"{tid}: no label")
        if t.get("level") not in LEVELS:
            errs.append(f"{tid}: level {t.get('level')!r} not in {sorted(LEVELS)}")
        x = t.get("xref")
        if x is not None:
            if not CURIE.match(str(x)):
                errs.append(f"{tid}: xref {x!r} is not a CURIE")
            elif x in xrefs:
                errs.append(f"{tid}: xref {x} also used by {xrefs[x]}")
            else:
                xrefs[x] = tid
        elif not t.get("note"):
            errs.append(f"{tid}: local term (no xref) needs a note saying why")
        for p in t.get("parents") or []:
            if p not in known:
                errs.append(f"{tid}: unknown parent {p!r}")
        if not t.get("spoken"):
            errs.append(f"{tid}: no spoken forms")
        for f in list(t.get("spoken") or []) + list(t.get("misheard") or []):
            n = norm(f)
            if n in forms and forms[n] != tid:
                errs.append(f"{tid}: form {f!r} also belongs to {forms[n]}")
            forms[n] = tid
    # cycles
    parents = {t.get("id"): list(t.get("parents") or []) for t in terms}
    for tid in parents:
        seen, todo = set(), list(parents[tid])
        while todo:
            p = todo.pop()
            if p == tid:
                errs.append(f"{tid}: cycle in parents")
                break
            if p in seen or p not in parents:
                continue
            seen.add(p)
            todo += parents[p]
    return errs


def transcription_prompt(onto: Ontology, max_chars: int = 600) -> str:
    """A short natural sentence listing the core terms' spoken forms.

    Whisper's initial prompt biases spelling and vocabulary; it is capped at
    about 224 tokens, so only core terms and their first spoken form go in.
    Mishearings never go in.
    """
    words: list[str] = []
    for t in onto.terms.values():
        if t.core and t.level not in ("context", "artifact"):
            words.append(t.spoken[0])
    text = f"{onto.title}: " + ", ".join(words) + "."
    return text if len(text) <= max_chars else text[: max_chars - 1].rsplit(",", 1)[0] + "."


@dataclass
class Match:
    term: str
    form: str
    start: int  # word index in the text
    end: int  # word index after the match
    method: str  # exact | misheard | fuzzy
    score: float


def _index(onto: Ontology) -> list[tuple[list[str], str, str]]:
    """(form words, term id, kind) for every spoken form and mishearing, longest first."""
    out = []
    for t in onto.terms.values():
        for f in t.spoken:
            out.append((norm(f).split(), t.id, "exact"))
        for f in t.misheard:
            out.append((norm(f).split(), t.id, "misheard"))
    out.sort(key=lambda x: -len(x[0]))
    return out


def find_terms(onto: Ontology, text: str, fuzzy_cutoff: float = 0.84) -> list[Match]:
    """Terms named in text, left to right, longest form first; no overlaps.

    Exact spoken forms and listed mishearings match first; then single words or
    word pairs close in spelling to a form (difflib ratio >= fuzzy_cutoff),
    which catches small variants nobody listed.
    """
    words = norm(text).split()
    taken = [False] * len(words)
    found: list[Match] = []
    for form, tid, kind in _index(onto):
        n = len(form)
        for i in range(len(words) - n + 1):
            if any(taken[i : i + n]) or words[i : i + n] != form:
                continue
            found.append(Match(tid, " ".join(form), i, i + n, kind, 1.0))
            for k in range(i, i + n):
                taken[k] = True
    candidates = {" ".join(f): tid for f, tid, _ in _index(onto) if len(" ".join(f)) >= 5}
    for n in (2, 1):
        for i in range(len(words) - n + 1):
            if any(taken[i : i + n]):
                continue
            chunk = " ".join(words[i : i + n])
            if len(chunk) < 5:
                continue
            best = difflib.get_close_matches(chunk, list(candidates), n=1, cutoff=fuzzy_cutoff)
            if best:
                score = difflib.SequenceMatcher(None, chunk, best[0]).ratio()
                found.append(Match(candidates[best[0]], chunk, i, i + n, "fuzzy", round(score, 3)))
                for k in range(i, i + n):
                    taken[k] = True
    return sorted(found, key=lambda m: m.start)
