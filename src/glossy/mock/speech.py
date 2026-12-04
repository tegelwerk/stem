"""Scripted mock speech.

A ``MockUtterance`` is a script with known word timings and a synthetic audio
track (one tone burst per word, silence between words). It stands in for a
person talking:

- Phase 1's mock transcriber returns the script's words and timings, so the
  pipeline can be tested end to end with exact expected output.
- Later phases pair a script with scripted clicks to test time linking against
  known ground truth.

The audio is not speech; it exists so uploads, storage and playback are
exercised with realistic sizes and durations.
"""

from __future__ import annotations

import io
import json
import re
import wave
from dataclasses import asdict, dataclass, field

import numpy as np


@dataclass
class MockWord:
    word: str
    start_ms: float  # relative to the start of the utterance
    end_ms: float


@dataclass
class MockUtterance:
    text: str
    words: list[MockWord]
    lead_ms: float
    tail_ms: float
    sample_rate: int = 16000
    meta: dict[str, object] = field(default_factory=dict)

    @property
    def duration_ms(self) -> float:
        last = self.words[-1].end_ms if self.words else self.lead_ms
        return last + self.tail_ms

    def to_wav_bytes(self, freq_hz: float = 440.0, amplitude: float = 0.2) -> bytes:
        """Mono 16-bit WAV with a short tone burst per word."""
        n = int(round(self.duration_ms * self.sample_rate / 1000.0))
        signal = np.zeros(n, dtype=np.float32)
        for i, w in enumerate(self.words):
            a = int(w.start_ms * self.sample_rate / 1000.0)
            b = min(n, int(w.end_ms * self.sample_rate / 1000.0))
            t = np.arange(b - a) / self.sample_rate
            f = freq_hz * (1.0 + 0.1 * (i % 3))  # vary pitch so words are distinguishable
            burst = np.sin(2 * np.pi * f * t)
            ramp = min(80, (b - a) // 4)
            if ramp > 0:
                env = np.ones(b - a)
                env[:ramp] = np.linspace(0, 1, ramp)
                env[-ramp:] = np.linspace(1, 0, ramp)
                burst *= env
            signal[a:b] = amplitude * burst
        pcm = (np.clip(signal, -1, 1) * 32767).astype("<i2")
        buf = io.BytesIO()
        with wave.open(buf, "wb") as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(self.sample_rate)
            wf.writeframes(pcm.tobytes())
        return buf.getvalue()

    def script_json(self) -> str:
        """The expected transcript, as sent alongside mock audio."""
        return json.dumps(
            {"text": self.text, "words": [asdict(w) for w in self.words], "mock": True}
        )


_TOKEN = re.compile(r"[^\s]+")


def scripted_utterance(
    text: str,
    words_per_minute: float = 150.0,
    lead_ms: float = 300.0,
    tail_ms: float = 300.0,
    gap_ms: float = 60.0,
    pauses: dict[int, float] | None = None,
) -> MockUtterance:
    """Lay out a script with deterministic word timings.

    Word durations scale with word length around the average set by
    ``words_per_minute``. ``pauses`` maps a word index to extra silence (ms)
    inserted before that word, to imitate a speaker pausing while pointing.
    """
    tokens = _TOKEN.findall(text)
    if not tokens:
        return MockUtterance(text=text, words=[], lead_ms=lead_ms, tail_ms=tail_ms)
    avg_ms = 60000.0 / words_per_minute - gap_ms
    mean_len = sum(len(t) for t in tokens) / len(tokens)
    pauses = pauses or {}
    t = lead_ms
    words: list[MockWord] = []
    for i, tok in enumerate(tokens):
        t += pauses.get(i, 0.0)
        dur = max(120.0, avg_ms * len(tok) / mean_len)
        words.append(MockWord(word=tok.strip(".,;:!?"), start_ms=t, end_ms=t + dur))
        t += dur + gap_ms
    return MockUtterance(text=text, words=words, lead_ms=lead_ms, tail_ms=tail_ms)
