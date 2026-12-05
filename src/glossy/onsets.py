"""Word onset refinement.

Whisper's word timestamps tend to absorb the silence before a word: after a
pause, a word is often reported as starting where the previous word ended. For
GLOSSY that is the worst case, because people pause while they point
("this ... and that one").

``refine_words`` corrects this without another model: inside each word's
window it finds where the audio first rises above the clip's noise floor and
moves the start there; it trims the end to the last loud frame the same way.
Whisper's original times are kept beside the refined ones.
"""

from __future__ import annotations

import io
import shutil
import subprocess
import wave
from typing import Any

import numpy as np

SR = 16000
FRAME_MS = 10


def decode_pcm(audio: bytes, mime: str | None) -> np.ndarray | None:
    """Mono float32 samples at 16 kHz, or None when the clip cannot be decoded here."""
    kind = (mime or "").split(";")[0].strip()
    if kind in ("audio/wav", "audio/x-wav", "audio/wave") or audio[:4] == b"RIFF":
        try:
            with wave.open(io.BytesIO(audio)) as wf:
                sr, ch, width = wf.getframerate(), wf.getnchannels(), wf.getsampwidth()
                raw = wf.readframes(wf.getnframes())
            if width == 2:
                x = np.frombuffer(raw, dtype="<i2").astype(np.float32) / 32768.0
                if ch > 1:
                    x = x.reshape(-1, ch).mean(axis=1)
                return _resample(x, sr)
        except (wave.Error, EOFError):
            pass
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        return None
    try:
        out = subprocess.run(
            [
                ffmpeg,
                "-v",
                "error",
                "-i",
                "pipe:0",
                "-f",
                "s16le",
                "-ac",
                "1",
                "-ar",
                str(SR),
                "pipe:1",
            ],
            input=audio,
            capture_output=True,
            check=True,
            timeout=60,
        ).stdout
    except (subprocess.SubprocessError, OSError):
        return None
    return np.frombuffer(out, dtype="<i2").astype(np.float32) / 32768.0


def _resample(x: np.ndarray, sr: int) -> np.ndarray:
    if sr == SR or len(x) == 0:
        return x
    n = int(round(len(x) * SR / sr))
    return np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)


def frame_energy(x: np.ndarray) -> np.ndarray:
    f = SR * FRAME_MS // 1000
    n = len(x) // f
    if n == 0:
        return np.zeros(0, dtype=np.float32)
    return np.sqrt((x[: n * f].reshape(n, f) ** 2).mean(axis=1))


def voiced_mask(energy: np.ndarray, rel: float = 0.12) -> np.ndarray:
    """Frames above floor + rel * (peak - floor), using robust percentiles."""
    if len(energy) == 0:
        return np.zeros(0, dtype=bool)
    floor = float(np.percentile(energy, 10))
    peak = float(np.percentile(energy, 99))
    if peak <= floor * 1.5 + 1e-6:  # no contrast: nothing to refine against
        return np.zeros(len(energy), dtype=bool)
    return energy > floor + rel * (peak - floor)


DEFAULT_PARAMS: dict[str, float] = {
    "enabled": 1.0,
    "rel": 0.12,
    "min_run_frames": 2,
    "lookahead_ms": 250.0,
    "offset_ms": 0.0,
    "gap_ms": 60.0,
}


def _find_onset(
    voiced: np.ndarray, a: int, b: int, run_frames: int, gap_frames: int, mid: int
) -> int | None:
    """First onset of sound in frames [a, b).

    If the window opens inside sound, that sound usually belongs to the tail of
    the previous word. Look for a pause of at least gap_frames before the
    middle of the word's window and take the onset after it; with no such pause
    the words run together and the window start is the onset.
    """
    if a >= b:
        return None
    start = a
    if voiced[a]:
        quiet = 0
        found = None
        for i in range(a, min(b, max(mid, a + 1))):
            quiet = quiet + 1 if not voiced[i] else 0
            if quiet >= gap_frames:
                found = i + 1
                break
        if found is None:
            return a
        start = found
    run = 0
    for i in range(start, b):
        run = run + 1 if voiced[i] else 0
        if run >= run_frames:
            return i - run_frames + 1
    return None


def refine_words(
    words: list[dict[str, Any]],
    pcm: np.ndarray,
    min_run_frames: float = 2,
    lookahead_ms: float = 250.0,
    rel: float = 0.12,
    offset_ms: float = 0.0,
    enabled: float = 1.0,
    gap_ms: float = 60.0,
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Return words with refined start_ms/end_ms (originals kept) and a summary.

    rel, min_run_frames and lookahead_ms set the onset detector; offset_ms is a
    constant shift applied last. All can be set per machine by ``glossy calibrate``.
    With enabled=0 only the offset is applied to the transcriber's own times.
    """
    if not enabled:
        shifted: list[dict[str, Any]] = []
        for w in words:
            new = dict(w)
            new["whisper_start_ms"], new["whisper_end_ms"] = w["start_ms"], w["end_ms"]
            new["start_ms"] = max(0.0, float(w["start_ms"]) + offset_ms)
            new["end_ms"] = max(new["start_ms"], float(w["end_ms"]) + offset_ms)
            new["timing"] = "whisper"
            shifted.append(new)
        return shifted, {"method": "offset-only", "offset_ms": offset_ms, "words": len(words)}
    run_frames = int(min_run_frames)
    gap_frames = max(1, int(gap_ms // FRAME_MS))
    energy = frame_energy(pcm)
    voiced = voiced_mask(energy, rel=rel)
    n = len(voiced)
    out: list[dict[str, Any]] = []
    moved = 0
    prev_start = 0.0
    prev_end = 0.0
    for w in words:
        s0, e0 = float(w["start_ms"]), float(w["end_ms"])
        # Never search inside the previous word's sound: an early start would
        # otherwise latch onto the end of that word.
        a = max(0, int(max(s0, prev_end) // FRAME_MS))
        b = min(n, int((e0 + lookahead_ms) // FRAME_MS) + 1)
        onset = _find_onset(
            voiced, a, b, run_frames, gap_frames, mid=int((s0 + e0) / 2 // FRAME_MS)
        )
        new = dict(w)
        new["whisper_start_ms"], new["whisper_end_ms"] = s0, e0
        if onset is not None:
            s1 = max(onset * FRAME_MS + offset_ms, prev_start, 0.0)
            # End: last loud frame before Whisper's end (or a little past it).
            e_idx = min(n, int(e0 // FRAME_MS) + 1)
            tail = np.flatnonzero(voiced[onset:e_idx])
            e1 = (onset + int(tail[-1]) + 1) * FRAME_MS if len(tail) else max(s1 + FRAME_MS, e0)
            e1 = max(e1, s1 + FRAME_MS)
            if abs(s1 - s0) >= FRAME_MS:
                moved += 1
            new["start_ms"], new["end_ms"] = float(s1), float(e1)
            new["timing"] = "onset"
        else:
            new["timing"] = "whisper"
        prev_start = new["start_ms"]
        prev_end = new["end_ms"] if new["timing"] == "onset" else prev_end
        out.append(new)
    summary = {
        "method": "energy-onset",
        "frame_ms": FRAME_MS,
        "words_moved": moved,
        "words": len(words),
        "params": {
            "rel": rel,
            "min_run_frames": run_frames,
            "lookahead_ms": lookahead_ms,
            "offset_ms": offset_ms,
            "gap_ms": gap_ms,
        },
    }
    return out, summary
