# Phase 0 — Foundations

**Status:** planned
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

Out: audio, events, ontologies.

## Work items

- [ ] Package skeleton, `pyproject.toml`, pre-commit, CI workflow.
- [ ] Tiled config and a `store` module that creates a session container with metadata.
- [ ] FastAPI app, settings, HTTPS dev certificates, token stub.
- [ ] Session endpoints writing to Tiled.
- [ ] Clock endpoint returning server time in UTC ms.
- [ ] `clients/js/clock.js`: offset estimation every few minutes.
- [ ] Toy application.
- [ ] Setup notes for Spark and Mac in the README.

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

## Open questions

- Postgres or SQLite behind Tiled for development.
- Where Tiled runs in production: same Spark or a shared facility instance.

## Amendments

| Date | Change | Reason |
| --- | --- | --- |
