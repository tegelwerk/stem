# Phase 1 — Push-to-talk and transcription

**Status:** done (accepted 2026-12-04 on the Mac with mlx-whisper; Spark run with faster-whisper deferred)
**Builds on:** Phase 0
**Design sections:** §4 (Utterance, Transcript), §6 (push-to-talk, offline safety), §9 step 1, §10, §13

## Goal

Hold a key, speak, release, and get back a transcript with word-level timing, with the audio stored in Tiled.

## Scope

In:

- `PUT /sessions/{id}/utterances/{uuid}`: audio upload with context, idempotent on the client UUID.
- Audio stored as a Tiled asset; utterance row in the session's utterance table.
- Job queue and a transcription worker (faster-whisper, word timestamps) behind a backend interface; mlx-whisper or whisper.cpp backend for the Mac.
- Transcript records with model name, version and prompt.
- `GET /sessions/{id}/utterances/{uuid}` and the session WebSocket pushing results.
- JS helpers: recorder (WebM/Opus and Safari format), push-to-talk key binding, IndexedDB upload queue with retry.

Out: events, ontology prompt (a fixed prompt string is allowed), extraction.

## Work items

- [x] Utterance storage in Tiled: one container per utterance, audio as the uploaded bytes, versioned transcripts.
- [x] Upload endpoint with idempotency (`PUT /sessions/{id}/utterances/{uuid}`, 201 new, 200 repeat).
- [x] In-process queue and workers; unfinished utterances re-queued at startup.
- [x] faster-whisper backend written. - [ ] Spark: check CTranslate2 CUDA aarch64 build; fall back to PyTorch Whisper in an NGC container. Record the choice in Amendments.
- [x] Mac backend (mlx-whisper).
- [x] Mock transcriber that returns the script sent with mock audio, with switchable delay, word-time noise and dropped words.
- [x] WebSocket stream (`/sessions/{id}/stream`).
- [x] JS recorder, space-bar and button push-to-talk, IndexedDB upload queue with ordered retries.
- [x] Toy application, browser end-to-end test (`scripts/e2e_phase1.py`) and Whisper benchmark (`scripts/bench_phase1.py`).

## Deliverable

Utterances go from browser to Tiled and come back as transcripts with word timings, including after a dropped connection.

## Toy application: Talk box

`toys/phase1-talkbox/`: a page with a large push-to-talk button and space-bar binding. Each utterance appears as a row with the transcript, each word shown on a time ruler, an audio player, latency, and a sync status. A switch simulates going offline.

## Test protocol

1. Read a fixed script of 30 phrases (mixed lengths, 1 to 10 s), including 10 with scientific terms.
2. Repeat 10 phrases with the network switched off, then on.
3. Resend 5 utterances with the same UUID.

## Acceptance criteria (proposed)

| Criterion | Target |
| --- | --- |
| Word error rate on the general phrases | under 10 % |
| Release-to-transcript latency for a 5 s clip on the Spark | under 2 s median |
| Word timestamps within 150 ms of manual marks (10 phrases) | 90 % of words |
| Offline utterances delivered after reconnect | all |
| Duplicate uploads create no duplicate records | yes |
| Audio playable from Tiled | yes |

## Results so far

Cloud workspace (x86_64, no GPU), Tiled 0.2.23, headless Chrome, mock transcriber, 2026-12-04:

| Check | Result |
| --- | --- |
| Python tests (memory store and live Tiled) | 23 passed |
| JS tests | 11 passed |
| Scripted utterances recorded as WebM/Opus in the browser, transcribed, words in order | pass |
| Space-bar push-to-talk | pass |
| Two clips recorded offline, held, delivered after reconnect | pass |
| Resent clip: one record, reported as duplicate | pass |
| Uploads failing for 7 attempts, then delivered in order | pass |
| Audio fetched back from Tiled for every utterance | pass |
| Release to transcript, pipeline overhead with a zero-time transcriber | 365 ms median |

The overhead was 1,142 ms before node handles were cached and the uploaded audio was handed straight to the worker; Whisper's own time adds to the 365 ms.

Mac (Apple Silicon), mlx-whisper large-v3-turbo, speech from `say`, 2026-12-04, first run:

