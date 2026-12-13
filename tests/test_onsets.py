from __future__ import annotations

import numpy as np

from tegel_stem.mock import scripted_utterance
from tegel_stem.onsets import SR, decode_pcm, refine_words


def test_refine_recovers_onsets_after_pauses() -> None:
    u = scripted_utterance("these are droplets and that one is a vacuole", pauses={4: 600})
    pcm = decode_pcm(u.to_wav_bytes(), "audio/wav")
    assert pcm is not None and abs(len(pcm) / SR * 1000 - u.duration_ms) < 2
    # Whisper-like: every word starts where the previous ended.
    prev = 0.0
    words = []
    for w in u.words:
        words.append({"word": w.word, "start_ms": prev, "end_ms": w.end_ms})
        prev = w.end_ms
    out, summary = refine_words(words, pcm)
    errs = [abs(o["start_ms"] - w.start_ms) for o, w in zip(out, u.words, strict=True)]
    assert max(errs) <= 20, errs
    assert out[4]["whisper_start_ms"] < u.words[4].start_ms - 500  # the swallowed pause
    assert summary["words_moved"] >= len(words) - 1


def test_refine_with_background_noise() -> None:
    u = scripted_utterance("label this as xylem", pauses={1: 400})
    pcm = decode_pcm(u.to_wav_bytes(), "audio/wav")
    rng = np.random.default_rng(0)
    pcm = pcm + rng.normal(0, 0.01, len(pcm)).astype(np.float32)  # about -40 dB noise
    words = [
        {"word": w.word, "start_ms": max(0.0, w.start_ms - 350), "end_ms": w.end_ms}
        for w in u.words
    ]
    out, _ = refine_words(words, pcm)
    errs = [abs(o["start_ms"] - w.start_ms) for o, w in zip(out, u.words, strict=True)]
    assert max(errs) <= 30, errs


def test_silence_leaves_words_alone() -> None:
    pcm = np.zeros(SR, dtype=np.float32)
    words = [{"word": "hm", "start_ms": 100.0, "end_ms": 300.0}]
    out, _ = refine_words(words, pcm)
    assert out[0]["start_ms"] == 100.0 and out[0]["timing"] == "whisper"


def test_decode_webm_with_ffmpeg() -> None:
    import shutil
    import subprocess

    import pytest

    if not shutil.which("ffmpeg"):
        pytest.skip("ffmpeg not installed")
    u = scripted_utterance("this one")
    webm = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", "pipe:0", "-c:a", "libopus", "-f", "webm", "pipe:1"],
        input=u.to_wav_bytes(),
        capture_output=True,
        check=True,
    ).stdout
    pcm = decode_pcm(webm, "audio/webm;codecs=opus")
    assert pcm is not None and abs(len(pcm) / SR * 1000 - u.duration_ms) < 40


def test_jittered_ends_do_not_capture_previous_word() -> None:
    """Whisper-like starts plus jittered ends: the previous word's tail must not win."""
    import itertools

    from tegel_stem.bench import GAPS_MS, TIMING, match_errors, timing_clip, timing_stats
    from tegel_stem.transcribe import MockTranscriber

    tr = MockTranscriber(noise_ms=60, absorb_pauses=1, seed=7)
    errs: list[float] = []
    for text, gap in itertools.product(TIMING, GAPS_MS):
        clip = timing_clip(text, "mock", gap)
        words = tr.transcribe(clip.wav, "audio/wav", None, clip.context).to_record()["words"]
        out, _ = refine_words(words, decode_pcm(clip.wav, "audio/wav"))
        errs += match_errors(clip.truth, out)
    assert timing_stats(errs)["within_limit_pct"] >= 97


def test_connected_words_keep_their_start() -> None:
    """No pause between words: the start must not jump ahead to a later silence."""
    u = scripted_utterance("these cells are much larger", gap_ms=0)
    pcm = decode_pcm(u.to_wav_bytes(), "audio/wav")
    words = [{"word": w.word, "start_ms": w.start_ms - 40, "end_ms": w.end_ms} for w in u.words]
    out, _ = refine_words(words, pcm)
    errs = [abs(o["start_ms"] - w.start_ms) for o, w in zip(out, u.words, strict=True)]
    assert max(errs) <= 60, errs
