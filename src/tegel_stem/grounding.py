"""Grounding: link spoken words to the clicks and pointer positions they refer to.

Inputs, all on the server clock (ms):
  words   transcript words with start_server_ms / end_server_ms
  events  explicit events (click, select, pick) with t_ms and payload {item, x, y}
  trace   pointer samples (t_ms, x, y, item)

For each deictic word ("this", "that", "these", "here", ...):
  1. explicit events are matched in order: "this ... and that" pairs with the
     first and second click. The matching is an order-preserving alignment
     that maximises the number of matches, then minimises total time gap.
  2. a deictic with no event is linked to the nearest pointer dwell around the
     word. A dwell is either a fixation (the pointer stays within
     dwell_dispersion for at least dwell_ms, however much it jitters inside it;
     the dispersion test used for eye-tracking fixations) or a hover (the
     pointer stays on one item for at least dwell_item_ms while wandering on it,
     as opposed to crossing it on the way elsewhere).
  3. failing that, to where the pointer was when the word started.

Every link records method, time gap and a confidence; all candidates are kept
so later stages (Phase 3 extraction, review) can choose differently.
"""

from __future__ import annotations

import math
import re
from dataclasses import asdict, dataclass, field
from typing import Any

DEICTIC = {"this", "that", "these", "those", "here", "there"}
EXPLICIT_TYPES = {"click", "select", "pick", "box", "sphere", "range", "roi", "joint"}

DEFAULTS: dict[str, float] = {
    "before_ms": 1500.0,  # an event may come this long before the word starts
    "after_ms": 800.0,  # ... or this long after the word ends
    "dwell_ms": 150.0,  # a fixation lasts at least this long ...
    "dwell_dispersion": 40.0,  # ... within this spread (x range + y range, units)
    "dwell_item_ms": 300.0,  # a hover stays on one item at least this long ...
    "dwell_straightness": 0.6,  # ... with net / path length below this (a pass is ~1)
    "dwell_before_ms": 900.0,
    "dwell_after_ms": 600.0,
}


@dataclass
class Link:
    word_index: int
    word: str
    word_start_ms: float
    word_end_ms: float
    method: str  # click | dwell | pointer | none
    item: str | None
    gap_ms: float | None
    confidence: float
    event_id: str | None = None
    x: float | None = None
    y: float | None = None
    candidates: list[dict[str, Any]] = field(default_factory=list)
    event_type: str | None = (
        None  # for method "click": the explicit event's type (click, select, ...)
    )
    locus: dict[str, Any] | None = None  # data coordinates of the target, when sent


def _clean(w: str) -> str:
    return re.sub(r"[^a-z']", "", w.lower())


def deictic_indices(words: list[dict[str, Any]]) -> list[int]:
    return [i for i, w in enumerate(words) if _clean(w["word"]) in DEICTIC]


def _t(w: dict[str, Any], key: str) -> float:
    return float(w.get(f"{key}_server_ms", w.get(f"{key}_ms", 0.0)))


def _align(
    deictics: list[tuple[float, float]], events: list[float], before: float, after: float
) -> list[int | None]:
    """Order-preserving assignment of events to deictics (DP over both sequences).

    Returns, for each deictic, the index of its event or None. Maximises the
    number of matches, then minimises the summed |gap|.
    """
    n, m = len(deictics), len(events)
    inf = (-1, math.inf)
    # best[i][j]: (matches, cost) using the first i deictics and first j events
    best = [[(0, 0.0)] * (m + 1) for _ in range(n + 1)]
    move = [[0] * (m + 1) for _ in range(n + 1)]  # 0 skip deictic, 1 skip event, 2 match

    def better(a: tuple[int, float], b: tuple[int, float]) -> bool:
        return a[0] > b[0] or (a[0] == b[0] and a[1] < b[1])

    for i in range(n + 1):
        for j in range(m + 1):
            if i == 0 and j == 0:
                continue
            cand = inf
            mv = 0
            if i > 0:
                cand, mv = best[i - 1][j], 0
            if j > 0 and better(best[i][j - 1], cand):
                cand, mv = best[i][j - 1], 1
            if i > 0 and j > 0:
                s, e = deictics[i - 1]
                t = events[j - 1]
                if s - before <= t <= e + after:
                    prev = best[i - 1][j - 1]
                    c = (prev[0] + 1, prev[1] + abs(t - s))
                    if better(c, cand):
                        cand, mv = c, 2
            best[i][j], move[i][j] = cand, mv
    out: list[int | None] = [None] * n
    i, j = n, m
    while i > 0 or j > 0:
        mv = move[i][j]
        if mv == 2:
            out[i - 1] = j - 1
            i, j = i - 1, j - 1
        elif mv == 1:
            j -= 1
        else:
            i -= 1
    return out


