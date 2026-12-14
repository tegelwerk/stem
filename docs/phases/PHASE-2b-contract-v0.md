# Phase 2b — Contract v0 and the proef guard

**Status:** in progress (work items 1–5 done 2026-12-14; releasing stemwerk is open)
**Builds on:** Phase 2
**Comes before:** Phase 3 (ontology and extraction)
**Design sections:** §7, §8, §11

## Goal

Write down the application contract as it exists today, guard it in CI so proef cannot break, and then open it for additive extensions: first the coordinate model of Phase 4, then the map and spectrum views a viewer toolkit (working name kaart) will need.

## Why now

The contract in §8 is still implicit. It exists as whatever stem's JS clients and proef happen to do: the event model takes a free `type` string and an untyped `payload`, `item` is any string a hit test returns, and the text item grammar (`p3/t:120-151`) and the `stem:` annotation keys live in client code rather than in a stem schema. A second application cannot be built against that, and any change to stem can break proef without a test noticing. stem's CI today tells proef to run its own CI only after a green run on stem's main, so a break is found after it has shipped.

Phase 3 will add terms and commands to the result message that proef reads. The contract should be in place before that change, so Phase 3 lands as an additive v0.x change.

## The three parts

| Part | Role | Owns |
| --- | --- | --- |
| stem | Voice service and the contract | Schemas, item grammars, the `stem:` vocabulary, reference JS clients, conformance suite |
| proef | First partner application (text and PDF, level 2 for text) | Its own UI, the edit trail, its use of the contract |
| kaart | Next partner application (maps, spectra, linked views) | Its own UI and calibrated canvases; no schemas of its own |

The rule: an application never defines contract shapes. When an application needs a new shape, it is added to stem first, as an additive change.

## The surface proef uses today

Taken from proef at 145447c and stem at 62822d9. This is the v0 freeze list: none of it changes meaning, and none of it is removed, within v0.

### A. HTTP and WebSocket endpoints

| Endpoint | Used by |
| --- | --- |
| `GET /health` | `proef up` start-up check, smoke test |
| `POST /sessions` | proef `voice.ts` |
| `GET /sessions/{id}/clock?t0=` | `ClockSync` |
| `PUT /sessions/{id}/utterances/{uid}` (audio plus events and trace window) | `Uploader` |
| `WS /sessions/{id}/stream` (messages `hello`, `pong`, transcript, `links`) | `ResultStream` |
| `GET /clients/js/*` | dashboard build fallback, CI check |
| `/mock/*` when started with `--mock` | proef mock speech |

Authentication through bearer tokens from `STEM_TOKENS`.

### B. Reference JS clients (module and export names)

| Module | Exports proef imports |
| --- | --- |
| `clock.js` | `ClockSync` |
| `recorder.js` | `PushToTalk` |
| `uploader.js` | `Uploader`, `MemoryStorage` |
| `stream.js` | `ResultStream` |
| `events.js` | `EventLogger` (`log`, `now`, `window`, `hitTest` option) |
| `mock.js` | `mockMicrophone` |
| `text.js` | `SurfaceSet`, `TextSurface`, `parseItem` |
| `pdffigures.js` | `findFigures`, `figureAt` |

Packaging: the clients ship in the wheel at `tegel_stem/static/clients/js`; proef's Vite config resolves them from `STEM_CLIENTS`, a sibling checkout, or that path.

### C. Event wire format v0

- Event: `event_id`, `type`, `t_local_ms`, `payload`, optional `client_id`; batches carry `clock_offset_ms`.
- Trace sample: `[t_local_ms, x, y, item]`.
- Event types in use: `click`, `select`, `box`, pointer samples, view changes.
- `payload.item` is the grounding key. Grounding reads only `payload.item` and the trace item.

### D. Item grammars

| Grammar | Example | Defined in |
| --- | --- | --- |
| Text span | `t:120-151`, `p3/t:120-151` | `text.js` |
| PDF box | `p3/box:x,y,w,h` | proef `PdfPane.tsx` (to move into stem) |
| Figure | figure IDs from `pdffigures.js` | `pdffigures.js` |

### E. Result message

The `links` message proef consumes: `utteranceId`, `sessionId`, `text`, `words` (with timings), `links` (each with `word`, `word_index`, `item`, `method`, `event_type`), `clauses`, `context` (what the page recorded at key-down).

