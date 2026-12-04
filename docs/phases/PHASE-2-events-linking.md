# Phase 2 — Events and time linking

**Status:** planned
**Builds on:** Phase 1
**Design sections:** §4 (Event, Pointer trace, Link), §6, §9 step 2

## Goal

Link each spoken word to the clicks and pointer positions that happened while it was said, so "this is red and that one is blue" maps each phrase to its own target.

## Scope

In:

- Event schema v0 (click, selection, pointer sample, view change) and `POST /sessions/{id}/events` batch upload.
- Pointer trace: rolling buffer in the browser, upload of the window around each press.
- Event and trace tables in Tiled.
- Grounding worker: time window, deictic word list, nearest explicit event, dwell detection on the trace, all candidates kept with time gap and method.
- Clock-corrected timestamps on every record.

Out: ontology terms, data coordinates (screen coordinates are the world frame in this phase), Tiled data items.

## Work items

- [ ] Event schema v0 (JSON Schema, provisional).
- [ ] Event endpoint and Tiled tables.
- [ ] JS event logger and pointer sampler (20 to 30 Hz, rolling buffer).
- [ ] Grounding worker and Link records.
- [ ] Clock drift injection for testing.
- [ ] Toy application with a timeline view.

## Deliverable

For every utterance, a set of word-to-event links with method and time gap, visible on a timeline.

## Toy application: Click-and-say canvas

`toys/phase2-click-and-say/`: a canvas with 12 coloured shapes at fixed positions, each with a known ID. The tester holds space, points or clicks, and says things like "this one, and this one". A timeline under the canvas shows words, clicks, the pointer trace and the links drawn between them; the linked shape lights up.

## Test protocol

1. A scripted session of 40 utterances: 20 with clicks, 20 with pointing only (pause on the shape), some with two targets per utterance.
2. Repeat 10 utterances with an injected clock offset of 200 ms before and after resynchronisation.
3. Score each deictic phrase against the shape the script names.

## Acceptance criteria (proposed)

| Criterion | Target |
| --- | --- |
| Correct shape for clicked deictics | 95 % |
| Correct shape for pointed (dwell) deictics | 80 % |
| Two-target utterances: both targets correct | 85 % |
| Accuracy restored after clock resync | yes |
| Every link carries method and time gap | yes |

## Open questions

- Best default window and dwell thresholds; tune here and record values.
- Whether to log pointer samples outside presses at all.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
