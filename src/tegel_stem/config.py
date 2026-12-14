"""Service settings, read from environment variables prefixed with STEM_."""

from __future__ import annotations

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="STEM_", env_file=".env", extra="ignore")

    # Tiled store
    tiled_uri: str = "http://127.0.0.1:8001"
    tiled_api_key: str | None = None
    tiled_root: str = "stem"

    # Bearer tokens accepted by the API, as "token:user" pairs separated by commas.
    # Phase 0 stub; replaced by real authentication later.
    tokens: str = "dev:dev-user"

    # Serve the toy applications and JS clients from the API (development only).
    serve_toys: bool = True
    # Folder holding toys/ and clients/. Empty: the current directory if it has
    # them, else the repository the package was installed from.
    static_root: str = ""

    # Mock mode: enables /mock endpoints and a mock clock configured by mock_clock.
    mock: bool = False
    # Mock clock spec, e.g. "offset_ms=250,drift_ppm=100,jitter_ms=5,delay_ms=20".
    mock_clock: str = ""

    # Transcription
    # Backend: mock, faster-whisper or mlx-whisper. Empty: mlx-whisper on Apple
    # Silicon, faster-whisper elsewhere, if installed; otherwise mock.
    transcriber: str = ""
    whisper_model: str = ""
    whisper_device: str = "auto"
    whisper_compute_type: str = "default"
    transcribe_prompt: str = ""
    workers: int = 1
    # Move each word's start to where its sound begins (see tegel_stem.onsets).
    refine_onsets: bool = True
    # Run one short silent clip through the model at startup so the first
    # real utterance does not wait for the model to load.
    warmup: bool = True
    # Calibration file written by `stem calibrate`; empty: ~/.stem/calibration.json
    calibration: str = ""
    # Record requests and stream messages as JSON lines here (conformance fixtures).
    record_dir: str = ""
    # Mock transcriber faults
    mock_transcribe_delay_ms: float = 0.0
    mock_transcribe_noise_ms: float = 0.0
    mock_transcribe_drop_rate: float = 0.0
    mock_transcribe_absorb_pauses: float = 0.0

    def token_map(self) -> dict[str, str]:
        pairs = [p.strip() for p in self.tokens.split(",") if p.strip()]
        out: dict[str, str] = {}
        for p in pairs:
            token, _, user = p.partition(":")
            out[token] = user or token
        return out
