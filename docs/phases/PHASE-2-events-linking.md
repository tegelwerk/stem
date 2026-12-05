# Phase 2 — Events and time linking

**Status:** in progress: built and passing all scripted checks on 2026-12-04; a guided run with a real voice and mouse on the Mac decides acceptance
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

- [x] Event schema v0 (pydantic models `EventIn`, `EventBatch`, `TraceIn`; JSON Schema export comes with the contract in Phase 6).
- [x] `POST/GET /sessions/{id}/events`; Tiled tables under `<session>/events/`, deduplicated by event id.
- [x] `clients/js/events.js`: timer-driven 30 Hz pointer sampling (a resting pointer fires no DOM events), rolling buffer, explicit events, batched flush, its own clock for a separate device.
- [x] `glossy.grounding`: deictic words, order-preserving matching to clicks, dwell detection, pointer fallback; versioned links; `POST .../ground` to re-run.
- [x] Clock error injection: the pointer runs as a separate device with its own clock offset, synced or not.
- [x] Click-and-say toy with timeline, scripted scenario runner, and a guided test for a real person; `scripts/e2e_phase2.py`.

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

## Results so far

Cloud workspace, mock transcriber, headless Chrome, scripted pointer driven by real pointer events, 2026-12-04:

| Criterion | Result | Target |
| --- | --- | --- |
| Correct shape for clicked deictics | 30/30 (100 %) | 95 % |
| Correct shape for pointed (dwell) deictics | 30/30 (100 %) | 80 % |
| Two-target utterances, both right | 20/20 (100 %) | 85 % |
| Accuracy restored after the pointer device syncs its clock | yes (0 % → 100 % at 2 s error) | yes |
| Every link carries method and time gap | yes | yes |
| Python tests / JS tests | 48 / 14 passed | |

Tolerance to an unsynced pointer clock (separate device, 8 utterances each):

| Clock error | Clicks | Dwell | Two-target |
| --- | --- | --- | --- |
| 200 ms | 100 % | 100 % | 100 % |
| 500 ms | 100 % | 50 % | 50 % |
| 1000 ms | 100 % | 0 % | 50 % |
| 2000 ms | 0 % | 0 % | 0 % |

Clicks survive up to about 1 s of clock error (the window is 1.5 s before to 0.8 s after a word); dwell needs the clock within a few hundred milliseconds. Per-device clock sync, already in place, fixes both.

The scripted pointer is tidier than a person (arrives 350 ms before each word, clicks within −150 to +250 ms), so these are upper bounds. Acceptance rests on the guided test: the page prompts a sentence and which numbered shapes to click or rest on, and scores the links against the prompt.

## Open questions

- Best default window and dwell thresholds; tune here and record values.
- Whether to log pointer samples outside presses at all.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
| 2026-12-04 | Events and the pointer trace around a press travel with the utterance upload (plus a separate batched event log) | Grounding does not wait for, or depend on, late event batches |
| 2026-12-04 | Pointer sampled on a timer, not only on pointermove | A resting pointer fires no DOM events, and resting is what pointing looks like |
| 2026-12-04 | Clock-error test uses a separate pointer device with its own clock, synced or not, instead of a 200 ms server offset | A shared clock offset cancels out; only separate devices expose clock error |
| 2026-12-04 | Acceptance measured with a guided human run; scripted runs are an upper bound | The scripted pointer is more regular than a person |
