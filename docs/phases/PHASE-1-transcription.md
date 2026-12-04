# Phase 1 — Push-to-talk and transcription

**Status:** planned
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

- [ ] Utterance table schema in Tiled and asset storage.
- [ ] Upload endpoint with idempotency.
- [ ] Queue (Redis or an in-process queue for development) and worker process.
- [ ] Spark backend: check CTranslate2 CUDA aarch64 build; fall back to PyTorch Whisper in an NGC container. Record the choice in Amendments.
- [ ] Mac backend.
- [ ] Mock transcriber backend that returns the script sent with mock audio (`glossy.mock.scripted_utterance`), for exact end-to-end tests without Whisper.
- [ ] WebSocket stream.
- [ ] JS recorder, key binding, offline queue.
- [ ] Toy application.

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

## Open questions

- Which Whisper variant gives the best latency and accuracy on the Spark.
- Retention policy for audio.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
