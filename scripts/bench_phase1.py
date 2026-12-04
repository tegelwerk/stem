"""Phase 1 acceptance benchmark against a running GLOSSY with a real transcriber.

Speech is synthesised, so no one has to read the script:

- macOS:  the built-in ``say`` command (default on a Mac)
- Linux:  ``espeak-ng`` (``sudo apt install espeak-ng``), e.g. on the DGX Spark
- mock:   tones plus the script, for testing this script against the mock transcriber

Two kinds of clip are made:

1. Phrases (30: 20 general, 10 with scientific terms), each synthesised as one
   utterance. Used for word error rate and latency.
2. Timing clips (10): each word synthesised on its own, trimmed of silence, and
   joined with fixed gaps, so the true start of every word is known. Used for
   the word-timing criterion (start within 150 ms).

Usage:
    glossy serve --transcriber mlx-whisper          # Mac
    glossy serve --transcriber faster-whisper       # Spark
    python scripts/bench_phase1.py [--base http://127.0.0.1:8443] [--tts say|espeak|mock]
"""

from __future__ import annotations

import argparse
import io
import json
import platform
import re
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
import urllib.request
import uuid
import wave
from pathlib import Path

import numpy as np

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
]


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
            exe = shutil.which("espeak-ng") or shutil.which("espeak")
            subprocess.run([exe, "-w", str(out), text], check=True)
        else:
            raise ValueError(tts)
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


def timing_clip(text: str, tts: str, gap_ms: float = 250.0, lead_ms: float = 400.0):
    """One clip from separately spoken words; returns wav bytes and true word starts (ms)."""
    parts, starts, sr = [], [], 16000
    t = lead_ms
    for w in text.split():
        x, sr = synth(w, tts)
        x = trim(x, sr)
        starts.append((w, t))
        parts.append(x)
        t += len(x) / sr * 1000 + gap_ms
    gap = np.zeros(int(sr * gap_ms / 1000), dtype=np.int16)
    lead = np.zeros(int(sr * lead_ms / 1000), dtype=np.int16)
    seq = [lead]
    for x in parts:
        seq += [x, gap]
    seq.append(lead)
    return to_wav(np.concatenate(seq), sr), starts


# --- scoring ---------------------------------------------------------------------

NUMBERS = {
    "1": "one",
    "2": "two",
    "3": "three",
    "20": "twenty",
    "300": "three hundred",
}


def norm(s: str) -> list[str]:
    s = s.lower().replace("-", " ")
    s = re.sub(r"[^a-z0-9' ]+", " ", s)
    out: list[str] = []
    for w in s.split():
        out += NUMBERS.get(w, w).split()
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


# --- client -------------------------------------------------------------------


