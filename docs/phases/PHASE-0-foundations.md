# Phase 0 — Foundations

**Status:** done (accepted 2026-12-04 on the Mac; Spark and phone checks deferred)
**Builds on:** nothing
**Design sections:** §3, §4 (Session), §6 (clock alignment), §10, §13

## Goal

A running GLOSSY service on the DGX Spark and on a Mac, with Tiled as its store, that can open a session and keep a browser's clock aligned with the server.

## Scope

In:

- Repository layout, Python package, venv setup for Spark (aarch64) and Mac.
- Tiled server configured as a writable store; one container per session.
- FastAPI app with HTTPS for local development (mkcert or self-signed).
- `POST /sessions`, `GET /sessions/{id}`, `GET /sessions/{id}/clock`.
- Bearer-token stub authentication.
- Clock offset estimation in the browser (ping exchange, median of N round trips).
- CI: lint, type check, unit tests.
- Mocks: server clock faults (offset, drift, jitter, response delay) switchable live in mock mode; browser clock skew and flaky network; scripted speech with known word timings and synthetic audio; a fake microphone stream.

Out: audio upload, events, ontologies.

## Work items

- [x] Package skeleton, `pyproject.toml`, pre-commit, CI workflow.
- [x] Tiled config and a `store` module that creates a session container with metadata (plus an in-memory store with the same interface).
- [x] FastAPI app, settings, HTTPS dev certificates (`glossy dev-cert`, or mkcert), token stub.
- [x] Session endpoints writing to Tiled.
- [x] Clock endpoint returning NTP-style timestamps in UTC ms.
- [x] `clients/js/clock.js`: offset estimation every few minutes.
- [x] Mocks: `glossy.clock.MockClock`, `PUT /mock/clock`, `clients/js/mock.js`, `glossy.mock.scripted_utterance`.
- [x] Toy application.
- [x] Headless browser test of the toy (`scripts/e2e_phase0.py`).
- [x] Setup notes for Spark and Mac in the README.

## Deliverable

`glossy serve` starts the API against a Tiled server; sessions appear as Tiled containers.

## Toy application: Session page

`toys/phase0-session/`: a single HTML page that opens a session, shows its ID, polls the clock endpoint and plots the measured offset and round-trip time over a few minutes. A link opens the session container in the Tiled browser.

## Test protocol

1. Start Tiled and GLOSSY on the Spark.
2. Open the toy page from a laptop and from a phone on the same network over HTTPS.
3. Let it run for 10 minutes.
4. Open the session container in Tiled and check its metadata.

## Acceptance criteria (proposed)

| Criterion | Target |
| --- | --- |
| Service starts on Spark and Mac from the README alone | yes |
| Session container visible in Tiled with metadata | yes |
| Offset estimate stable on LAN (spread over 10 min) | under 10 ms |
| Phone reaches the page over HTTPS with microphone permission prompt available | yes |
| CI green | yes |

## Results so far

Cloud workspace (x86_64, no GPU), Tiled 0.2.23, headless Chrome, 2026-12-04:

| Check | Result |
| --- | --- |
| Python tests (memory store and live Tiled) | 12 passed |
| JS tests (estimator, mocks) | 6 passed |
| Session container in Tiled with metadata and spec | yes |
| HTTPS with dev certificate | yes |
| Estimated offset, no faults | 0.3 ms |
| Server clock +500 ms | 500.4 ms estimated |
| Browser clock −300 ms on top | 800.3 ms (expected 800) |
| 80 ms extra uplink delay | 840.6 ms (expected 840: half the asymmetry) |
| Server jitter 5 ms and 20 % failed requests | −0.2 ms (expected 0) |

Mac (Apple Silicon, Python 3.11, mamba env), 2026-12-04: Python tests passed, including live Tiled; toy page tested by hand.

Still to do: run on the DGX Spark from the README alone, run the toy page on the Mac, open the page from a phone over HTTPS, and a 10-minute stability run on the LAN.

## Open questions

- Postgres or SQLite behind Tiled for development.
- Where Tiled runs in production: same Spark or a shared facility instance.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
| 2026-12-04 | Mocks added to scope: clock faults, network faults, scripted speech, fake microphone | Test time and speech handling without a person or a misbehaving network |
| 2026-12-04 | Clock endpoint returns t0, t1, t2 (NTP style) rather than one timestamp | Lets the client separate offset from round-trip delay |
| 2026-12-04 | Tiled API keys must be alphanumeric | Tiled rejects other characters at startup |
| 2026-12-04 | Toy and client folders found from GLOSSY_STATIC_ROOT, then the working directory, then the source tree | The installed package location was not the repo on the Mac |
| 2026-12-04 | Phase accepted on the Mac; Spark and phone checks deferred to the start of Phase 1 | Mac results sufficient to proceed |
