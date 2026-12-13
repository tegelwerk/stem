"""Text spans ground like any other item: a selection and a resting pointer on a word."""

from __future__ import annotations

from tegel_stem.mock import scripted_utterance

from .test_events import client, links_for, session, upload, word_t


def test_selection_and_resting_on_a_word_link_to_text_spans() -> None:
    u = scripted_utterance("these words are the method and this one is wrong", pauses={5: 600})
    sel = {
        "event_id": "sel1",
        "type": "select",
        "t_local_ms": word_t(u, 0) - 300,
        "payload": {"item": "t:120-151", "text": "collateral vascular bundles"},
    }
    t = word_t(u, 6)
    trace = [[t - 900 + 33 * k, 40.0 + 20 * k, 80.0, None] for k in range(8)]
    trace += [[t - 630 + 33 * k, 200.0 + (k % 3), 80.0, "t:301-310"] for k in range(30)]
    with client() as c:
        sid = session(c)
        upload(c, sid, "ut", u, events=[sel], trace=trace)
        links = links_for(c, sid, "ut")
        got = [(x["word"], x["item"], x["method"]) for x in links]
        assert got == [("these", "t:120-151", "click"), ("this", "t:301-310", "dwell")]
        assert links[0]["event_type"] == "select" and links[1]["event_type"] is None
