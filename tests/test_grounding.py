from __future__ import annotations

from glossy.grounding import _align, dwells, ground


def words(*spec):
    """spec: (word, start_ms, end_ms) on the server clock."""
    return [{"word": w, "start_server_ms": s, "end_server_ms": e} for w, s, e in spec]


def click(t, item, eid=None):
    return {"event_id": eid or f"e{t}", "type": "click", "t_ms": t, "payload": {"item": item}}


def test_two_targets_in_order() -> None:
    ws = words(("this", 1000, 1200), ("one", 1200, 1400), ("and", 1500, 1600), ("that", 2600, 2800))
    evs = [click(1100, "s3"), click(2500, "s7")]
    links = ground(ws, evs, [])
    assert [(x.word, x.item, x.method) for x in links] == [
        ("this", "s3", "click"),
        ("that", "s7", "click"),
    ]


def test_click_slightly_before_and_after() -> None:
    ws = words(("this", 1000, 1200), ("is", 1250, 1400), ("red", 1450, 1700))
    for t in (300, 900, 1300, 1900):
        (link,) = ground(ws, [click(t, "s1")], [])
        assert link.item == "s1" and link.gap_ms == t - 1000
    (link,) = ground(ws, [click(-800, "s1")], [])  # 1.8 s early: outside the window
    assert link.method == "none"


def test_order_beats_nearest() -> None:
    # Both clicks are nearer to "that"; order still pairs first click with "this".
    ws = words(("this", 1000, 1200), ("that", 1800, 2000))
    links = ground(ws, [click(1700, "a"), click(1900, "b")], [])
    assert [x.item for x in links] == ["a", "b"]


def test_more_deictics_than_clicks() -> None:
    ws = words(("this", 1000, 1200), ("and", 1300, 1400), ("that", 3000, 3200))
    links = ground(ws, [click(3050, "b")], [])
    assert links[0].method == "none" and links[1].item == "b"


def test_dwell_when_no_click() -> None:
    ws = words(("that", 2000, 2200), ("one", 2200, 2400))
    trace = []
    t = 1000.0
    for x in range(0, 300, 30):  # moving
        trace.append({"t_ms": t, "x": float(x), "y": 0.0, "item": None})
        t += 33
    for _ in range(15):  # resting on s5 for ~500 ms around the word
        trace.append({"t_ms": t, "x": 300.0, "y": 0.0, "item": "s5"})
        t += 33
    (link,) = ground(ws, [], trace)
    assert link.method == "dwell" and link.item == "s5"


def test_pointer_fallback() -> None:
    ws = words(("here", 1000, 1200))
    trace = [{"t_ms": 900.0 + 33 * k, "x": 10.0 * k * k, "y": 0.0, "item": "s9"} for k in range(10)]
    (link,) = ground(ws, [], trace)
    assert link.method == "pointer" and link.item == "s9"


def test_dwells_detected() -> None:
    trace = [
        {"t_ms": 33.0 * k, "x": 0.0 if k < 10 else 100.0 * k, "y": 0.0, "item": "a"}
        for k in range(20)
    ]
    (d,) = dwells(trace, 150, 120)
    assert d["item"] == "a" and d["t1"] - d["t0"] >= 150


def test_align_dp() -> None:
    assert _align([(0, 10), (100, 110)], [5, 105, 500], 50, 50) == [0, 1]
    assert _align([(0, 10)], [], 50, 50) == [None]
