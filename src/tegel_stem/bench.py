"""Live benchmark and calibration against a running stem server.

Speech is synthesised so nobody has to read a script:
  say      macOS built-in (default on a Mac)
  espeak   espeak-ng on Linux (default elsewhere), e.g. the DGX Spark
  mock     tones plus the script, for testing with the mock transcriber

``run_bench`` measures the Phase 1 criteria. ``calibrate`` fits the word-timing
parameters for the server's transcriber on this machine and saves them as a
profile the server loads at startup (see tegel_stem.calibration).

Timing clips are built from separately spoken words joined by known gaps, so
the true start of every word is known to within one audio frame.
"""

from __future__ import annotations

import io
import itertools
import json
import platform
import re
import shutil
import socket
import statistics
import subprocess
import tempfile
import time
import urllib.request
import uuid
import wave
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from tegel_stem.onsets import DEFAULT_PARAMS, decode_pcm, refine_words

GENERAL = [
    "the quick brown fox jumps over the lazy dog",
    "please put the sample back in the freezer",
    "this one looks much brighter than the last",
    "we should collect another dataset tomorrow morning",
    "the beam was down for about twenty minutes",
    "move the stage two millimeters to the left",
    "that crystal is cracked along the edge",
    "the detector distance is three hundred millimeters",
    "i think this region is out of focus",
    "write down the temperature before we start",
    "the second image is noisier than the first",
    "turn the gain down and try again",
    "this looks like a good spot to measure",
    "the pump stopped working around noon",
    "let us check the alignment one more time",
    "the signal drops off near the boundary",
    "these two areas look almost identical",
    "save the file and close the session",
    "the light source needs to warm up first",
    "we can skip this one and move on",
]
SCIENTIFIC = [
    "these are lipid droplets in the cytoplasm",
    "this is probably a vacuole next to the nucleus",
    "the xylem vessels are clearly visible here",
    "label this region as phloem",
    "there is radiation damage in the second sweep",
    "the mitochondria look swollen in this cell",
    "this peak is the amide one band",
    "the diffraction spots are smeared in this frame",
    "the chloroplast membranes are well resolved",
    "mark this as a calcium oxalate crystal",
]
TIMING = [
    "this is a lipid droplet",
    "these cells are much larger",
    "label that region as xylem",
    "the crystal is cracked here",
    "switch to the next sample",
    "that peak looks too broad",
    "move left and zoom in",
    "this one is probably phloem",
    "mark these three as damaged",
    "the edge is out of focus",
    "point at this one then that one",
    "these two look the same",
]
# Pauses (ms) between words in timing clips: short and long, as when pointing.
GAPS_MS = (150.0, 600.0)


def default_tts() -> str:
    if platform.system() == "Darwin" and shutil.which("say"):
        return "say"
    if shutil.which("espeak-ng") or shutil.which("espeak"):
        return "espeak"
    return "mock"


# --- speech synthesis -------------------------------------------------------


def synth(text: str, tts: str) -> tuple[np.ndarray, int]:
    """Mono int16 samples and sample rate."""
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "s.wav"
        if tts == "say":
            subprocess.run(
                ["say", "-o", str(out), "--file-format=WAVE", "--data-format=LEI16@16000", text],
                check=True,
            )
        elif tts == "espeak":
            exe = shutil.which("espeak-ng") or shutil.which("espeak") or "espeak-ng"
            subprocess.run([exe, "-w", str(out), text], check=True)
        else:
            raise ValueError(f"no synthesiser for {tts!r}")
        with wave.open(str(out)) as wf:
            sr = wf.getframerate()
            x = np.frombuffer(wf.readframes(wf.getnframes()), dtype="<i2")
            if wf.getnchannels() > 1:
                x = x.reshape(-1, wf.getnchannels())[:, 0]
    return x.copy(), sr


