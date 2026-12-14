"""Conformance of a viewer's events against its declared layers and view states.

A viewer declares layers (what each view shows) and logs a ``view`` event
whenever a view's screen transform changes (screen = offset + scale * index).
Events and trace samples then carry a locus: the pointer in level-0 index and
world coordinates. This module replays that record:

- every view event names a declared layer and axes that exist in it;
- every locus names a declared layer, and, when the event also has its screen
  position (payload x, y) and the view it happened in, the index computed from
  the last view state must match the locus within half a screen pixel, and the
  locus' world coordinates must match the layer's index-to-world transform
  within half a pixel;
- items of declared layers point at layers that exist (pixel indices inside the
  layer's shape), joints name a region drawn earlier, ranges agree with their
  item.

The result names each fault, so a viewer can be fixed, and gives the contract
level the record reaches: 0 capture only, 1 located (layers, views and loci,
all consistent), 2 annotating (also range, roi or joint events, all
consistent). Exports can filter on it.
"""

from __future__ import annotations

import bisect
import math
from collections import defaultdict
from typing import Any

from tegel_stem.items import parse_item

TOLERANCE_PX = 0.5
ANNOTATION_TYPES = {"range", "roi", "joint", "box", "pick", "sphere"}


# ---- layer transforms (the Python twin of clients/js/view.js) ---------------------


def _axis(layer: dict[str, Any], name: str) -> dict[str, Any] | None:
    return next((a for a in layer.get("axes") or [] if a.get("name") == name), None)


def _coeffs(layer: dict[str, Any], name: str) -> list[float] | None:
    s = layer.get("spectral") or {}
    c = s.get("coefficients")
    return [float(x) for x in c] if s.get("axis") == name and c else None


def to_world(layer: dict[str, Any], name: str, i: float) -> float:
    c = _coeffs(layer, name)
    if c:
        return sum(ck * i**k for k, ck in enumerate(c))
    a = _axis(layer, name) or {}
    return float(a.get("translation") or 0.0) + float(a.get("scale") or 1.0) * i


def world_per_index(layer: dict[str, Any], name: str, i: float) -> float:
    c = _coeffs(layer, name)
    if c:
        return sum(k * ck * i ** (k - 1) for k, ck in enumerate(c) if k)
    a = _axis(layer, name) or {}
    return float(a.get("scale") or 1.0)


# ---- the check ----------------------------------------------------------------------


class _Report:
    def __init__(self) -> None:
        self.findings: list[dict[str, Any]] = []
        self.worst_px = 0.0
        self.located = 0
        self.annotations = 0
        self.views = 0

    def fault(self, where: str, kind: str, message: str, **extra: Any) -> None:
        self.findings.append({"where": where, "kind": kind, "message": message, **extra})


