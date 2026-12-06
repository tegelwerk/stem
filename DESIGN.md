# GLOSSY — Design

**G**rounded **L**anguage, **O**ntology and **S**peech for **S**cientific imager**Y**

Version 0.1 · 2026-12-04 · Peter Zwart

An expert walking through a 2D or 3D image stack knows what each region is and why. Speech while pointing captures both, at the speed of talking. GLOSSY records push-to-talk audio, transcribes it with word-level timing, matches the words against a preloaded ontology, and links each word span to the data items the expert was pointing at. The output is grounded annotation: a region or segment, an ontology term, and the expert's own words, ready to export as training data.

## 1. Purpose

- Make annotation of scientific image stacks run at the speed of talking.
- Keep the raw evidence (audio, transcript, event log) untouched, so every derived label can be traced and re-derived.
- Serve any browser-based application through one external service and one application contract.

## 2. Scope

GLOSSY is domain-agnostic infrastructure. It knows nothing about samples, organelles or spectra until a session loads an ontology.

In scope:

- Receiving push-to-talk audio from partner applications.
- Transcription with word-level timestamps, biased toward the loaded vocabulary.
- An event log that any partner application in a session writes to.
- Time-based grounding of words to events and data items.
- Extraction of ontology terms, commands and attributes into a schema the session defines.
- Export of grounded annotations with provenance.
- The application contract: specification, JSON Schemas and conformance suite.

Out of scope:

- The display layer. Rendering, zoom, picking and telemetry are built by each partner application to meet the contract.
- Image processing and segmentation.
- Continuous streaming dictation.
- Routing of action items to task systems.
- Ontology authoring. Ontologies are written elsewhere and loaded in.

## 3. Architecture

```mermaid
flowchart TB
  subgraph Apps["Partner applications (implement the GLOSSY contract)"]
    V[Image and spectral viewer]
    P[Phone capture page]
    L[Logbook page]
  end
  subgraph Svc["GLOSSY service"]
    API[API and sessions<br/>uploads, clock sync, session terms]
    T[(Tiled store, append-only<br/>audio, utterances, events, traces)]
    S1[1 Transcribe<br/>Whisper, word times]
    S2[2 Ground<br/>words to events and items]
    S3[3 Extract<br/>terms, commands]
    S4[4 Resolve<br/>draft annotations]
    O[Ontology registry<br/>terms, aliases, commands, schema]
    X[Export<br/>JSONL, Web Annotation, RO-Crate]
    R[LiteLLM router]
  end
  Apps -- audio, events, traces --> API
  API --> T
  T -- queued per utterance --> S1 --> S2 --> S3 --> S4
  O -- prompt --> S1
  O -- match targets --> S3
  S3 -. soft matching .-> R
  S4 -- results, commands --> API
  API -- results --> Apps
  S4 --> X
```

Partner applications upload finished clips, events and pointer traces. The API writes them to an append-only Tiled store and queues each utterance. Four stages turn it into draft annotations; the ontology supplies both the transcription prompt and the extraction targets. Grounding is the step that makes the output usable as training data.

## 4. Data model

Every record carries a UUID and a session ID. Raw records are append-only. Derived records point back to them and carry a version, so a new ontology or model adds results without overwriting old ones.

| Record | Kind | Key fields | Written by |
| --- | --- | --- | --- |
| Session | context | session ID, ontology name and version, clients with declared conformance level, clock offsets | application at start |
| Utterance | raw | utterance ID (client-generated), speaker, press start and end (raw and corrected), audio asset, context snapshot | application |
| Event | raw | event ID, client ID, type, timestamp (raw and corrected), world coordinates or ray, pointer footprint, layer URIs, payload | application |
| Pointer trace | raw | utterance ID, samples with time, world coordinates, footprint | application |
| Layer | raw | Tiled URI, kind, shape, index-to-world transform, units, pyramid level, segmentation version | application |
| Transcript | derived | utterance ID, text, words with start, end and confidence, model and version, prompt | transcription worker |
| Link | derived | utterance ID, word span, event ID or trace sample, time gap, method (click, selection, dwell), confidence | grounding step |
| Extraction | derived | utterance ID, word span, ontology term ID, attributes, linked event IDs, method (rule, fuzzy, LLM), model, version | extraction step |
| Annotation | export view | target (dataset and selector or segment IDs), term, verbatim words, speaker, provenance chain | export step |

Timestamps are UTC milliseconds. The server does not interpret free-form event payloads; it stores them and hands them to extraction and export.

### Storage in Tiled

