"""Transcription backends.

Every backend takes the uploaded audio bytes and returns a ``Transcript`` with
word-level timings in milliseconds from the start of the clip. Backends:

- ``mock``            returns the script sent with mock audio (exact, instant or
                      with a configurable delay and timing noise); no model needed
- ``faster-whisper``  CTranslate2 Whisper; the choice for the DGX Spark (CUDA) and
                      for CPU fallback
- ``mlx-whisper``     Apple Silicon (Metal) Whisper; the choice on a Mac

Backends are chosen with GLOSSY_TRANSCRIBER and created lazily, so the service
imports without any model installed.
"""

from __future__ import annotations

import json
import random
import tempfile
import time
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol


@dataclass
class Word:
    word: str
    start_ms: float
    end_ms: float
    probability: float | None = None


@dataclass
class Transcript:
    text: str
    words: list[Word]
    language: str | None
    backend: str
    model: str
    prompt: str | None
    elapsed_ms: float
    audio_ms: float | None = None
    extra: dict[str, Any] = field(default_factory=dict)

    def to_record(self) -> dict[str, Any]:
        d = asdict(self)
        d["words"] = [asdict(w) for w in self.words]
        return d


class Transcriber(Protocol):
    name: str
    model: str

    def transcribe(
        self, audio: bytes, mime: str | None, prompt: str | None, context: dict[str, Any]
    ) -> Transcript: ...


SUFFIX = {
    "audio/webm": ".webm",
    "audio/ogg": ".ogg",
    "audio/mp4": ".m4a",
    "audio/mpeg": ".mp3",
    "audio/wav": ".wav",
    "audio/x-wav": ".wav",
    "audio/wave": ".wav",
}


def _suffix(mime: str | None) -> str:
    return SUFFIX.get((mime or "").split(";")[0].strip(), ".bin")


class MockTranscriber:
    """Returns the script attached to the upload (context["mock_script"]).

    delay_ms     simulated processing time
    noise_ms     Gaussian noise added to each word boundary
    drop_rate    probability of dropping a word (simulated recognition errors)
    absorb_pauses  1 to imitate Whisper: each word starts where the previous one
                 ended, so pauses are swallowed into the next word
    """

    name = "mock"

    def __init__(
        self,
        delay_ms: float = 0.0,
        noise_ms: float = 0.0,
        drop_rate: float = 0.0,
        absorb_pauses: float = 0.0,
        seed: int = 0,
    ) -> None:
        self.absorb_pauses = absorb_pauses
        self.model = "mock-script"
        self.delay_ms = delay_ms
        self.noise_ms = noise_ms
        self.drop_rate = drop_rate
        self._rng = random.Random(seed)

    def configure(self, **kw: float) -> None:
        for k in ("delay_ms", "noise_ms", "drop_rate", "absorb_pauses"):
            if kw.get(k) is not None:
                setattr(self, k, float(kw[k]))

    def state(self) -> dict[str, float]:
        return {
            "delay_ms": self.delay_ms,
            "noise_ms": self.noise_ms,
            "drop_rate": self.drop_rate,
            "absorb_pauses": self.absorb_pauses,
        }

    def transcribe(
        self, audio: bytes, mime: str | None, prompt: str | None, context: dict[str, Any]
    ) -> Transcript:
        t0 = time.perf_counter()
        if self.delay_ms:
            time.sleep(self.delay_ms / 1000.0)
        script = context.get("mock_script")
        if isinstance(script, str):
            script = json.loads(script)
        words: list[Word] = []
        text = ""
        if script:
            for w in script.get("words", []):
                if self.drop_rate and self._rng.random() < self.drop_rate:
                    continue
                n1 = self._rng.gauss(0, self.noise_ms) if self.noise_ms else 0.0
                n2 = self._rng.gauss(0, self.noise_ms) if self.noise_ms else 0.0
                s = max(0.0, w["start_ms"] + n1)
                e = max(s, w["end_ms"] + n2)
                words.append(Word(w["word"], s, e, 1.0))
            if self.absorb_pauses:
                prev_end = 0.0
                for w in words:
                    w.start_ms = prev_end
                    prev_end = w.end_ms
            text = " ".join(w.word for w in words)
        else:
            text = f"[mock transcript: {len(audio)} bytes, no script attached]"
        return Transcript(
            text=text,
            words=words,
            language="en",
            backend=self.name,
            model=self.model,
            prompt=prompt,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            extra={"scripted": bool(script)},
        )


