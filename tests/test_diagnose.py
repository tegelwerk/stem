from __future__ import annotations

from tegel_stem.diagnose import analyse, summarise

W0 = 10_000.0  # server time of the deictic word


def utt(mode, targets, text="this one"):
    return {"utterance_id": "u", "context": {"prompt": {"text": text, "mode": mode,
            "targets": [{"item": t, "mode": mode} for t in targets]}}}  # fmt: skip


def transcript(text="this one"):
    words = []
    t = W0
    for w in text.split():
        words.append(
            {"word": w, "start_ms": 0, "end_ms": 0, "start_server_ms": t, "end_server_ms": t + 200}
        )
        t += 300
    return {"text": text, "words": words}


def links(*items, method="click"):
    return {"links": [{"item": i, "method": method} for i in items]}


def click(t, item):
    return {"type": "click", "t_ms": t, "payload": {"item": item}}


def rest(item, t0, t1, speed_px_per_sample=0.0):
    out, t, x = [], t0, 100.0
    while t <= t1:
        out.append({"t_ms": t, "x": x, "y": 50.0, "item": item})
        x += speed_px_per_sample
        t += 33
    return out


def test_correct_link_is_ok() -> None:
    (f,) = analyse(utt("click", ["s1"]), transcript(), links("s1"), [click(W0, "s1")], [])
    assert f.ok and f.side == ""


def test_user_clicked_wrong_shape() -> None:
    (f,) = analyse(utt("click", ["s1"]), transcript(), links("s2"), [click(W0, "s2")], [])
    assert (f.side, f.reason) == ("user", "clicked another shape")


def test_system_click_outside_window() -> None:
    (f,) = analyse(
        utt("click", ["s1"]), transcript(), links(None, method="none"), [click(W0 - 2200, "s1")], []
    )
    assert (f.side, f.reason) == ("system", "click outside the time window")
    assert f.detail.startswith("click -2200 ms")


def test_system_pointer_never_settled() -> None:
    trace = rest("s1", W0 - 100, W0 + 150, speed_px_per_sample=12.0)  # a quick sweep across
    (f,) = analyse(utt("dwell", ["s1"]), transcript(), links("s9", method="pointer"), [], trace)
    assert (f.side, f.reason) == ("system", "pointer never settled on the shape")


def test_system_rest_too_early() -> None:
    trace = rest("s1", W0 - 2500, W0 - 1200)
    (f,) = analyse(utt("dwell", ["s1"]), transcript(), links(None, method="none"), [], trace)
    assert (f.side, f.reason) == ("system", "rest outside the time window")


def test_user_never_on_shape_and_different_sentence() -> None:
    (f,) = analyse(
        utt("dwell", ["s1"]), transcript(), links(None, method="none"), [], rest("s4", W0, W0 + 300)
    )
    assert (f.side, f.reason) == ("user", "pointer never on the shape")
    (g,) = analyse(
        utt("click", ["s1"], "this one"),
        transcript("go to the next sample please"),
        links(),
        [],
        [],
    )
    assert (g.side, g.reason) == ("user", "said a different sentence")


def test_extra_deictic_and_summary() -> None:
    fs = analyse(utt("click", ["s1"], "this one"), transcript("this one that"), links("s2", "s1"),
                 [click(W0, "s1")], [])  # fmt: skip
    assert fs[0].reason == "extra deictic word in transcript"
    s = summarise(
        fs + analyse(utt("click", ["s1"]), transcript(), links("s2"), [click(W0, "s2")], [])
    )
    assert s["click_pct"] == 0 and s["click_pct_without_user_errors"] == 0
    assert s["misses_by_reason"]["user: clicked another shape"] == 1