def trim(x: np.ndarray, sr: int, thresh: float = 0.02) -> np.ndarray:
    """Cut leading and trailing silence (10 ms frames below thresh of peak)."""
    if not len(x):
        return x
    f = max(1, sr // 100)
    n = len(x) // f
    env = np.abs(x[: n * f].astype(np.float32)).reshape(n, f).max(axis=1)
    on = np.where(env > thresh * env.max())[0]
    if not len(on):
        return x
    return x[on[0] * f : (on[-1] + 1) * f]


def to_wav(x: np.ndarray, sr: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(x.astype("<i2").tobytes())
    return buf.getvalue()


@dataclass
class Clip:
    text: str
    wav: bytes
    context: dict[str, Any] = field(default_factory=dict)
    truth: list[tuple[str, float]] = field(default_factory=list)  # (word, start ms)


def phrase_clip(text: str, tts: str) -> Clip:
    if tts == "mock":
        from tegel_stem.mock import scripted_utterance

        u = scripted_utterance(text)
        return Clip(text, u.to_wav_bytes(), {"mock_script": u.script_json()})
    x, sr = synth(text, tts)
    return Clip(text, to_wav(x, sr))


def timing_clip(text: str, tts: str, gap_ms: float, lead_ms: float = 400.0) -> Clip:
    """Words spoken one by one, trimmed, joined by gap_ms of silence."""
    if tts == "mock":
        from tegel_stem.mock import scripted_utterance

        u = scripted_utterance(text, gap_ms=gap_ms, lead_ms=lead_ms)
        return Clip(
            text,
            u.to_wav_bytes(),
            {"mock_script": u.script_json()},
            [(w.word, w.start_ms) for w in u.words],
        )
    parts, truth, sr = [], [], 16000
    t = lead_ms
    for w in text.split():
        x, sr = synth(w, tts)
        x = trim(x, sr)
        truth.append((w, t))
        parts.append(x)
        t += len(x) / sr * 1000 + gap_ms
    gap = np.zeros(int(sr * gap_ms / 1000), dtype=np.int16)
    lead = np.zeros(int(sr * lead_ms / 1000), dtype=np.int16)
    seq = [lead]
    for x in parts:
        seq += [x, gap]
    seq.append(lead)
    return Clip(text, to_wav(np.concatenate(seq), sr), {}, truth)


# --- scoring ----------------------------------------------------------------

_MAP = {
    "1": "one", "2": "two", "3": "three", "20": "twenty", "300": "three hundred",
    "millimetres": "millimeters", "metres": "meters", "centre": "center", "colour": "color",
    "let's": "let us", "lets": "let us", "i'm": "i am",
}  # fmt: skip


def norm(s: str) -> list[str]:
    s = s.lower().replace("-", " ").replace("data set", "dataset")
    s = re.sub(r"[^a-z0-9' ]+", " ", s)
    out: list[str] = []
    for w in s.split():
        out += _MAP.get(w, w).split()
    return out


def wer(ref: str, hyp: str) -> tuple[int, int]:
    r, h = norm(ref), norm(hyp)
    d = list(range(len(h) + 1))
    for i in range(1, len(r) + 1):
        prev, d[0] = d[0], i
        for j in range(1, len(h) + 1):
            cur = min(d[j] + 1, d[j - 1] + 1, prev + (r[i - 1] != h[j - 1]))
            prev, d[j] = d[j], cur
    return d[len(h)], len(r)


def match_errors(truth: list[tuple[str, float]], words: list[dict[str, Any]]) -> list[float]:
    """Signed start error (ms) per true word, in order; NaN when not recognised."""
    hyp = []
    for w in words:
        n = norm(w["word"])
        hyp.append((n[0] if n else "", float(w["start_ms"])))
    errs: list[float] = []
    j = 0
    for tw, ts in truth:
        key = norm(tw)[0]
        k = next((i for i in range(j, len(hyp)) if hyp[i][0] == key), None)
        if k is None:
            errs.append(float("nan"))
            continue
        errs.append(hyp[k][1] - ts)
        j = k + 1
    return errs


def timing_stats(errs: list[float], limit: float = 150.0) -> dict[str, float]:
    found = [e for e in errs if e == e]
    absval = [abs(e) for e in found]
    return {
        "words": len(errs),
        "not_recognised": len(errs) - len(found),
        "within_limit_pct": 100.0 * sum(a <= limit for a in absval) / max(1, len(errs)),
        "median_abs_ms": statistics.median(absval) if absval else float("nan"),
        "p90_abs_ms": float(np.percentile(absval, 90)) if absval else float("nan"),
        "median_signed_ms": statistics.median(found) if found else float("nan"),
    }


# --- client -----------------------------------------------------------------


class Client:
    def __init__(self, base: str, token: str = "dev") -> None:
        self.base = base.rstrip("/")
        self.h = {"Authorization": f"Bearer {token}"}

    def req(
        self, method: str, path: str, data: bytes | None = None, ctype: str | None = None
    ) -> Any:
        h = dict(self.h)
        if ctype:
            h["Content-Type"] = ctype
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        with urllib.request.urlopen(r) as resp:
            return json.loads(resp.read() or b"null")

    def health(self) -> dict[str, Any]:
        return self.req("GET", "/health")

    def session(self, name: str) -> str:
        body = json.dumps({"name": name}).encode()
        return self.req("POST", "/sessions", body, "application/json")["session_id"]

    def transcribe(
        self, sid: str, clip: Clip, timeout: float = 180
    ) -> tuple[dict[str, Any], float]:
        uid = str(uuid.uuid4())
        boundary = uuid.uuid4().hex
        meta = json.dumps({"client_id": "bench", "mime": "audio/wav", "context": clip.context})
        head = (
            f'--{boundary}\r\nContent-Disposition: form-data; name="meta"\r\n\r\n{meta}\r\n'
            f'--{boundary}\r\nContent-Disposition: form-data; name="audio"; filename="u.wav"\r\n'
            "Content-Type: audio/wav\r\n\r\n"
        ).encode()
        body = head + clip.wav + f"\r\n--{boundary}--\r\n".encode()
        t0 = time.perf_counter()
        self.req(
            "PUT",
            f"/sessions/{sid}/utterances/{uid}",
            body,
            f"multipart/form-data; boundary={boundary}",
        )
        while time.perf_counter() - t0 < timeout:
            b = self.req("GET", f"/sessions/{sid}/utterances/{uid}")
            if b["utterance"]["status"] in ("done", "failed"):
                tr = (
                    b["transcripts"][-1]
                    if b["transcripts"]
                    else {"text": "", "words": [], "elapsed_ms": 0}
                )
                return tr, (time.perf_counter() - t0) * 1000
            time.sleep(0.03)
        raise TimeoutError(uid)

    def wait_ready(self, timeout: float = 600) -> None:
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.health()["transcriber"].get("ready", True):
                return
            time.sleep(0.5)


def raw_words(words: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The transcriber's own times, before the server's refinement."""
    return [
        {
            **w,
            "start_ms": w.get("whisper_start_ms", w["start_ms"]),
            "end_ms": w.get("whisper_end_ms", w["end_ms"]),
        }
        for w in words
    ]


# --- benchmark --------------------------------------------------------------


def run_bench(
    base: str, token: str = "dev", tts: str | None = None, quick: bool = False, out=print
) -> dict[str, Any]:
    tts = tts or default_tts()
    c = Client(base, token)
    h = c.health()
    backend, model = h["transcriber"]["backend"], h["transcriber"]["model"]
    out(
        f"transcriber: {backend} · {model}   speech: {tts}   timing: {h.get('timing', {}).get('source', '?')}"
    )
    if tts == "mock" and backend != "mock":
        raise SystemExit("--tts mock needs the mock transcriber (stem serve --transcriber mock)")
    c.wait_ready()
    sid = c.session("phase1 benchmark")
    gen = GENERAL[:4] if quick else GENERAL
    sci = SCIENTIFIC[:3] if quick else SCIENTIFIC
    rows = []
    for kind, phrases in (("general", gen), ("scientific", sci)):
        for text in phrases:
            clip = phrase_clip(text, tts)
            tr, wall = c.transcribe(sid, clip)
            e, n = wer(text, tr["text"])
            rows.append(
                {
                    "kind": kind,
                    "text": text,
                    "hyp": tr["text"],
                    "err": e,
                    "n": n,
                    "wall_ms": wall,
                    "transcriber_ms": tr.get("elapsed_ms", 0),
                    "audio_ms": len(clip.wav) / 32.0,
                }
            )
            out(f"{kind[:3]} {e}/{n} {wall:6.0f} ms  {tr['text']!r}{'' if e == 0 else '  <-'}")
    served, raw = [], []
    for text, gap in itertools.product(TIMING[:4] if quick else TIMING, GAPS_MS):
        clip = timing_clip(text, tts, gap)
        tr, _ = c.transcribe(sid, clip)
        served += match_errors(clip.truth, tr["words"])
        raw += match_errors(clip.truth, raw_words(tr["words"]))
    g = [r for r in rows if r["kind"] == "general"]
    s = [r for r in rows if r["kind"] == "scientific"]
    mid = [r["wall_ms"] for r in rows if 4000 <= r["audio_ms"] <= 6500] or [
        r["wall_ms"] for r in rows
    ]
    res = {
        "backend": backend,
        "model": model,
        "tts": tts,
        "wer_general_pct": 100.0 * sum(r["err"] for r in g) / max(1, sum(r["n"] for r in g)),
        "wer_scientific_pct": 100.0 * sum(r["err"] for r in s) / max(1, sum(r["n"] for r in s)),
        "latency_median_ms": statistics.median(r["wall_ms"] for r in rows),
        "latency_5s_median_ms": statistics.median(mid),
        "transcriber_median_ms": statistics.median(r["transcriber_ms"] for r in rows),
        "timing_served": timing_stats(served),
        "timing_raw": timing_stats(raw),
    }
    ts, tr_ = res["timing_served"], res["timing_raw"]
    out("")
    out(f"{'criterion':50s} {'result':>14s}  target")
    out(f"{'word error rate, general phrases':50s} {res['wer_general_pct']:13.1f}%  < 10 %")
    out(
        f"{'word error rate, scientific phrases':50s} {res['wer_scientific_pct']:13.1f}%  (reported)"
    )
    out(
        f"{'upload to transcript, median, 4-6.5 s clips':50s} {res['latency_5s_median_ms']:11.0f} ms  < 2000 ms"
    )
    out(f"{'transcriber time, median':50s} {res['transcriber_median_ms']:11.0f} ms")
    out(f"{'word starts within 150 ms (as served)':50s} {ts['within_limit_pct']:13.1f}%  >= 90 %")
    out(
        f"{'  median / 90th pct abs error, served':50s} {ts['median_abs_ms']:6.0f} / {ts['p90_abs_ms']:4.0f} ms"
    )
    out(f"{'  median signed error, served (+ = late)':50s} {ts['median_signed_ms']:11.0f} ms")
    out(f"{'word starts within 150 ms (transcriber alone)':50s} {tr_['within_limit_pct']:13.1f}%")
    out(f"{'  median signed error, transcriber alone':50s} {tr_['median_signed_ms']:11.0f} ms")
    out(f"{'timing words not recognised':50s} {ts['not_recognised']:14d}")
    return res


# --- calibration ------------------------------------------------------------

GRID: dict[str, list[float]] = {
    "enabled": [1.0],
    "rel": [0.04, 0.06, 0.08, 0.12, 0.18, 0.25],
    "min_run_frames": [1.0, 2.0, 3.0],
    "lookahead_ms": [0.0, 150.0, 300.0],
    "gap_ms": [40.0, 60.0, 100.0],
}
OFFSETS = [float(x) for x in range(-100, 101, 10)]


def _score(stats: dict[str, float]) -> tuple[float, float]:
    return (stats["within_limit_pct"], -stats["median_abs_ms"])


def fit(
    samples: list[tuple[Clip, list[dict[str, Any]], np.ndarray]],
) -> tuple[dict[str, float], dict[str, float]]:
    """Grid search over onset parameters and a constant offset."""
    candidates = [dict(zip(GRID, v, strict=True)) for v in itertools.product(*GRID.values())]
    candidates.append(
        {"enabled": 0.0, "rel": 0.12, "min_run_frames": 2.0, "lookahead_ms": 250.0, "gap_ms": 60.0}
    )
    best: tuple[tuple[float, float], dict[str, float], dict[str, float]] | None = None
    for params in candidates:
        # Offsets are cheap: compute signed errors once, then shift them.
        errs: list[float] = []
        for clip, words, pcm in samples:
            refined, _ = refine_words(words, pcm, **params, offset_ms=0.0)
            errs += match_errors(clip.truth, refined)
        for off in OFFSETS:
            st = timing_stats([e + off for e in errs])
            if best is None or _score(st) > best[0]:
                best = (_score(st), {**params, "offset_ms": off}, st)
    assert best is not None
    return best[1], best[2]


def evaluate(samples, params: dict[str, float]) -> dict[str, float]:  # type: ignore[no-untyped-def]
    errs: list[float] = []
    for clip, words, pcm in samples:
        refined, _ = refine_words(words, pcm, **params)
        errs += match_errors(clip.truth, refined)
    return timing_stats(errs)


def calibrate(
    base: str,
    token: str = "dev",
    tts: str | None = None,
    quick: bool = False,
    save_to: str | None = None,
    write: bool = True,
    out=print,
) -> dict[str, Any]:
    from tegel_stem import calibration

    tts = tts or default_tts()
    c = Client(base, token)
    h = c.health()
    backend, model = h["transcriber"]["backend"], h["transcriber"]["model"]
    out(f"calibrating {backend} · {model} on {socket.gethostname()} with {tts} speech")
    c.wait_ready()
    sid = c.session("calibration")
    samples = []
    texts = TIMING[:4] if quick else TIMING
    for i, (text, gap) in enumerate(itertools.product(texts, GAPS_MS)):
        clip = timing_clip(text, tts, gap)
        tr, wall = c.transcribe(sid, clip)
        pcm = decode_pcm(clip.wav, "audio/wav")
        assert pcm is not None  # our own WAV always decodes
        samples.append((clip, raw_words(tr["words"]), pcm))
        out(f"  clip {i + 1:2d}/{len(texts) * len(GAPS_MS)}  {wall:5.0f} ms  {tr['text']!r}")
    # Two-fold check: fit on one half, score on the other, so the reported
    # numbers are not just the fit admiring itself.
    even, odd = samples[0::2], samples[1::2]
    p_even, _ = fit(even)
    p_odd, _ = fit(odd)
    held = [evaluate(odd, p_even), evaluate(even, p_odd)]
    held_pct = (
        held[0]["within_limit_pct"] * len(odd) + held[1]["within_limit_pct"] * len(even)
    ) / len(samples)
    params, fitted = fit(samples)
    before_default = evaluate(samples, dict(DEFAULT_PARAMS))
    raw = evaluate(samples, {"enabled": 0.0, "offset_ms": 0.0})
    # Keep the defaults unless the fit is clearly better, in sample and held out.
    gain = fitted["within_limit_pct"] - before_default["within_limit_pct"]
    if gain < 2.0 or held_pct < before_default["within_limit_pct"]:
        decision = (
            f"defaults kept: fit gains {gain:.1f} points in sample, "
            f"{held_pct:.1f}% held out vs {before_default['within_limit_pct']:.1f}% for defaults"
        )
        params, fitted = dict(DEFAULT_PARAMS), before_default
    else:
        decision = f"calibrated parameters adopted: +{gain:.1f} points, {held_pct:.1f}% held out"
    profile = {
        "key": calibration.profile_key(backend, model),
        "backend": backend,
        "model": model,
        "host": socket.gethostname(),
        "platform": f"{platform.system()} {platform.machine()}",
        "tts": tts,
        "created": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "params": params,
        "results": {
            "transcriber_alone": raw,
            "default_refinement": before_default,
            "calibrated": fitted,
            "calibrated_heldout_within_150ms_pct": held_pct,
        },
        "decision": decision,
        "clips": len(samples),
        "gaps_ms": list(GAPS_MS),
    }
    out("")
    out(f"{'word starts within 150 ms':40s} {'within':>8s} {'median':>8s} {'signed':>8s}")
    for name, st in (
        ("transcriber alone", raw),
        ("default refinement", before_default),
        ("calibrated", fitted),
    ):
        out(
            f"{name:40s} {st['within_limit_pct']:7.1f}% {st['median_abs_ms']:6.0f}ms {st['median_signed_ms']:6.0f}ms"
        )
    out(f"{'calibrated, held-out halves':40s} {held_pct:7.1f}%")
    out(decision)
    out(f"parameters: {json.dumps(params)}")
    if write:
        path = calibration.save(profile, save_to)
        out(f"saved profile {profile['key']} to {path}; restart stem serve to use it")
    return profile
