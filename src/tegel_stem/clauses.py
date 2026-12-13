"""Split an utterance into clauses, each with its own deictics and links.

One push-to-talk utterance often holds several remarks: "this sentence is too
long, and this word should be fibres. Also cut that paragraph." Each remark
needs its own annotation, and its own edit. The rules, on Whisper's word
timings and punctuation:

- A sentence end (. ? ! ;) closes a clause.
- A connector ("and", "also", "then", "but", ...) or a comma opens a new
  clause when a deictic follows within two words and the clause so far already
  says something about its own deictic (two or more words after it). So "this
  is phloem and this is xylem" splits, but "this and this are phloem" does not.
- A clause with no deictic of its own ("Cut it in half.") belongs to the clause
  before it (or the one after, at the start), because it talks about the same
  target.

Each clause keeps its word range, text, time span and the indices of the links
whose deictic falls inside it.
"""

from __future__ import annotations

import re
from typing import Any

from tegel_stem.grounding import DEICTIC

CONNECTORS = {
    "and",
    "also",
    "then",
    "but",
    "plus",
    "next",
    "so",
    "now",
    "oh",
    "okay",
    "ok",
    "secondly",
    "finally",
}
SENTENCE_END = re.compile(r"[.?!;]['\")\]]*$")


def _bare(w: str) -> str:
    return re.sub(r"[^a-z']", "", w.lower())


def segment(
    words: list[dict[str, Any]], links: list[dict[str, Any]] | None = None
) -> list[dict[str, Any]]:
    links = links or []
    n = len(words)
    if not n:
        return []
    bare = [_bare(str(w.get("word", ""))) for w in words]
    deictic = [b in DEICTIC for b in bare]

    starts = [0]
    last_deictic: int | None = 0 if deictic[0] else None
    for i in range(1, n):
        prev = str(words[i - 1].get("word", "")).strip()
        said_enough = last_deictic is not None and i - last_deictic - 1 >= 2
        soon = any(deictic[j] for j in range(i, min(n, i + 3)))
        cut = bool(SENTENCE_END.search(prev))
        if not cut and said_enough and soon:
            cut = bare[i] in CONNECTORS or prev.endswith(",")
        if cut:
            starts.append(i)
            last_deictic = None
        if deictic[i]:
            last_deictic = i

    spans = [(s, e) for s, e in zip(starts, starts[1:] + [n], strict=True)]
    # clauses with no deictic join the previous clause (the next one at the start)
    merged: list[list[int]] = []
    for s, e in spans:
        has = any(deictic[s:e])
        if merged and not has:
            merged[-1][1] = e
        elif merged and not any(deictic[merged[-1][0] : merged[-1][1]]):
            merged[-1][1] = e  # a leading clause without a deictic joins this one
        else:
            merged.append([s, e])

    out = []
    for k, (s, e) in enumerate(merged):
        text = " ".join(str(w.get("word", "")).strip() for w in words[s:e]).strip()
        out.append(
            {
                "index": k,
                "word_start": s,
                "word_end": e,  # exclusive
                "text": text,
                "t0_ms": words[s].get("start_ms", words[s].get("start")),
                "t1_ms": words[e - 1].get("end_ms", words[e - 1].get("end")),
                "deictics": [i for i in range(s, e) if deictic[i]],
                "links": [
                    j for j, ln in enumerate(links) if s <= int(ln.get("word_index", -1)) < e
                ],
            }
        )
    return out
