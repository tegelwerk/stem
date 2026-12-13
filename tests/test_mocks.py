from __future__ import annotations

import io
import json
import statistics
import wave

import pytest

from tegel_stem.clock import MockClock
from tegel_stem.mock import scripted_utterance


def test_mock_clock_offset_and_drift() -> None:
    t = [0.0]
    c = MockClock(offset_ms=250, drift_ppm=100, base=lambda: t[0])
    assert c.now_ms() == 250
    t[0] = 60_000  # one minute at 100 ppm = 6 ms
    assert c.now_ms() == pytest.approx(60_000 + 250 + 6)


def test_mock_clock_jitter_is_seeded() -> None:
    t = [0.0]
    a = MockClock(jitter_ms=5, seed=1, base=lambda: t[0])
    b = MockClock(jitter_ms=5, seed=1, base=lambda: t[0])
    xs = [a.now_ms() for _ in range(200)]
    assert xs == [b.now_ms() for _ in range(200)]
    assert 3 < statistics.pstdev(xs) < 7


def test_mock_clock_spec() -> None:
    c = MockClock.from_spec("offset_ms=10, drift_ppm=5,jitter_ms=0,delay_ms=20")
    assert c.state() == {"offset_ms": 10, "drift_ppm": 5, "jitter_ms": 0, "delay_ms": 20}
    with pytest.raises(ValueError):
        MockClock.from_spec("bogus=1")


def test_scripted_utterance_timings_and_audio() -> None:
    u = scripted_utterance("this is a cat, and that one is a dog", pauses={5: 400})
    assert [w.word for w in u.words][:4] == ["this", "is", "a", "cat"]
    assert u.words[0].start_ms == 300
    gaps = [b.start_ms - a.end_ms for a, b in zip(u.words, u.words[1:], strict=False)]
    assert gaps[4] == pytest.approx(60 + 400)  # the scripted pause before "that"
    wav = u.to_wav_bytes()
    with wave.open(io.BytesIO(wav)) as wf:
        dur_ms = wf.getnframes() / wf.getframerate() * 1000
    assert dur_ms == pytest.approx(u.duration_ms, abs=1)
    script = json.loads(u.script_json())
    assert script["mock"] is True and len(script["words"]) == len(u.words)