class Client:
    def __init__(self, base: str, token: str) -> None:
        self.base = base.rstrip("/")
        self.h = {"Authorization": f"Bearer {token}"}

    def req(self, method: str, path: str, data: bytes | None = None, ctype: str | None = None):
        h = dict(self.h)
        if ctype:
            h["Content-Type"] = ctype
        r = urllib.request.Request(self.base + path, data=data, headers=h, method=method)
        with urllib.request.urlopen(r) as resp:
            return json.loads(resp.read() or b"null")

    def session(self) -> str:
        body = json.dumps({"name": "phase1 benchmark"}).encode()
        return self.req("POST", "/sessions", body, "application/json")["session_id"]

    def upload(self, sid: str, wav: bytes, context: dict) -> str:
        uid = str(uuid.uuid4())
        boundary = uuid.uuid4().hex
        meta = json.dumps({"client_id": "bench", "mime": "audio/wav", "context": context})
        body = (
            (
                f'--{boundary}\r\nContent-Disposition: form-data; name="meta"\r\n\r\n{meta}\r\n'
                f'--{boundary}\r\nContent-Disposition: form-data; name="audio"; filename="u.wav"\r\n'
                f"Content-Type: audio/wav\r\n\r\n"
            ).encode()
            + wav
            + f"\r\n--{boundary}--\r\n".encode()
        )
        self.req(
            "PUT",
            f"/sessions/{sid}/utterances/{uid}",
            body,
            f"multipart/form-data; boundary={boundary}",
        )
        return uid

    def wait(self, sid: str, uid: str, timeout: float = 120) -> dict:
        t0 = time.time()
        while time.time() - t0 < timeout:
            b = self.req("GET", f"/sessions/{sid}/utterances/{uid}")
            if b["utterance"]["status"] in ("done", "failed"):
                return b
            time.sleep(0.05)
        raise TimeoutError(uid)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8443")
    ap.add_argument("--token", default="dev")
    default_tts = "say" if platform.system() == "Darwin" else "espeak"
    ap.add_argument("--tts", default=default_tts, choices=["say", "espeak", "mock"])
    ap.add_argument("--quick", action="store_true", help="5 phrases and 3 timing clips")
    a = ap.parse_args()

    c = Client(a.base, a.token)
    health = c.req("GET", "/health")
    print(f"transcriber: {health['transcriber']['backend']} · {health['transcriber']['model']}")
    if a.tts == "mock" and health["transcriber"]["backend"] != "mock":
        print("--tts mock only makes sense with the mock transcriber")
        return 2
    sid = c.session()
    gen = GENERAL[:3] if a.quick else GENERAL
    sci = SCIENTIFIC[:2] if a.quick else SCIENTIFIC
    tim = TIMING[:3] if a.quick else TIMING

    def make(text: str) -> tuple[bytes, dict]:
        if a.tts == "mock":
            from glossy.mock import scripted_utterance

            u = scripted_utterance(text)
            return u.to_wav_bytes(), {"mock_script": u.script_json()}
        x, sr = synth(text, a.tts)
        return to_wav(x, sr), {}

    # 1. phrases: WER and latency (one at a time, so latency is not queue time)
    results = []
    for kind, phrases in (("general", gen), ("scientific", sci)):
        for text in phrases:
            wav, ctx = make(text)
            t0 = time.perf_counter()
            uid = c.upload(sid, wav, ctx)
            b = c.wait(sid, uid)
            wall = (time.perf_counter() - t0) * 1000
            tr = b["transcripts"][-1] if b["transcripts"] else {"text": "", "elapsed_ms": 0}
            e, n = wer(text, tr["text"])
            audio_ms = len(wav) / 32.0  # 16-bit mono at 16 kHz is 32 bytes per ms
            results.append((kind, text, tr["text"], e, n, wall, tr["elapsed_ms"], audio_ms))
            flag = "" if e == 0 else "  <-"
            print(f"{kind[:3]} {e}/{n} {wall:6.0f} ms  {tr['text']!r}{flag}")

    # 2. timing clips
    errs: list[float] = []
    for text in tim:
        if a.tts == "mock":
            from glossy.mock import scripted_utterance

            u = scripted_utterance(text, gap_ms=250)
            wav, ctx = u.to_wav_bytes(), {"mock_script": u.script_json()}
            truth = [(w.word, w.start_ms) for w in u.words]
        else:
            wav, truth = timing_clip(text, a.tts)
            ctx = {}
        uid = c.upload(sid, wav, ctx)
        b = c.wait(sid, uid)
        words = b["transcripts"][-1]["words"] if b["transcripts"] else []
        # Match recognised words to true words by position after normalisation.
        hyp = [(norm(w["word"])[0] if norm(w["word"]) else "", w["start_ms"]) for w in words]
        j = 0
        for tw, ts in truth:
            k = next((i for i in range(j, len(hyp)) if hyp[i][0] == norm(tw)[0]), None)
            if k is None:
                errs.append(float("inf"))
                continue
            errs.append(abs(hyp[k][1] - ts))
            j = k + 1

    def pct(xs, lim):
        return 100.0 * sum(x <= lim for x in xs) / max(1, len(xs))

    g = [r for r in results if r[0] == "general"]
    s = [r for r in results if r[0] == "scientific"]
    wer_g = 100.0 * sum(r[3] for r in g) / max(1, sum(r[4] for r in g))
    wer_s = 100.0 * sum(r[3] for r in s) / max(1, sum(r[4] for r in s))
    five = [r[5] for r in results if 4000 <= r[7] <= 6500] or [r[5] for r in results]
    print()
    print(f"{'criterion':52s} {'result':>12s}  target")
    print(f"{'word error rate, general phrases':52s} {wer_g:11.1f}%  < 10 %")
    print(f"{'word error rate, scientific phrases (reported)':52s} {wer_s:11.1f}%")
    print(
        f"{'upload-to-transcript, median, all clips':52s} {statistics.median(r[5] for r in results):9.0f} ms"
    )
    print(
        f"{'upload-to-transcript, median, 4-6.5 s clips':52s} {statistics.median(five):9.0f} ms  < 2000 ms"
    )
    print(f"{'transcriber time, median':52s} {statistics.median(r[6] for r in results):9.0f} ms")
    finite = [e for e in errs if e != float("inf")]
    print(f"{'word starts within 150 ms of truth':52s} {pct(errs, 150):11.1f}%  >= 90 %")
    if finite:
        print(
            f"{'word start error, median / 90th percentile':52s} {statistics.median(finite):5.0f} / {np.percentile(finite, 90):4.0f} ms"
        )
    print(f"{'timing words not recognised':52s} {sum(e == float('inf') for e in errs):12d}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