| Criterion | Result | Target |
| --- | --- | --- |
| Word error rate, general phrases | 1.3 % | < 10 % |
| Word error rate, scientific phrases | 2.8 % ("phloem" heard as "Flo-Am") | reported |
| Upload to transcript, median, 4 to 6.5 s clips | 836 ms (Whisper 640 ms) | < 2000 ms |
| First clip after start | 32.9 s (model loading) | |
| Word starts within 150 ms | 7.8 % (median error 320 ms, 90th percentile 400 ms) | >= 90 % |

The timing failure is systematic: Whisper's word starts absorb the silence before a word, so after a pause a word appears to start where the previous one ended. This is the case GLOSSY cares most about (pausing while pointing). Fixes added the same day, to be re-measured on the Mac:

- Onset refinement (`glossy.onsets`): within each word's window, the start moves to where the sound begins; a pause of at least 60 ms is required when the window opens inside the previous word's sound. Whisper's own times are kept beside the refined ones. With a Whisper-like mock (pauses absorbed, 40 to 80 ms jitter on word times) refinement puts 99 to 100 % of starts within 150 ms, median error 0 ms.
- Per-machine calibration (`glossy calibrate`): live clips through the running server, grid search over the onset detector and a constant offset, two-fold held-out check, defaults kept unless the fit is clearly better. Profiles are stored per transcriber in `~/.glossy/calibration.json` and loaded at startup.
- Model warm-up at startup, so the first clip does not wait for the model to load.

Mac re-run after the fixes, same day:

| Criterion | Before fixes | Default refinement | Calibrated | Target |
| --- | --- | --- | --- | --- |
| Word error rate, general phrases | 1.3 % | 0.0 % | | < 10 % |
| Word error rate, scientific phrases | 2.8 % | 2.8 % ("phloem" heard as "Flo-Am") | | reported |
| Upload to transcript, median, 4 to 6.5 s clips | 836 ms | 801 ms (Whisper 628 ms) | | < 2000 ms |
| First clip after start | 32.9 s | 914 ms (warm-up) | | |
| Word starts within 150 ms | 7.8 % | 94.4 % | 97.6 % (96.8 % held out) | >= 90 % |
| Word start error, median | 320 ms | 10 ms | 10 ms | |
| Whisper alone, median signed error | | −370 ms (early) | | |

Calibrated profile for mlx-whisper large-v3-turbo on the Mac: rel 0.18, min_run_frames 3, lookahead_ms 0, gap_ms 40, offset_ms −20.

All Phase 1 criteria pass. The one recognition error left (phloem) is the case the ontology-built prompt in Phase 3 addresses.

## Open questions

- Which Whisper variant gives the best latency and accuracy on the Spark.
- Retention policy for audio.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
| 2026-12-04 | Audio kept as the uploaded encoded bytes (uint8 array node with its MIME type), not as decoded PCM or a Tiled asset | No re-encoding loss; works with Tiled's writable array nodes |
| 2026-12-04 | One Tiled container per utterance, transcripts as versioned children; tables deferred to Phase 2 | Utterance volume is low; events in Phase 2 need tables |
| 2026-12-04 | "processing" announced on the stream but not written to the store | Saves a Tiled round trip; restart re-queues anything still "queued" |
| 2026-12-04 | Retries keep order: the oldest clip is retried and newer ones wait behind it | Utterances reach the server in the order they were spoken |
| 2026-12-04 | Word timing criterion measured against synthesised clips with known word starts instead of manual marks | Repeatable without a person; same 150 ms threshold |
| 2026-12-04 | `?token=` accepted besides the bearer header | `<audio src>` and WebSockets cannot set headers |
| 2026-12-04 | Word onset refinement after transcription, on by default; Whisper's times kept as `whisper_start_ms` and `whisper_end_ms` | Mac benchmark: Whisper alone put 7.8 % of starts within 150 ms |
| 2026-12-04 | Per-machine calibration profiles (`glossy calibrate`), loaded at startup per transcriber and model | Timing behaviour differs by transcriber, model and machine |
| 2026-12-04 | Benchmark timing clips use two pause lengths (150 and 600 ms) and report signed error | Pointing pauses vary; the sign tells early from late |
| 2026-12-04 | Model warm-up at startup | First clip took 33 s on the Mac while the model loaded |
| 2026-12-04 | Phase accepted on the Mac; Spark (faster-whisper, espeak-ng) deferred | Mac results meet every criterion |