Each session is a Tiled container. Utterances, events, pointer traces, layers and every derived record type are tables inside it; audio clips are assets. Ontology versions and model versions live in metadata. Existing Tiled clients and dashboards read everything directly. Write rates for pointer traces are kept low by uploading one trace per utterance.

## 5. Ontology configuration

The vocabulary is preloaded from outside, registered once under a name and version, and selected per session. Every derived record names the version it used.

A configuration has four parts:

1. **Terms.** ID (an ontology IRI where one exists), preferred label, spoken aliases, optional parents.
2. **Commands.** Patterns with typed slots: `label {selection} as {term}`, `merge {segment} with {segment}`, `split {segment}`, `switch to {sample}`, `undo`. A matched command is executed by the application, logged as an event, and kept as an extraction.
3. **Attributes and qualifiers.** Closed sets: confidence words (probably, maybe, definitely), state (damaged, partial), free measurement phrases.
4. **Output schema.** A JSON Schema every extraction must satisfy. LLM output that fails validation is stored as rejected, not dropped.

The configuration serves twice: its terms and aliases form the transcription prompt, and its terms, commands and schema are the extraction target. A session can add session-scoped terms at run time, such as sample aliases or the segment IDs of the current volume.

## 6. Capture

Capture is specified by GLOSSY and implemented by the partner application under the application contract (section 8).

- **Push-to-talk.** Holding a key (space bar by default) or a button records; release ends it. One press is one utterance (Opus in WebM, or what Safari supports). The application stamps press start and end and generates the utterance ID, so retried uploads are idempotent.
- **Events.** Clicks, selections, picks, box, sphere and polygon placement, range selection, view-state changes and command results, each in world coordinates.
- **Pointer trace.** Sampled at 20 to 30 Hz into a rolling buffer of a few seconds. Only the window around a press is uploaded: the buffer before it, the press, and a short tail.
- **Offline safety.** Records are queued locally and retried until the server confirms.
- **Clock alignment.** Each application measures its offset to the server at session start and every few minutes. Records keep raw and corrected times. Several applications can share one session timeline.

## 7. Coordinate model and data references

A pointer position is useful only if it says which data item it touched and where that item lives. Every pointer sample and event is stored in data coordinates tied to a Tiled URI, so a link means the same thing at any zoom, pan, rotation or pyramid level.

| Space | Units | Defined by | Example |
| --- | --- | --- | --- |
| Screen | CSS pixels | browser | (412, 230) |
| View | camera state | application | zoom 4x, pan, slice 57, pyramid level 2 |
| World | physical units (nm, um, cm-1) | layer transforms | (12.3, 4.1, 8.0) um |
| Index | array index, fractional, level 0 | Tiled array node | (812.4, 270.9, 528) |
| Item | segment, peak, object | Tiled label array or table | segment 204 |
| Text span | characters of a page's text | `TextSurface` index, exported as Web Annotation selectors | `t:120-151`, in a PDF `p3/t:120-151` (docs/TEXT.md) |

- **Layer declaration.** For every layer on screen the application declares Tiled URI, kind, shape, index-to-world transform (scale and translation, as in OME-NGFF), units, displayed pyramid level, and segmentation version for label layers.
- **View transform.** The application exposes `screenToWorld(x, y)`. A 2D view returns a point; a 3D view returns a ray plus the pick hit when it has one; a spectrum view returns the x-axis value.
- **Pointer footprint.** Each sample stores the size of one screen pixel in world units times a tolerance radius. Zoomed out, the footprint grows, so grounding knows how precisely the expert could have pointed.
- **Item resolution on the server.** The server maps world to index coordinates per layer and reads the label array in Tiled at level 0 within the footprint. A 3D ray resolves to the first labelled segment along it. Boxes and spheres are stored as world-space geometry and resolved the same way. The segmentation URI and version are recorded, so resolution can be rerun when segmentation changes.

## 8. Application contract

The display layer belongs to the partner application. GLOSSY defines the contract the application must meet and ships the tests that check it; how the application meets it is work on the application side.

1. **Session protocol.** Join a session, run clock sync, put session ID and client ID on every record, upload each utterance under its client-generated UUID.
2. **Layer declaration.** As in section 7.
3. **Event schema.** A JSON Schema per event type: view-state change, pointer sample, click, selection, pick, box, sphere, polygon, range, command result. Each event carries world coordinates or a ray, the pointer footprint, and the URIs of the layers it touches. Screen coordinates are optional.
4. **Query and command interface.** `screenToWorld`, `pick`, `viewState`, and `execute(command)` for applications that accept voice commands.

