# stem — Phased implementation plan

Each phase ends with a deliverable that runs in a small toy application and a test that decides whether the phase is done. Each phase has its own document so it can be amended after the phase closes without touching the others. Section numbers such as §7 refer to [DESIGN.md](../../DESIGN.md).

| Phase | Document | Deliverable | Toy application |
| --- | --- | --- | --- |
| 0 ✓ | [Foundations](PHASE-0-foundations.md) | Service skeleton, Tiled store, sessions, clock sync | Session page |
| 1 ✓ | [Push-to-talk and transcription](PHASE-1-transcription.md) | Utterance upload, Whisper worker, word timings | Talk box |
| 2 ✓ | [Events and time linking](PHASE-2-events-linking.md) | Event log, pointer traces, word-to-event links | Click-and-say canvas |
| 2b | [Contract v0 and the proef guard](PHASE-2b-contract-v0.md) | Contract written down, schemas, CI guard for proef; 0.2 adds layers, loci and viewer conformance | proef itself; spectral cube |
| 3 | [Ontology and extraction](PHASE-3-ontology-extraction.md) | Ontology registry, rule and LiteLLM extraction, commands | Shape labeller |
| 4 (part) | [Coordinate model and data items](PHASE-4-coordinates.md) | Layer declaration, world coordinates, item resolution in Tiled | Zoomable COCO image |
| 5 | [MVP two-image test](PHASE-5-mvp-test.md) | Level 2 app, scoring harness, JSONL export | Two-image COCO test |
| 6 | [Contract and conformance](PHASE-6-contract.md) | JSON Schemas, conformance suite, Web Annotation and RO-Crate export | Good app vs broken app |
| 7 | [3D and petiole micro-CT](PHASE-7-3d-petiole.md) | Rays, spheres, segment sets, reprocessing | Petiole volume annotator |
| 8 | [Logbook client](PHASE-8-logbook.md) | Phone capture, active sample, voice commands at the beamline | Beamline discussion page |

## Conventions

- **Toy applications** live under `toys/` and are throwaway partner applications. They implement only the contract level the phase needs.
- **Status** at the top of each document is one of: planned, in progress, done.
- **Acceptance criteria** are proposed values. They are confirmed or changed before the phase starts and recorded in the Amendments log.
- **Amendments** at the bottom of each document record what changed, when and why. Later phases are updated when an amendment affects them.

## Repository layout (target)

```
stem/
  DESIGN.md
  docs/phases/            this plan
  stem/                 Python service package
    api/                  FastAPI app
    store/                Tiled access
    workers/              transcription, grounding, extraction, resolution
    ontology/             registry and matching
    export/
  schemas/                JSON Schemas of the application contract
  conformance/            conformance suite
  clients/js/             reference capture helpers used by the toys
  toys/                   one toy application per phase
  tests/
```

## Side branches (outside the phase sequence)

Built on the Phase 2 grounding, ahead of Phase 3; each has its own doc:

- **Accessibility bridge** (docs/ACCESSIBILITY.md): roles and accessible names as a route into the contract.
- **Text and PDF annotation** (docs/TEXT.md): words, selections, figures and boxes as items; clauses; W3C Web Annotation export.
- **PDF to LaTeX** (docs/LATEX.md): SyncTeX, quote matching and .aux labels back to source; LLM edit proposals as reviewed diffs.

These were tried on the Mac on 2026-12-06 and worked. Phase 3's LiteLLM client should replace the direct call in the LaTeX loop.