def _summary(span: list[dict[str, Any]], kind: str) -> dict[str, Any]:
    items = [x.get("item") for x in span if x.get("item")]
    item = max(set(items), key=items.count) if items else None
    on_item = [x for x in span if x.get("item") == item and x.get("locus")]
    return {
        "locus": on_item[len(on_item) // 2]["locus"] if on_item else None,
        "t0": span[0]["t_ms"],
        "t1": span[-1]["t_ms"],
        "x": sum(x["x"] for x in span) / len(span),
        "y": sum(x["y"] for x in span) / len(span),
        "item": item,
        "kind": kind,
    }


def _dispersion(span: list[dict[str, Any]]) -> float:
    xs = [x["x"] for x in span]
    ys = [x["y"] for x in span]
    return (max(xs) - min(xs)) + (max(ys) - min(ys))


def fixations(
    trace: list[dict[str, Any]], dwell_ms: float, dispersion: float
) -> list[dict[str, Any]]:
    """Dispersion-threshold fixations (I-DT): windows of at least dwell_ms whose
    points stay within the given spread, grown while they still do."""
    out: list[dict[str, Any]] = []
    n = len(trace)
    i = 0
    while i < n:
        j = i
        while j < n and trace[j]["t_ms"] - trace[i]["t_ms"] < dwell_ms:
            j += 1
        if j >= n:
            break
        if _dispersion(trace[i : j + 1]) <= dispersion:
            while j + 1 < n and _dispersion(trace[i : j + 2]) <= dispersion:
                j += 1
            out.append(_summary(trace[i : j + 1], "fixation"))
            i = j + 1
        else:
            i += 1
    return out


def hovers(
    trace: list[dict[str, Any]], item_ms: float, straightness: float
) -> list[dict[str, Any]]:
    """Stretches on one item long enough and wandering enough to be pointing, not passing."""
    out: list[dict[str, Any]] = []
    run: list[dict[str, Any]] = []
    for s in [*trace, {"t_ms": math.inf, "x": 0.0, "y": 0.0, "item": None}]:
        if s.get("item") and run and s.get("item") == run[-1].get("item"):
            run.append(s)
            continue
        if len(run) >= 2 and run[-1]["t_ms"] - run[0]["t_ms"] >= item_ms:
            path = sum(
                math.hypot(b["x"] - a["x"], b["y"] - a["y"])
                for a, b in zip(run, run[1:], strict=False)
            )
            net = math.hypot(run[-1]["x"] - run[0]["x"], run[-1]["y"] - run[0]["y"])
            if path < 1e-6 or net / path < straightness:
                out.append(_summary(run, "hover"))
        run = [s] if s.get("item") else []
    return out


def dwells(trace: list[dict[str, Any]], p: dict[str, float] | None = None) -> list[dict[str, Any]]:
    q = {**DEFAULTS, **(p or {})}
    found = fixations(trace, q["dwell_ms"], q["dwell_dispersion"])
    found += hovers(trace, q["dwell_item_ms"], q["dwell_straightness"])
    return sorted(found, key=lambda d: d["t0"])


def _pointer_at(trace: list[dict[str, Any]], t: float) -> dict[str, Any] | None:
    if not trace:
        return None
    return min(trace, key=lambda s: abs(s["t_ms"] - t))


def ground(
    words: list[dict[str, Any]],
    events: list[dict[str, Any]],
    trace: list[dict[str, Any]],
    params: dict[str, float] | None = None,
) -> list[Link]:
    p = {**DEFAULTS, **(params or {})}
    idx = deictic_indices(words)
    spans = [(_t(words[i], "start"), _t(words[i], "end")) for i in idx]
    explicit = sorted(
        (e for e in events if e.get("type") in EXPLICIT_TYPES), key=lambda e: e["t_ms"]
    )
    assign = _align(spans, [e["t_ms"] for e in explicit], p["before_ms"], p["after_ms"])
    trace = sorted(trace, key=lambda s: s["t_ms"])
    rests = dwells(trace, p)
    links: list[Link] = []
    for k, wi in enumerate(idx):
        s, e = spans[k]
        w = words[wi]
        cands: list[dict[str, Any]] = []
        for ev in explicit:
            if s - p["before_ms"] <= ev["t_ms"] <= e + p["after_ms"]:
                pl = ev.get("payload") or {}
                cands.append(
                    {"method": "click", "event_type": ev.get("type"), "event_id": ev.get("event_id"),
                     "item": pl.get("item"), "gap_ms": ev["t_ms"] - s}
                )  # fmt: skip
        for d in rests:
            if d["t1"] >= s - p["dwell_before_ms"] and d["t0"] <= e + p["dwell_after_ms"]:
                gap = (
                    0.0
                    if d["t0"] <= s <= d["t1"]
                    else (d["t0"] - s if d["t0"] > s else d["t1"] - s)
                )
                cands.append(
                    {
                        "method": "dwell",
                        "kind": d["kind"],
                        "item": d["item"],
                        "gap_ms": gap,
                        "duration_ms": d["t1"] - d["t0"],
                        "x": d["x"],
                        "y": d["y"],
                        "locus": d.get("locus"),
                    }
                )
        j = assign[k]
        if j is not None:
            ev = explicit[j]
            pl = ev.get("payload") or {}
            gap = ev["t_ms"] - s
            links.append(
                Link(wi, w["word"], s, e, "click", pl.get("item"), gap,
                     round(math.exp(-abs(gap) / 1000.0), 3), ev.get("event_id"), pl.get("x"), pl.get("y"), cands,
                     ev.get("type"), pl.get("locus"))
            )  # fmt: skip
            continue
        dwell_c = [c for c in cands if c["method"] == "dwell"]
        if dwell_c:
            # Nearest in time; among rests that contain the word, the longest.
            c = min(dwell_c, key=lambda c: (abs(c["gap_ms"]), -c["duration_ms"]))
            links.append(
                Link(wi, w["word"], s, e, "dwell", c["item"], c["gap_ms"],
                     round(0.8 * math.exp(-abs(c["gap_ms"]) / 800.0), 3), None, c["x"], c["y"], cands,
                     None, c.get("locus"))
            )  # fmt: skip
            continue
        ptr = _pointer_at(trace, s)
        if ptr is not None and abs(ptr["t_ms"] - s) <= 500:
            links.append(
                Link(wi, w["word"], s, e, "pointer", ptr.get("item") or None, ptr["t_ms"] - s, 0.3,
                     None, ptr["x"], ptr["y"], cands, None, ptr.get("locus"))
            )  # fmt: skip
        else:
            links.append(Link(wi, w["word"], s, e, "none", None, None, 0.0, candidates=cands))
    return links


def links_record(links: list[Link], params: dict[str, float] | None = None) -> dict[str, Any]:
    return {
        "schema": "stem/links/0.1",
        "method": "deictic-time-alignment",
        "params": {**DEFAULTS, **(params or {})},
        "links": [asdict(x) for x in links],
    }