| Level | The application implements | GLOSSY can then resolve |
| --- | --- | --- |
| 0 Capture | Session protocol and audio upload | Words and timing; screen positions if sent |
| 1 Located | Level 0, layer declaration, `screenToWorld`, view-state and pointer events | Data coordinates and Tiled items at any zoom, pan or pyramid level |
| 2 Annotating | Level 1, `pick`, annotation events (box, sphere, polygon, segment set, range) | Grounded annotations ready for export |
| 3 Interactive | Level 2 and `execute(command)`, each outcome logged | Voice commands that change the application |

**Accessibility route.** A page that is already accessible meets part of this contract. The element under the pointer has a role and an accessible name in the browser's accessibility tree, and SVG views can mark parts with the WAI-ARIA graphics roles. GLOSSY reads these, adds `data-glossy-item` and `data-glossy-uri` for the data reference, and uses named interactive elements as voice-command targets. Canvas and WebGL views get nothing from the tree for the image itself and still need `screenToWorld`. See docs/ACCESSIBILITY.md.

GLOSSY delivers the specification, the JSON Schemas and a conformance suite. The suite validates events against the schemas, replays logged view states against declared transforms, and checks that a screen-to-world round trip stays within half a pixel at every zoom and pyramid level. The session records each application's declared level and last conformance result, so exports can filter on how far a link can be trusted. Tools that cannot be modified can reach level 0 through a browser extension.

## 9. Processing pipeline

Each utterance passes through four queued stages. Each writes a new derived record and can be rerun with a different model or ontology version.

1. **Transcribe.** faster-whisper (large-v3 or turbo) with word timestamps. The prompt is built from ontology aliases and session terms.
2. **Ground.** For each word, collect events whose corrected time falls in the utterance window plus a margin (default 1.5 s before, 0.5 s after). Deictic words ("this", "here", "these", "that one") pair with the nearest explicit event; with none nearby, the pointer trace is used, preferring a dwell over mid-motion. Items are resolved per section 7. All candidates are kept with time gap and method.
3. **Extract.** Rules first: exact and fuzzy matches of aliases and command patterns. Soft matching then goes through LiteLLM to whichever model is configured, constrained to the output schema. Each extraction carries its word span, linked event IDs and the model name LiteLLM reports.
4. **Resolve.** Combine grounding and extraction into draft annotations: target, term, qualifiers, verbatim words. Commands are flagged for the application to execute; the outcome comes back as an event.

**Worked example.** The expert says "these are lipid droplets, and this one is probably a vacuole". A sphere placed 0.4 s before "these" covers segments 112, 118 and 131; a click on segment 204 falls 0.2 s after "this one". GLOSSY returns segments 112, 118 and 131 as lipid droplet, and segment 204 as vacuole with confidence "probably". Both point to the same utterance and keep the full sentence.

## 10. API

REST over HTTPS (browsers require a secure context for the microphone), plus a WebSocket per session.

| Method | Path | Purpose |
| --- | --- | --- |
| PUT | /ontologies/{name}/{version} | Register an ontology configuration |
| GET | /ontologies/{name}/{version} | Fetch a configuration |
| POST | /sessions | Open a session with an ontology version |
| POST | /sessions/{id}/clients | Register an application and its declared level |
| POST | /sessions/{id}/layers | Declare layers |
| POST | /sessions/{id}/terms | Add session-scoped terms |
| GET | /sessions/{id}/clock | Clock ping |
| PUT | /sessions/{id}/utterances/{uuid} | Upload audio, context and pointer trace (idempotent) |
| POST | /sessions/{id}/events | Batch upload of events |
| GET | /sessions/{id}/utterances/{uuid} | Transcript, links, extractions, status |
| POST | /sessions/{id}/reprocess | Rerun a stage with a new model or ontology version |
| GET | /sessions/{id}/export?format= | Export annotations (JSONL, Web Annotation, RO-Crate) |
| WS | /sessions/{id}/stream | Results and commands pushed as they are ready |

Authentication is a bearer token per user, with lab single sign-on later. Every write records user and client ID.

## 11. Training-data export

Each exported annotation is one grounded example: what was pointed at, what it was called, and how the expert said it.

- **Target:** dataset Tiled URI plus a selector (2D box or polygon, 3D box or sphere, segment ID list, spectral range).
- **Label:** ontology term ID and label, qualifiers, extraction method and confidence.
- **Language:** verbatim word span and full utterance text, with word times.
- **Grounding:** linked events and trace segment, with method and time gap.
- **Evidence:** reference to the audio asset.
- **Provenance:** speaker, ontology version, transcription and extraction model versions, application conformance level, as PROV-O activities and agents.

