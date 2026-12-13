"""Explain grounding misses for prompted utterances (guided or scripted tests).

Each utterance recorded under a prompt carries the expected answer in its
context ("prompt": {text, mode, targets}). For every expected target this
module compares the link stem made with what the records show, and sorts
each miss by who caused it:

  user    the person did something other than the prompt asked
          (clicked another shape, clicked during a rest prompt, never reached
          the shape, said a different sentence)
  system  the person did what was asked and stem still got it wrong
          (click or rest outside the time window, pointer resting but above the
          speed threshold, a word misheard or added, matching paired wrongly)

Only system misses count against stem.
"""

from __future__ import annotations

import math
import statistics
from dataclasses import asdict, dataclass
from typing import Any

from tegel_stem.grounding import DEFAULTS, _clean, deictic_indices


@dataclass
class Finding:
    utterance_id: str
    k: int  # target number within the prompt (0-based)
    prompt: str
    heard: str
    mode: str
    target: str
    got: str | None
    method: str | None
    ok: bool
    side: str  # "", "user" or "system"
    reason: str
    detail: str


def _norm_words(s: str) -> list[str]:
    return [w for w in (_clean(x) for x in s.split()) if w]


def _word_errors(ref: str, hyp: str) -> float:
    r, h = _norm_words(ref), _norm_words(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)] / max(1, len(r))


