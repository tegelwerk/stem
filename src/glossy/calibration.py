"""Per-machine calibration profiles.

A calibration file holds one profile per transcriber ("backend:model"), each
with the word-timing parameters that ``glossy calibrate`` found best on that
machine, plus the measurements behind them. The server loads the file at
startup and uses the profile that matches its transcriber.

Default location: ~/.glossy/calibration.json (override with GLOSSY_CALIBRATION).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from glossy.onsets import DEFAULT_PARAMS


def default_path() -> Path:
    return Path(
        os.environ.get("GLOSSY_CALIBRATION") or Path.home() / ".glossy" / "calibration.json"
    )


def profile_key(backend: str, model: str) -> str:
    return f"{backend}:{model}"


def load(path: str | Path | None = None) -> dict[str, Any]:
    p = Path(path) if path else default_path()
    if not p.is_file():
        return {"profiles": {}}
    try:
        data = json.loads(p.read_text())
    except (OSError, json.JSONDecodeError):
        return {"profiles": {}}
    data.setdefault("profiles", {})
    return data


def save(profile: dict[str, Any], path: str | Path | None = None) -> Path:
    p = Path(path) if path else default_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    data = load(p)
    data["profiles"][profile["key"]] = profile
    p.write_text(json.dumps(data, indent=2))
    return p


def timing_params(
    backend: str, model: str, path: str | Path | None = None
) -> tuple[dict[str, float], str]:
    """Parameters for this transcriber, and where they came from."""
    prof = load(path)["profiles"].get(profile_key(backend, model))
    if prof and "params" in prof:
        return {**DEFAULT_PARAMS, **prof["params"]}, f"calibrated {prof.get('created', '')}".strip()
    return dict(DEFAULT_PARAMS), "defaults"