class FasterWhisperTranscriber:
    name = "faster-whisper"

    def __init__(
        self, model: str = "large-v3-turbo", device: str = "auto", compute_type: str = "default"
    ) -> None:
        from faster_whisper import WhisperModel

        self.model = model
        self._m = WhisperModel(model, device=device, compute_type=compute_type)

    def transcribe(
        self, audio: bytes, mime: str | None, prompt: str | None, context: dict[str, Any]
    ) -> Transcript:
        t0 = time.perf_counter()
        with tempfile.NamedTemporaryFile(suffix=_suffix(mime)) as f:
            f.write(audio)
            f.flush()
            segments, info = self._m.transcribe(
                f.name,
                word_timestamps=True,
                initial_prompt=prompt or None,
                vad_filter=False,
                language=context.get("language"),
            )
            words: list[Word] = []
            texts: list[str] = []
            for seg in segments:
                texts.append(seg.text.strip())
                for w in seg.words or []:
                    words.append(Word(w.word.strip(), w.start * 1000, w.end * 1000, w.probability))
        return Transcript(
            text=" ".join(texts).strip(),
            words=words,
            language=info.language,
            backend=self.name,
            model=self.model,
            prompt=prompt,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
            audio_ms=info.duration * 1000.0,
        )


class MlxWhisperTranscriber:
    name = "mlx-whisper"

    def __init__(self, model: str = "mlx-community/whisper-large-v3-turbo") -> None:
        import mlx_whisper  # noqa: F401  (fail early if missing)

        self.model = model

    def transcribe(
        self, audio: bytes, mime: str | None, prompt: str | None, context: dict[str, Any]
    ) -> Transcript:
        import mlx_whisper

        t0 = time.perf_counter()
        with tempfile.NamedTemporaryFile(suffix=_suffix(mime)) as f:
            f.write(audio)
            f.flush()
            out = mlx_whisper.transcribe(
                f.name,
                path_or_hf_repo=self.model,
                word_timestamps=True,
                initial_prompt=prompt or None,
                language=context.get("language"),
            )
        words = [
            Word(w["word"].strip(), w["start"] * 1000, w["end"] * 1000, w.get("probability"))
            for seg in out.get("segments", [])
            for w in seg.get("words", [])
        ]
        return Transcript(
            text=out.get("text", "").strip(),
            words=words,
            language=out.get("language"),
            backend=self.name,
            model=self.model,
            prompt=prompt,
            elapsed_ms=(time.perf_counter() - t0) * 1000.0,
        )


def make_transcriber(kind: str, **opts: Any) -> Transcriber:
    kind = (kind or "mock").lower()
    if kind == "mock":
        return MockTranscriber(
            delay_ms=float(opts.get("mock_delay_ms", 0) or 0),
            noise_ms=float(opts.get("mock_noise_ms", 0) or 0),
            drop_rate=float(opts.get("mock_drop_rate", 0) or 0),
            absorb_pauses=float(opts.get("mock_absorb_pauses", 0) or 0),
        )
    if kind in ("faster-whisper", "faster_whisper", "fw"):
        return FasterWhisperTranscriber(
            model=opts.get("model") or "large-v3-turbo",
            device=opts.get("device") or "auto",
            compute_type=opts.get("compute_type") or "default",
        )
    if kind in ("mlx-whisper", "mlx_whisper", "mlx"):
        return MlxWhisperTranscriber(
            model=opts.get("model") or "mlx-community/whisper-large-v3-turbo"
        )
    raise ValueError(f"unknown transcriber {kind!r}; use mock, faster-whisper or mlx-whisper")


def default_kind() -> str:
    """mlx-whisper on Apple Silicon, faster-whisper elsewhere, if installed; else mock."""
    import importlib.util
    import platform

    if platform.system() == "Darwin" and platform.machine() == "arm64":
        if importlib.util.find_spec("mlx_whisper"):
            return "mlx-whisper"
    if importlib.util.find_spec("faster_whisper"):
        return "faster-whisper"
    return "mock"


__all__ = [
    "Word",
    "Transcript",
    "Transcriber",
    "MockTranscriber",
    "FasterWhisperTranscriber",
    "MlxWhisperTranscriber",
    "make_transcriber",
    "default_kind",
]
