# stem

*stem* is Dutch for both "voice" and "vote". Part of [tegelwerk](https://github.com/tegelwerk). Formerly GLOSSY (phzwart/glossy).

Push-to-talk annotation for scientific images: an expert points and speaks, and stem links each word to the data item being pointed at, against a preloaded ontology. See [DESIGN.md](DESIGN.md) and the [phase plan](docs/phases/README.md).

**Status:** Phases 0, 1 and 2 done (accepted on a Mac with mlx-whisper and a guided human test). Next: Phase 3, ontology and extraction.

## Setup

On PyPI as `stemwerk` (the name `stem` was taken); the proef editor installs it for you (`pip install "proefwerk[mac]"`). Python 3.11 or newer. Use a plain venv (mamba is not needed and is unreliable on the DGX Spark).

```bash
pip install "stemwerk[server,mlx]"       # Mac (Apple silicon): mlx-whisper on Metal
pip install "stemwerk[server,whisper]"   # the Spark or any Linux: faster-whisper (CUDA when present)
```

Always pick the speech engine for the machine: without `[mlx]` or `[whisper]` there is none. `stem serve` then falls back to the mock transcriber, and `--transcriber mlx-whisper` (what proef's `start_all.sh` asks for on a Mac) stops with `No module named 'mlx_whisper'`. To add it afterwards: `pip install mlx-whisper` (or `faster-whisper`).

| Needed for | macOS (Apple silicon) | Linux (the Spark, workstations) |
|---|---|---|
| speech engine | `[mlx]`: mlx-whisper | `[whisper]`: faster-whisper |
| ffmpeg (decodes the browser's audio) | `brew install ffmpeg` or `conda install -c conda-forge ffmpeg` | `apt install ffmpeg` or conda-forge |
| the Whisper model (about 1.5 GB for large-v3-turbo) | downloaded on the first start, then cached | same |
| Tiled (sessions, audio, transcripts) | `[server]` | `[server]` |

From a clone, for development:

```bash
git clone https://github.com/tegelwerk/stem && cd stem
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev,server,mlx]"       # Linux: [dev,server,whisper]; tests alone need only [dev]
```

The same commands work on the DGX Spark (Linux aarch64) and on a Mac (Apple silicon).

## Run

Start a writable Tiled server (a temporary one for development):

```bash
tiled serve catalog --temp --api-key secret --port 8001
```

For a persistent store, initialise a catalog once and give Tiled a data directory:

```bash
tiled serve catalog ./stem-catalog.db --init --write ./stem-data --api-key secret --port 8001
```

Start stem:

```bash
export STEM_TILED_URI=http://127.0.0.1:8001 STEM_TILED_API_KEY=secret
stem serve --port 8443
```

Without Tiled, `stem serve --memory` keeps sessions in memory.

The proef editor writes its edit trail (remarks, proposals, decisions, model calls) to the same Tiled server, under `proef/` beside `stem/`; each proposal names the stem utterances behind it as `<session>/<utterance>`.

The transcriber is picked automatically (mlx-whisper on a Mac, faster-whisper elsewhere, if installed; otherwise the mock). Choose it explicitly with `--transcriber mock|mlx-whisper|faster-whisper` and `--model <name>`. The startup lines say which transcriber and which toy folder are in use.

Open <http://127.0.0.1:8443/> for the list of toy pages:

- `phase0-session`: clock sync and clock faults
- `phase1-talkbox`: hold space (or the button), speak, release; transcripts with word timings, audio playback, offline and failure switches
- `a11y-probe`: a labelled SVG petiole section next to the same picture in a canvas; hover to see what stem can read from the accessibility tree (docs/ACCESSIBILITY.md)
- `text-annotate`: talk while resting on a word or selecting a passage; links come back as highlighted spans and W3C Web Annotation JSON (docs/TEXT.md)
- `pdf-annotate`: the same on a PDF rendered with pdf.js (loads a sample LaTeX paper, or any PDF you pick); annotations are anchored by page and quote, and `proef latex edit` (in tegelwerk/proef) turns them into reviewed edits of the LaTeX source
- `phase2-click-and-say`: point at shapes (click or rest) while saying "this one", "that one"; each deictic is linked to a shape, shown on a timeline; scripted scenarios and a guided test that scores you

### HTTPS, needed for phones and the microphone

Browsers only allow microphone access on `https://` or `localhost`. To reach the service from a phone or another computer:

```bash
# preferred: mkcert, then install its root CA on the phone
mkcert -install && mkcert -cert-file certs/cert.pem -key-file certs/key.pem localhost 127.0.0.1 <spark-hostname> <spark-ip>
# fallback: self-signed (the browser warns once)
stem dev-cert --name <spark-hostname> --ip <spark-ip>

stem serve --host 0.0.0.0 --port 8443 --cert certs/cert.pem --key certs/key.pem
```

Then open `https://<spark-hostname>:8443/toys/phase0-session/`.

## Mocks

Everything time- and speech-dependent can be faked, so tests do not need a person, a microphone or a well-behaved network.

| What | Where | How |
| --- | --- | --- |
| Server clock offset, drift, jitter, response delay | `tegel_stem.clock.MockClock` | `stem serve --mock --mock-clock "offset_ms=250,drift_ppm=100,jitter_ms=5,delay_ms=20"`; change live with `PUT /mock/clock` |
| Browser clock offset and drift | `clients/js/mock.js` `skewedNow` | pass as `now` to `ClockSync` |
| Network delay (asymmetric), jitter, failures | `clients/js/mock.js` `flakyFetch` | pass as `fetch` to `ClockSync` |
| Scripted speech with known word timings, plus audio | `tegel_stem.mock.scripted_utterance` | `.to_wav_bytes()`, `.script_json()` |
| Fake microphone | `clients/js/mock.js` `mockMicrophone` | a `MediaStream` playing one tone per scripted word |
| Transcriber that returns the script | `tegel_stem.transcribe.MockTranscriber` | `--transcriber mock`; with mock audio it returns the script and its exact word times |
| Transcriber faults: delay, word-time noise, dropped words | same | `PUT /mock/transcriber` or the Talk box controls |
| Offline, failing or slow uploads | Talk box page | offline switch, fail rate, delay |

The Phase 0 toy page exposes the clock faults as controls. With `--mock`, set a server offset of 500 ms and watch the estimated offset follow it; add 80 ms of uplink delay and see the estimate shift by half the asymmetry.

## Test

```bash
pytest                                   # starts a temporary Tiled server for the store tests
node --test clients/js/test/*.test.mjs   # clock estimator, mocks, upload queue, item grammars, client surface
ruff check . && mypy src
```

## The application contract

What partner applications (proef, viewers, the toys) may rely on is written down in [docs/contract/v0.md](docs/contract/v0.md), with JSON Schemas in `schemas/v0/` and type declarations beside each browser client. Within v0 it only grows; `/health` reports the contract version and a count of records that did not match the schemas (checked, logged, never rejected). Applications pin below 1.0 (`stemwerk<1`): every 0.x minor only adds.

Three guards keep proef working:

- `tests/test_conformance_fixtures.py` replays recorded sessions in `conformance/fixtures/<app>/` and requires the same links. Record a real session with `stem serve --record DIR` and drop the file there; `conformance/make_proef_fixture.py` writes the synthetic one.
- `clients/js/test/surface.test.mjs` fails when an export, method or property listed in `conformance/proef-surface.json` disappears.
- The `proef` job in CI runs proef's tests, builds its dashboard against these clients and runs `proef up` end to end, on every pull request.

Browser checks with Playwright (`pip install playwright && playwright install chromium`), against a running server:

```bash
stem serve --mock --transcriber mock --port 8443
python scripts/e2e_phase0.py            # clock faults
python scripts/e2e_phase1.py            # scripted utterances, space bar, offline, duplicates, failures, audio
python scripts/e2e_phase2.py            # 40 scripted utterances with clicks and dwells, clock-error sweep
```

### Live benchmark and per-machine calibration

With a server running on this machine (speech is synthesised with `say` on a Mac or `espeak-ng` on Linux; `--tts mock` with the mock transcriber):

```bash
stem serve --memory --transcriber mlx-whisper --port 8443   # Mac; faster-whisper on the Spark
stem bench          # word error rate, latency, word timing against the Phase 1 targets
stem calibrate      # fit word-timing settings for this transcriber on this machine
# restart stem serve: it prints "word timing: calibrated <date>"
stem bench          # confirm
```

`stem calibrate` saves one profile per transcriber and model in `~/.stem/calibration.json` (set `STEM_CALIBRATION` to use another file). It keeps the defaults unless the fitted settings are clearly better, including on clips held out of the fit. `/health` shows which timing settings are in use.

## Layout

```
src/tegel_stem/        service: api/, store.py (Tiled), pipeline.py, transcribe.py, clock.py, mock/, cli.py
clients/js/        browser clients (with .d.ts): a11y.js, text.js, items.js, pdffigures.js, clock.js, mock.js, recorder.js, uploader.js, stream.js, events.js
schemas/v0/        JSON Schemas of the application contract, stem.jsonld
conformance/       recorded application sessions and client surfaces that CI replays and checks
toys/              one throwaway partner application per phase
docs/contract/     the application contract
docs/phases/       implementation plan, one document per phase
tests/
```

## The LaTeX editor

The LaTeX editor that uses stem for push-to-talk review lives in [tegelwerk/proef](https://github.com/tegelwerk/proef). Its `start_all.sh` starts the whole stack (Tiled, stem, editor, dashboard). Use `./start.sh` here to run Tiled and stem on their own.