def _spans_over(trace: list[dict[str, Any]], item: str) -> list[tuple[float, float, float]]:
    """(t0, t1, tightest spread over dwell_ms) for each stretch of the pointer over item."""
    out = []
    run: list[dict[str, Any]] = []
    for s in trace + [{"t_ms": math.inf, "x": 0, "y": 0, "item": None}]:
        if s.get("item") == item:
            run.append(s)
            continue
        if len(run) >= 2:
            n = max(2, int(DEFAULTS["dwell_ms"] // 33) + 1)
            spreads = []
            for i in range(max(1, len(run) - n + 1)):
                win = run[i : i + n]
                spreads.append(
                    (max(p["x"] for p in win) - min(p["x"] for p in win))
                    + (max(p["y"] for p in win) - min(p["y"] for p in win))
                )
            out.append((run[0]["t_ms"], run[-1]["t_ms"], min(spreads)))
        elif len(run) == 1:
            out.append((run[0]["t_ms"], run[0]["t_ms"], math.inf))
        run = []
    return out


def analyse(
    utterance: dict[str, Any],
    transcript: dict[str, Any] | None,
    links: dict[str, Any] | None,
    events: list[dict[str, Any]],
    trace: list[dict[str, Any]],
    not_before_ms: float | None = None,
) -> list[Finding]:
    prompt = (utterance.get("context") or {}).get("prompt")
    if not prompt:
        return []
    uid = utterance["utterance_id"]
    text = prompt["text"]
    heard = (transcript or {}).get("text", "")
    words = (transcript or {}).get("words") or []
    deictics = deictic_indices(words)
    prompt_deictics = sum(
        1 for w in _norm_words(text) if w in {"this", "that", "these", "those", "here", "there"}
    )
    link_list = (links or {}).get("links") or []
    # Clicks before the previous utterance ended belong to that utterance.
    floor = not_before_ms if not_before_ms is not None else -math.inf
    clicks = sorted(
        (e for e in events if e.get("type") == "click" and e["t_ms"] >= floor),
        key=lambda e: e["t_ms"],
    )
    trace = [x for x in trace if x["t_ms"] >= floor]
    p = DEFAULTS
    out: list[Finding] = []
    for k, tgt in enumerate(prompt["targets"]):
        item, mode = tgt["item"], prompt.get("mode") or tgt.get("mode")
        link = link_list[k] if k < len(link_list) else None
        got = link["item"] if link else None
        f = Finding(
            uid,
            k,
            text,
            heard,
            mode,
            item,
            got,
            link["method"] if link else None,
            got == item,
            "",
            "",
            "",
        )
        out.append(f)
        if f.ok:
            continue
        # Speech first: everything else is keyed on the deictic word.
        if not words:
            f.side, f.reason, f.detail = "system", "no transcript", "nothing was transcribed"
            continue
        if _word_errors(text, heard) > 0.5:
            f.side, f.reason, f.detail = "user", "said a different sentence", f"prompt {text!r}"
            continue
        if len(deictics) < prompt_deictics:
            f.side, f.reason = "system", "deictic word missing from transcript"
            f.detail = f"prompt has {prompt_deictics}, heard {len(deictics)}"
            continue
        if len(deictics) > prompt_deictics:
            f.side, f.reason = "system", "extra deictic word in transcript"
            f.detail = f"prompt has {prompt_deictics}, heard {len(deictics)}: order shifted"
            continue
        w = words[deictics[k]]
        ws, we = w.get("start_server_ms", w["start_ms"]), w.get("end_server_ms", w["end_ms"])
        on_target = [c for c in clicks if (c.get("payload") or {}).get("item") == item]
        near = [c for c in clicks if ws - 3000 <= c["t_ms"] <= we + 2000]
        if mode == "click":
            if not on_target:
                others = [(c.get("payload") or {}).get("item") for c in near]
                if any(others):
                    f.side, f.reason = "user", "clicked another shape"
                    f.detail = f"clicked {', '.join(str(o) for o in others if o)}"
                else:
                    f.side, f.reason, f.detail = (
                        "user",
                        "no click on the shape",
                        "no click recorded near the word",
                    )
                continue
            c = min(on_target, key=lambda c: abs(c["t_ms"] - ws))
            gap = c["t_ms"] - ws
            if gap < -p["before_ms"] or c["t_ms"] > we + p["after_ms"]:
                f.side, f.reason = "system", "click outside the time window"
                f.detail = f"click {gap:+.0f} ms from the word; window {-p['before_ms']:.0f} to +{we - ws + p['after_ms']:.0f} ms"
            else:
                f.side, f.reason = "system", "matching paired the click wrongly"
                f.detail = f"click on {item} at {gap:+.0f} ms was in the window; linked {got} by {f.method}"
            continue
        # rest (dwell) prompts
        clicked = [c for c in near if (c.get("payload") or {}).get("item")]
        spans = _spans_over(trace, item)
        if not spans:
            f.side, f.reason = "user", "pointer never on the shape"
            f.detail = (
                f"clicked {clicked[0]['payload']['item']}"
                if clicked
                else "no pointer samples over it"
            )
            continue
        if f.method == "click" and not clicked:
            f.side, f.reason = "system", "click from another utterance was used"
            f.detail = f"linked {f.got} by a click made before this utterance began"
            continue
        if f.method == "click" and clicked:
            f.side, f.reason = "user", "clicked during a rest prompt"
            f.detail = f"click on {f.got}; rest prompts are scored on the pointer alone"
            continue
        rel = [(a - ws, b - ws, v) for a, b, v in spans]
        inwin = [
            r
            for r in rel
            if r[1] >= -p["dwell_before_ms"] and r[0] <= (we - ws) + p["dwell_after_ms"]
        ]
        desc = "; ".join(
            f"{a:+.0f}..{b:+.0f} ms, tightest spread {v:.0f} px" for a, b, v in rel[:3]
        )
        if not inwin:
            f.side, f.reason = "system", "rest outside the time window"
            f.detail = f"over the shape {desc}; window {-p['dwell_before_ms']:.0f} to +{we - ws + p['dwell_after_ms']:.0f} ms"
        elif (
            min(r[2] for r in inwin) > p["dwell_dispersion"]
            and max(r[1] - r[0] for r in inwin) < p["dwell_item_ms"]
        ):
            f.side, f.reason = "system", "pointer never settled on the shape"
            f.detail = f"over the shape {desc}; fixation spread {p['dwell_dispersion']:.0f} px, hover {p['dwell_item_ms']:.0f} ms"
        else:
            f.side, f.reason = "system", "a different rest or pointer position was chosen"
            f.detail = f"over {item} {desc}; linked {got} by {f.method}"
    return out


def summarise(findings: list[Finding]) -> dict[str, Any]:
    def pct(xs: list[Finding]) -> float:
        return 100.0 * sum(f.ok for f in xs) / len(xs) if xs else float("nan")

    def blameless(xs: list[Finding]) -> float:
        """Accuracy when the person's own mistakes are set aside."""
        kept = [f for f in xs if f.side != "user"]
        return pct(kept)

    by_mode = {m: [f for f in findings if f.mode == m] for m in ("click", "dwell")}
    reasons: dict[str, int] = {}
    for f in findings:
        if not f.ok:
            key = f"{f.side}: {f.reason}"
            reasons[key] = reasons.get(key, 0) + 1
    gaps = []
    for f in findings:
        if f.reason == "click outside the time window":
            gaps.append(float(f.detail.split()[1]))
    return {
        "targets": len(findings),
        "click_pct": pct(by_mode["click"]),
        "dwell_pct": pct(by_mode["dwell"]),
        "click_pct_without_user_errors": blameless(by_mode["click"]),
        "dwell_pct_without_user_errors": blameless(by_mode["dwell"]),
        "misses_by_reason": dict(sorted(reasons.items(), key=lambda kv: -kv[1])),
        "late_or_early_clicks_ms": gaps,
        "median_out_of_window_click_ms": statistics.median(gaps) if gaps else None,
    }


def diagnose_session(
    base: str, token: str, session_id: str | None = None, out=print
) -> dict[str, Any]:
    from tegel_stem.bench import Client

    c = Client(base, token)
    if not session_id or session_id == "latest":
        ids = c.req("GET", "/sessions")
        if not ids:
            raise SystemExit("no sessions on this server")
        metas = [c.req("GET", f"/sessions/{i}") for i in ids]
        session_id = max(metas, key=lambda m: m["created_ms"])["session_id"]
    findings: list[Finding] = []
    for u in c.req("GET", f"/sessions/{session_id}/utterances"):
        if not (u.get("context") or {}).get("prompt"):
            continue
        uid = u["utterance_id"]
        b = c.req("GET", f"/sessions/{session_id}/utterances/{uid}")
        tr = b["transcripts"][-1] if b["transcripts"] else None
        ln = b["links"][-1] if b["links"] else None
        words = (tr or {}).get("words") or []
        if words and words[0].get("start_server_ms") is not None:
            t0, t1 = words[0]["start_server_ms"] - 4000, words[-1]["end_server_ms"] + 3000
        else:
            t0, t1 = (u.get("press_start_ms") or 0) - 4000, (u.get("press_end_ms") or 0) + 3000
        evs = c.req("GET", f"/sessions/{session_id}/events?t0={t0}&t1={t1}")
        trace = c.req("GET", f"/sessions/{session_id}/utterances/{uid}/trace")
        floor = (ln or {}).get("not_before_ms")
        findings += analyse(b["utterance"], tr, ln, evs, trace, floor)
    findings.sort(key=lambda f: (f.utterance_id, f.k))
    summary = summarise(findings)
    out(f"session {session_id}: {summary['targets']} prompted targets")
    out("")
    for f in findings:
        if f.ok:
            continue
        out(f"MISS [{f.side}] {f.reason}")
        out(f"     prompt {f.prompt!r}  heard {f.heard!r}")
        out(f"     target {f.k + 1}: {f.target} by {f.mode}; linked {f.got} by {f.method}")
        out(f"     {f.detail}")
    out("")
    out(f"{'':34s} {'as scored':>10s} {'without your slips':>20s}")
    out(
        f"{'linked by click':34s} {summary['click_pct']:9.0f}% {summary['click_pct_without_user_errors']:19.0f}%"
    )
    out(
        f"{'linked by resting the pointer':34s} {summary['dwell_pct']:9.0f}% {summary['dwell_pct_without_user_errors']:19.0f}%"
    )
    out("")
    for r, n in summary["misses_by_reason"].items():
        out(f"  {n:3d}  {r}")
    return {"session_id": session_id, "summary": summary, "findings": [asdict(f) for f in findings]}