def check(
    events: list[dict[str, Any]],
    layers: list[dict[str, Any]],
    traces: dict[str, list[dict[str, Any]]] | None = None,
    tolerance_px: float = TOLERANCE_PX,
) -> dict[str, Any]:
    """Check stored events (server-time ``t_ms``), the latest layer declarations and
    pointer traces (utterance ID -> samples with ``t_ms``, ``x``, ``y``, ``item``, ``locus``)."""
    rep = _Report()
    by_id = {x["layer_id"]: x for x in layers}
    events = sorted(events, key=lambda e: e.get("t_ms") or 0.0)

    # View states over time, per view.
    views: dict[str, list[tuple[float, dict[str, Any]]]] = defaultdict(list)
    for e in events:
        if e.get("type") != "view":
            continue
        rep.views += 1
        p, where = e.get("payload") or {}, f"event {e.get('event_id')}"
        layer = by_id.get(p.get("layer"))
        if layer is None:
            rep.fault(where, "undeclared-layer", f"view on undeclared layer {p.get('layer')!r}")
            continue
        missing = [a for a in p.get("axes") or [] if _axis(layer, a) is None]
        if missing or not p.get("axes"):
            rep.fault(where, "unknown-axis", f"layer {layer['layer_id']} has no axes {missing}")
            continue
        n = len(p["axes"])
        if len(p.get("scale") or []) != n or len(p.get("offset") or []) != n:
            rep.fault(where, "bad-view", "scale and offset need one value per screen axis")
            continue
        if any(float(s) <= 0 for s in p["scale"]):
            rep.fault(where, "bad-view", "scale must be positive")
            continue
        views[p.get("view") or ""].append((float(e.get("t_ms") or 0.0), p))
    times = {v: [t for t, _ in states] for v, states in views.items()}

    def state_at(view: str | None, t: float) -> dict[str, Any] | None:
        if view is None or view not in views:
            return None
        k = bisect.bisect_right(times[view], t) - 1
        return views[view][k][1] if k >= 0 else None

    def check_locus(where: str, locus: Any, t: float, screen: tuple[Any, Any] | None) -> None:
        if not isinstance(locus, dict):
            rep.fault(where, "bad-locus", "locus is not an object")
            return
        rep.located += 1
        layer = by_id.get(locus.get("layer"))
        if layer is None:
            rep.fault(
                where, "undeclared-layer", f"locus on undeclared layer {locus.get('layer')!r}"
            )
            return
        st = state_at(locus.get("view"), t)
        axes = locus.get("axes") or (st or {}).get("axes") or layer.get("displayed") or []
        index = [float(x) for x in locus.get("index") or []]
        if len(index) != len(axes) or not axes:
            rep.fault(where, "bad-locus", "index needs one value per axis")
            return
        if any(_axis(layer, a) is None for a in axes):
            rep.fault(where, "unknown-axis", f"layer {layer['layer_id']} lacks one of {axes}")
            return
        if locus.get("view") is not None and st is None:
            rep.fault(
                where, "no-view-state", f"no view event for view {locus.get('view')!r} before it"
            )
            return
        if st is not None and st.get("layer") != layer["layer_id"]:
            rep.fault(where, "layer-mismatch", f"view {st.get('view')} shows {st.get('layer')}")
            return
        scale = [float(x) for x in st["scale"]] if st else None
        # Screen -> index, from the view state.
        if st is not None and screen is not None and None not in screen:
            if list(st["axes"]) != list(axes):
                rep.fault(where, "axes-mismatch", f"locus axes {axes} vs view axes {st['axes']}")
                return
            for k in range(len(axes)):
                want = (float(screen[k]) - float(st["offset"][k])) / scale[k]  # type: ignore[index]
                err = abs(want - index[k]) * scale[k]  # type: ignore[index]
                rep.worst_px = max(rep.worst_px, err)
                if err > tolerance_px:
                    rep.fault(where, "screen-to-index", f"{axes[k]} off by {err:.2f} screen px",
                              error_px=round(err, 3))  # fmt: skip
        # Index -> world, from the layer declaration.
        world = locus.get("world")
        if world is not None:
            if len(world) != len(axes):
                rep.fault(where, "bad-locus", "world needs one value per axis")
                return
            for k, a in enumerate(axes):
                dw = abs(world_per_index(layer, a, index[k])) or 1.0
                err_index = abs(float(world[k]) - to_world(layer, a, index[k])) / dw
                err = err_index * (
                    scale[k]
                    if scale
                    else 1.0 / float((locus.get("px") or [1.0] * len(axes))[k] or 1.0)
                )
                rep.worst_px = max(rep.worst_px, err)
                if err > tolerance_px:
                    rep.fault(where, "index-to-world", f"{a} off by {err:.2f} screen px",
                              error_px=round(err, 3))  # fmt: skip
        if scale and locus.get("px"):
            for k, p in enumerate(locus["px"]):
                if not math.isclose(float(p), 1.0 / scale[k], rel_tol=1e-3):
                    rep.fault(
                        where, "pixel-size", f"px {p} but view scale gives {1 / scale[k]:.4g}"
                    )

    def check_item(where: str, item: Any) -> None:
        it = parse_item(item) if isinstance(item, str) else None
        if not it or "layer" not in it:
            return
        layer = by_id.get(it["layer"])
        if layer is None:
            rep.fault(where, "undeclared-layer", f"item {item} names undeclared layer")
            return
        if it["kind"] == "pixel":
            shape = layer.get("shape") or []
            idx = it["index"]
            outside = len(idx) > len(shape) or any(i >= n for i, n in zip(idx, shape, strict=False))
            if shape and outside:
                rep.fault(where, "outside-layer", f"{item} is outside shape {shape}")

    def check_item_locus(where: str, item: Any, locus: Any, t: float) -> None:
        it = parse_item(item) if isinstance(item, str) else None
        if not it or it["kind"] != "pixel" or not isinstance(locus, dict):
            return
        layer = by_id.get(it["layer"])
        if layer is None or locus.get("layer") != it["layer"]:
            return
        names = [a.get("name") for a in layer.get("axes") or []]
        st = state_at(locus.get("view"), t) or {}
        axes = locus.get("axes") or st.get("axes") or layer.get("displayed") or []
        for j, a in enumerate(axes):
            k = names.index(a) if a in names else -1
            if 0 <= k < len(it["index"]) and j < len(locus.get("index") or []):
                at = float(locus["index"][j])
                if math.floor(at) != it["index"][k]:
                    msg = f"{item}: {a} is {it['index'][k]} in the item but {at:.2f} in the locus"
                    rep.fault(where, "item-locus-mismatch", msg + " (layer axis order?)")
                    return

    rois: set[tuple[str, str]] = set()
    for e in events:
        p, where = e.get("payload") or {}, f"event {e.get('event_id')}"
        t, typ = float(e.get("t_ms") or 0.0), e.get("type")
        if "locus" in p:
            check_locus(where, p["locus"], t, (p.get("x"), p.get("y")) if "x" in p else None)
        check_item(where, p.get("item"))
        check_item_locus(where, p.get("item"), p.get("locus"), t)
        if typ in ANNOTATION_TYPES:
            rep.annotations += 1
        if typ in ("range", "roi", "joint") and p.get("layer") not in by_id:
            rep.fault(where, "undeclared-layer", f"{typ} on undeclared layer {p.get('layer')!r}")
            continue
        if typ == "range":
            layer = by_id[p["layer"]]
            if p.get("axis") and _axis(layer, p["axis"]) is None:
                rep.fault(where, "unknown-axis", f"layer {p['layer']} has no axis {p['axis']}")
            it = parse_item(p.get("item")) if p.get("item") else None
            if (
                it
                and it["kind"] == "range"
                and (
                    abs(it["from"] - float(p["from"])) > 0.006
                    or abs(it["to"] - float(p["to"])) > 0.006
                )
            ):
                rep.fault(
                    where, "item-mismatch", f"item {p['item']} vs from/to {p['from']}..{p['to']}"
                )
        elif typ == "roi":
            rois.add((p["layer"], str(p.get("roi_id"))))
            if p.get("shape") == "box" and len(p.get("points") or []) != 2:
                rep.fault(where, "bad-roi", "a box needs two corner points")
        elif typ == "joint":
            if (p["layer"], str(p.get("roi_id"))) not in rois:
                rep.fault(
                    where, "unknown-roi", f"joint names region {p.get('roi_id')!r} not drawn before"
                )

    for uid, samples in (traces or {}).items():
        for k, s in enumerate(samples):
            if s.get("locus"):
                check_locus(
                    f"trace {uid}#{k}", s["locus"], float(s["t_ms"]), (s.get("x"), s.get("y"))
                )
            check_item(f"trace {uid}#{k}", s.get("item"))
            check_item_locus(f"trace {uid}#{k}", s.get("item"), s.get("locus"), float(s["t_ms"]))

    level = 0
    if not rep.findings and layers and rep.views and rep.located:
        level = 2 if rep.annotations else 1
    return {
        "level": level,
        "ok": not rep.findings,
        "tolerance_px": tolerance_px,
        "worst_px": round(rep.worst_px, 4),
        "counts": {
            "layers": len(layers),
            "views": rep.views,
            "located": rep.located,
            "annotations": rep.annotations,
            "events": len(events),
        },
        "findings": rep.findings,
    }


def check_recording(lines: list[dict[str, Any]], session_id: str | None = None) -> dict[str, Any]:
    """Check a stem recording (``stem serve --record``) the way the server would."""
    from tegel_stem.api.app import EventBatch, TraceIn, correct_events, correct_trace

    sid = session_id or next((x["session_id"] for x in lines if x.get("session_id")), None)
    events: list[dict[str, Any]] = []
    layers: dict[str, dict[str, Any]] = {}
    traces: dict[str, list[dict[str, Any]]] = {}
    for line in lines:
        if line.get("session_id") != sid:
            continue
        kind, data = line["kind"], line["data"]
        if kind == "layer":
            layers[data["layer_id"]] = data
        elif kind == "events":
            events += correct_events(EventBatch.model_validate(data), sid or "", 0.0)
        elif kind == "utterance":
            meta = data.get("meta") or {}
            if meta.get("events"):
                events += correct_events(EventBatch.model_validate(meta["events"]), sid or "", 0.0)
            if meta.get("trace"):
                traces[data["utterance_id"]] = correct_trace(TraceIn.model_validate(meta["trace"]))
    uniq = {e["event_id"]: e for e in events}
    return check(list(uniq.values()), list(layers.values()), traces)
