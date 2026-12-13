from __future__ import annotations

from tegel_stem.clauses import segment
from tegel_stem.mock import scripted_utterance

from .test_events import AUTH, client, links_for, session, upload, word_t


def words(text: str) -> list[dict]:
    return [
        {"word": w, "start_ms": 300 * k, "end_ms": 300 * k + 250}
        for k, w in enumerate(text.split())
    ]


def texts(text: str, links=None) -> list[str]:
    return [c["text"] for c in segment(words(text), links)]


def test_remarks_split_on_connectors_commas_and_sentence_ends() -> None:
    assert texts(
        "this sentence is too long, and this word should be fibres. Also cut that paragraph."
    ) == [
        "this sentence is too long,",
        "and this word should be fibres.",
        "Also cut that paragraph.",
    ]
    assert texts("this is phloem and this is xylem") == ["this is phloem", "and this is xylem"]


def test_coordinated_deictics_stay_together() -> None:
    assert texts("this and this are both phloem") == ["this and this are both phloem"]
    assert texts("these two, and that one, are vessels") == ["these two, and that one, are vessels"]


def test_clauses_without_a_deictic_join_their_neighbour() -> None:
    assert texts(
        "This sentence is too long. Cut it in half. And this figure needs a scale bar."
    ) == [
        "This sentence is too long. Cut it in half.",
        "And this figure needs a scale bar.",
    ]
    assert texts("Okay. Looking at the cortex now, this is collenchyma") == [
        "Okay. Looking at the cortex now, this is collenchyma"
    ]


def test_links_are_assigned_to_their_clause() -> None:
    w = "this is phloem and this is xylem"
    cl = segment(words(w), [{"word_index": 0, "item": "a"}, {"word_index": 4, "item": "b"}])
    assert [c["links"] for c in cl] == [[0], [1]]
    assert [c["deictics"] for c in cl] == [[0], [4]]
    assert cl[1]["t0_ms"] == 900 and cl[1]["t1_ms"] == 6 * 300 + 250


def test_links_record_carries_clauses() -> None:
    u = scripted_utterance("this is phloem and this is xylem", pauses={2: 400})
    ev = [
        {
            "event_id": f"c{k}",
            "type": "click",
            "t_local_ms": word_t(u, i) - 100,
            "payload": {"item": it, "x": 1, "y": 1},
        }
        for k, (i, it) in enumerate([(0, "s1"), (4, "s2")])
    ]
    with client() as c:
        sid = session(c)
        upload(c, sid, "u1", u, events=ev)
        assert [x["item"] for x in links_for(c, sid, "u1")] == ["s1", "s2"]
        rec = c.get(f"/sessions/{sid}/utterances/u1", headers=AUTH).json()["links"][-1]
        assert [cl["links"] for cl in rec["clauses"]] == [[0], [1]]
