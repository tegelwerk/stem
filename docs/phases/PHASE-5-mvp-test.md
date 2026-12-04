# Phase 5 — MVP two-image test

**Status:** planned
**Builds on:** Phase 4
**Design sections:** §11, §12

## Goal

Run the MVP test from DESIGN §12 end to end and score it against COCO ground truth.

## Scope

In:

- Level 2 toy application with two panels side by side.
- Box tool emitting world-space box events; segment sets resolved on the server.
- Multiple layers in one session, each with its own URI and transform.
- Scoring harness: compares annotations with COCO masks and classes, computes the measures in §12.
- JSONL export with filters.
- Tester instructions and a run log.

Out: formal conformance suite (Phase 6), 3D.

## Work items

- [ ] Box event type and server-side resolution of objects inside a box.
- [ ] Two-panel toy with configurable panel size, independent zoom and pan, next-pair button.
- [ ] Ground-truth table per session (which image in which panel, objects present).
- [ ] Scoring harness producing a report.
- [ ] JSONL export endpoint and filters.
- [ ] Tester instructions.

## Deliverable

A scored test run and a JSONL dataset of grounded annotations from it.

## Toy application: Two-image COCO test

`toys/phase5-two-image/`: two random COCO images side by side, panel size set by a control (for example 400, 600, 900 px), zoom and pan per panel, push-to-talk on space, click and box tools, next-pair button. After the run, a report page shows the measures and lists every miss with its audio and links.

## Test protocol

1. Two testers, 20 pairs each, at three panel sizes.
2. Per pair: name at least 4 objects across both panels, at least one by pointing only, at least one with a box around several objects.
3. Run the scoring harness and export JSONL.

## Acceptance criteria (proposed)

| Measure | Target |
| --- | --- |
| Term accuracy | 90 % |
| Panel accuracy | 98 % |
| Instance accuracy | 85 % |
| Zoom stability (instance accuracy spread across sizes) | under 5 points |
| Unresolved annotations | under 5 % |
| Release-to-annotation latency | under 3 s median |
| JSONL export rebuilds identically from the same filter | yes |

## Open questions

- Final thresholds, agreed before the run.
- Whether to compare against Localized Narratives on the same images.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