### F. The `stem:` annotation vocabulary

proef writes Web Annotations with `stem:kind`, `stem:utterance`, `stem:link`, `stem:rects`, `stem:figure`, `stem:item`, `stem:name`, `stem:position`, and its LaTeX loop reads `stem:utterance`, `stem:kind` and `stem:figure` back. The namespace is stem's, so stem publishes it as a JSON-LD context.

### G. Command line and environment

`stem serve` with `--host`, `--port`, `--memory`, `--mock`, `--tiled-uri`, `--tiled-api-key`, `--model`; environment variables `STEM_TOKENS`, `STEM_TILED_API_KEY`, `STEM_TILED_URI`.

### H. Shared Tiled

stem writes under the root container `stem`; proef writes its trail under `proef` on the same server. Root keys and specs stay distinct.

## Compatibility rules

1. **v0 is additive only.** New optional fields, new event types, new item grammars, new endpoints, new message types. Nothing in the freeze list is renamed, removed or changed in meaning.
2. **Item strings stay.** New structured targets (layer URI, world coordinates, footprint) travel beside `payload.item`, never instead of it. A v0 client that sends only `item` keeps working exactly as now.
3. **Unknown fields are ignored.** On both sides: stem accepts unknown payload fields, and the reference clients ignore unknown message fields and message types.
4. **Version handshake.** `/health` and `POST /sessions` report `contract: "0.x"`. A client may declare the version it was built for; no declaration means 0.0.
5. **Package versions follow the contract.** stemwerk 0.N.x is contract 0.N, and each minor only adds. proef pins `stemwerk<1` now and raises its floor to the minor it needs once that is released; its CI keeps testing against stem's main.
6. **Removal needs a major version.** Deprecated fields are marked in the schema and kept until contract 1.0 (Phase 6), with proef moved first.

## Work items

### 1. Write the freeze down

- [x] `docs/contract/v0.md`: parts A–H above as the normative text.
- [x] Move the PDF box grammar from proef into `text.js` (or a new `items.js`), with proef importing it. Exported names stay in place. (stem side done in `items.js`; proef switches to it after stemwerk 0.1.0 is on PyPI.)

### 2. Schemas

- [x] `schemas/v0/`: JSON Schemas for session, clock reply, utterance upload, event, trace sample, each stream message, and the item grammars as patterns. Generated from the pydantic models where they exist; written by hand for JS-side shapes.
- [x] `schemas/v0/stem.jsonld`: the `stem:` context.
- [x] `.d.ts` declarations for the reference clients, so proef can drop `declare module "@stem/clients/*"` and get type checks.
- [x] stem validates incoming records against the schemas in log-only mode (a warning, never a rejection) within v0.

### 3. The proef guard in CI

- [x] **Golden fixtures.** Record one proef session (session creation, two uploads with event and trace windows, the stream messages) into `conformance/fixtures/proef/`. A stem test replays them and checks that every record validates and that grounding gives the same links.
- [x] **Export surface test.** A JS test that imports each module in part B and fails if a name proef uses disappears.
- [x] **Pre-merge proef job.** On every stem pull request: check out proef's main, install stem from the pull request, run proef's pytest, the dashboard tests and build, and `scripts/smoke-up.sh`. Keep the existing post-merge dispatch as well.
- [x] **Round trip in the smoke test.** `smoke-up.sh` today checks health, the dashboard and the trail, but sends no utterance. Add one mock-speech utterance with a `select` event and check that a link comes back with the expected `item`. This lands in proef, written together with the stem job.

### 4. Version handshake and release

- [x] `contract` field on `/health` and on session creation.
- [ ] Release stemwerk 0.1.0 as contract 0.1; proef pins `<1`.

### 5. First additive extension: located targets (Phase 4, amended)

Phase 4 as planned, with these additions so map and spectrum viewers fit without a later break:

