from __future__ import annotations

import numpy as np

from tegel_stem import calibration
from tegel_stem.bench import Clip, evaluate, fit
from tegel_stem.onsets import DEFAULT_PARAMS


def _samples(shift_ms: float):
    """Silent audio (refinement cannot help) and words reported shift_ms late."""
    samples = []
    for _k in range(6):
        truth = [(w, 400.0 + 700.0 * i) for i, w in enumerate(["this", "is", "a", "cat"])]
        words = [
            {"word": w, "start_ms": t + shift_ms, "end_ms": t + shift_ms + 300} for w, t in truth
        ]
        samples.append(
            (Clip("this is a cat", b"", {}, truth), words, np.zeros(16000 * 4, np.float32))
        )
    return samples


def test_fit_finds_constant_offset() -> None:
    s = _samples(180.0)
    assert evaluate(s, dict(DEFAULT_PARAMS))["within_limit_pct"] == 0.0
    params, stats = fit(s)
    assert params["offset_ms"] <= -40.0  # pulls the late words back
    assert stats["within_limit_pct"] == 100.0


def test_profiles_roundtrip(tmp_path) -> None:
    path = tmp_path / "cal.json"
    assert calibration.timing_params("mlx-whisper", "m", path)[1] == "defaults"
    calibration.save({"key": "mlx-whisper:m", "params": {"offset_ms": -30.0}, "created": "t"}, path)
    calibration.save({"key": "faster-whisper:m", "params": {"rel": 0.2}, "created": "t"}, path)
    p, src = calibration.timing_params("mlx-whisper", "m", path)
    assert (
        p["offset_ms"] == -30.0
        and p["rel"] == DEFAULT_PARAMS["rel"]
        and src.startswith("calibrated")
    )
    assert calibration.timing_params("faster-whisper", "m", path)[0]["rel"] == 0.2