Formats: JSONL (one example per line, for training), W3C Web Annotation (for interchange), RO-Crate (for archiving a session with its data). Export filters set minimum grounding confidence, explicit events only or traces too, rule-matched only or LLM-assisted too, and minimum conformance level. Each export records its filter so a dataset can be rebuilt exactly.

## 12. MVP test

The MVP is proven with a two-image test application whose answers are known in advance.

**Test data.** COCO images with instance masks, loaded into Tiled. Its 80 classes form the test ontology. The Localized Narratives subset gives a reference for speech paired with mouse traces. Once the run passes on COCO, the same test moves to segmented grapevine petiole micro-CT.

**Test application.** A level 2 partner application built only for the test:

- Two panels side by side, each showing a random image from the Tiled collection.
- Panel size configurable in pixels, with independent zoom and pan per panel.
- Layer declaration for both images and their mask layers.
- Push-to-talk on the space bar, pointer sampling, clicks and box tool, all logged under the contract.
- A next button that draws a new pair and logs the change.

**Test run.** A tester works through a fixed number of pairs (for example 20), pointing at objects in either panel and naming them aloud, with and without clicking, at several zoom levels. Ground truth is the mask under the pointer and its class.

| Measure | What it checks |
| --- | --- |
| Term accuracy | Spoken class name matched to the right ontology term |
| Panel accuracy | Annotation attached to the correct image |
| Instance accuracy | Annotation resolved to the correct object mask |
| Zoom stability | Instance accuracy unchanged across panel sizes and zoom levels |
| Grounding method | Share resolved by click, by dwell, or not at all |
| Latency | Time from key release to annotation shown to the tester |

Pass thresholds are agreed before the run.

## 13. Deployment

First target is a single DGX Spark (Linux aarch64): the GLOSSY API, a Tiled server as the single store, LiteLLM as the router to the soft-matching model, and one GPU worker for transcription. The transcription backend sits behind an interface so a Mac can run mlx-whisper or whisper.cpp for development. On the Spark, check first for a CUDA aarch64 build of CTranslate2; otherwise run Whisper through PyTorch in an NVIDIA NGC container. Use a Python venv rather than mamba.

## 14. Risks

| Risk | Effect | Mitigation |
| --- | --- | --- |
| Clock drift between applications | Words link to the wrong event | Periodic offset measurement; keep all candidates with time gaps |
| Misheard domain terms | Wrong label | Ontology-biased prompt; fuzzy match restricted to session vocabulary; audio kept |
| Speech and pointing out of step | "This" lands on the previous target | Dwell-preferring trace grounding; asymmetric window; review view |
| Weak application transforms | Links resolve to wrong items | Conformance suite; level recorded per session; export filters |
| LLM over-reach | Labels the expert never said | Schema-constrained output; rule matches ranked first; method recorded |
| Recording people | Privacy and consent | Push-to-talk only; visible recording state; consent at login |

## 15. Open questions

- Does a spoken label apply to every instance of a segment class, or only instances inside the box or sphere?
- What review step sits between extraction and export: none, spot check, or confirm-each?
- Event wire format: OpenTelemetry browser conventions or a GLOSSY schema?
- Pass thresholds for the MVP test.

## 16. Phased plan

The implementation plan lives in [docs/phases/](docs/phases/README.md), one document per phase, each ending with a toy application and acceptance criteria:

0. Foundations: service, Tiled store, sessions, clock sync.
1. Push-to-talk and transcription.
2. Events and time linking.
3. Ontology and extraction.
4. Coordinate model and data items.
5. MVP two-image COCO test.
6. Application contract and conformance.
7. 3D and petiole micro-CT.
8. Logbook client.

## 17. Prior work

Speech paired with a pointer or gaze exists for natural images and chest X-rays; none offers a configurable service for segmented scientific volumes.

- [Localized Narratives](https://arxiv.org/abs/1912.03098): voice synchronized with mouse traces on about 849k images.
- [Chest X-ray eye-gaze and dictation dataset](https://pmc.ncbi.nlm.nih.gov/articles/PMC7994908) and [REFLACX](https://pmc.ncbi.nlm.nih.gov/articles/PMC9206650): radiologist dictation aligned with eye tracking.
- [DenseAnnotate](https://arxiv.org/pdf/2511.12452): audio-driven dense annotation of images and 3D assets.