- [x] **Layer kinds.** `image`, `label`, `spectral_cube` (axes y, x, channel; index-to-world transform for the spatial axes; a channel-to-energy transform with units such as eV or cm-1), `spectrum`.
- [x] **Derived layers.** A layer that is not a Tiled node in its own right (the mean spectrum of a region of a cube) is declared with its source URI, the region and the reduction, so it can be recomputed and resolved.
- [x] **Structured target on events.** Optional `target` beside `payload.item`: layer URI, world coordinates or ray, footprint, and the item when resolved.
- [x] **New annotation events.** `range` (an interval on a spectral axis), `roi` (box, polygon, lasso, or a mask reference), `joint` (a region plus a range).
- [x] **Linked views.** An optional `view_group` on events, so a word said while looking at a spectrum can resolve to the map region that produced it.
- [x] **New item grammars** for clients that send strings only: pixel, region and range forms with a layer prefix, following the `p3/...` pattern.

proef needs no change for any of this.

## Deliverable

Contract v0 written down with schemas; a stem CI that runs proef before merging; stemwerk 0.1.0; then contract 0.2 with located targets and the spectral additions.

## Toy application

None new for items 1–4: proef is the toy, and the guard is the test. Item 5 uses the Phase 4 zoomable COCO image, plus a synthetic spectral cube view built by kaart as its first deliverable.

## Test protocol

1. Run stem's full CI on a branch that renames an export proef uses; the guard must fail before merge.
2. Run it on a branch that adds an optional field to events and a new message type; proef must pass unchanged.
3. Replay the golden fixtures on the released 0.1.0 and on the 0.2 branch; links must be identical.
4. Run `proef up --mock-speech` against the 0.2 branch and do one spoken edit on the fixture paper.

## Acceptance criteria (proposed)

| Criterion | Target |
| --- | --- |
| Every part of the freeze list has a schema or a named test | yes |
| A breaking change to the freeze list fails stem CI before merge | yes |
| proef passes unchanged on contract 0.1 and 0.2 | yes |
| Golden fixture links identical across 0.1 and 0.2 | yes |
| Log-only validation shows no warnings on proef traffic | yes |

## Effect on other phase documents

- **README table:** insert 2b between 2 and 3.
- **Phase 3:** new fields in the result message (terms, commands) are optional and added to `schemas/`; the proef guard must pass.
- **Phase 4:** gains the additions under work item 5.
- **Phase 6:** starts from `schemas/v0` and the conformance fixtures instead of from nothing; its open question on versioning is answered by the compatibility rules above.

## Open questions

- Whether the schemas and JS clients should also ship as a small package of their own (so a viewer depends on the contract without installing the service), or stay inside stemwerk for now.
- Whether log-only validation should become strict at 0.2 for applications that declare 0.2.
- Wire format question from Phase 6 (OpenTelemetry conventions or stem schema): deferred; v0 keeps the stem schema.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
| 2026-12-14 | Item 5 shipped as contract 0.2: the structured target is called `locus` (`payload.target` was already taken by the accessibility description); view states are `view` events with a linear screen transform per axis; pixel items list indices in the layer's axis order | `target` would have changed meaning for existing a11y payloads; a linear transform per axis covers maps and spectra and makes replay exact; screen order would differ between viewers |
| 2026-12-14 | Conformance check added now (replay of view states, half-pixel round trip, item-locus agreement), not left to Phase 6 | The first browser run of the toy showed why: it found a pan logged only at its end and pixel items in screen order |
| 2026-12-14 | Box and figure grammars live in a new `clients/js/items.js` (with `tegel_stem/items.py`); `text.js` keeps its span functions | proef also parses figure items; one module for all grammars, and proef moves to it once it pins stemwerk 0.1 |
| 2026-12-14 | The golden proef fixture is synthetic, built from proef's request shapes through the new recorder (`stem serve --record`); a recording of a real session can be added beside it | No browser session could be recorded from here; the recorder makes the real one a drop-in |
| 2026-12-14 | Schemas are hand-written; a test checks every pydantic API field appears in its schema | Generation would put pydantic's naming in the contract; the test stops drift either way |
| 2026-12-14 | `/health` reports `contract.version` with the log-only counters; sessions carry `contract` and `client_contract` | Handshake and drift visible in one place |
| 2026-12-14 | stemwerk 0.1.0 is not released by this change; proef pins `>=0.0.1,<1` | proef's publish workflow installs stem from PyPI |
| 2026-12-14 | Applications pin below 1.0, not below the next minor | Each 0.x minor only adds (rule 1); a `<0.2` pin would have kept proef from the viewer additions in 0.2 |
