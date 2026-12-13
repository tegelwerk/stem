// stem browser-side mocks: bad clocks, bad networks, and a fake microphone.
//
// Server-side clock faults are set through the API (PUT /mock/clock) when the
// service runs with --mock. The helpers here add faults on the browser side.

import { localNow } from "./clock.js";

// A local clock that is wrong on purpose.
// offsetMs: constant error; driftPpm: rate error; jitterMs: Gaussian noise.
export function skewedNow({ offsetMs = 0, driftPpm = 0, jitterMs = 0, base = localNow } = {}) {
  const start = base();
  return () => {
    const t = base();
    return t + offsetMs + (t - start) * driftPpm * 1e-6 + (jitterMs ? gauss() * jitterMs : 0);
  };
}

// A fetch that adds latency, optionally asymmetric, and random failures.
// upMs / downMs: extra delay before the request leaves and before the reply lands.
export function flakyFetch({ upMs = 0, downMs = 0, jitterMs = 0, failRate = 0, base } = {}) {
  const f = base || ((...a) => globalThis.fetch(...a));
  return async (url, opts) => {
    await sleep(upMs + (jitterMs ? Math.abs(gauss()) * jitterMs : 0));
    if (Math.random() < failRate) throw new TypeError("mock network failure");
    const res = await f(url, opts);
    await sleep(downMs + (jitterMs ? Math.abs(gauss()) * jitterMs : 0));
    return res;
  };
}

// Deterministic word timings for a script, matching tegel_stem.mock.speech.scripted_utterance.
export function scriptTimings(text, { wordsPerMinute = 150, leadMs = 300, tailMs = 300, gapMs = 60, pauses = {} } = {}) {
  const tokens = text.split(/\s+/).filter(Boolean);
  if (!tokens.length) return { text, words: [], durationMs: leadMs + tailMs };
  const avg = 60000 / wordsPerMinute - gapMs;
  const meanLen = tokens.reduce((s, w) => s + w.length, 0) / tokens.length;
  let t = leadMs;
  const words = tokens.map((tok, i) => {
    t += pauses[i] || 0;
    const dur = Math.max(120, (avg * tok.length) / meanLen);
    const w = { word: tok.replace(/[.,;:!?]+$/, ""), start_ms: t, end_ms: t + dur };
    t += dur + gapMs;
    return w;
  });
  return { text, words, durationMs: t - gapMs + tailMs };
}

// A fake microphone: a MediaStream that plays one tone burst per scripted word.
// Use it wherever getUserMedia would be used; record it with MediaRecorder.
// Returns { stream, script, start(), stop() }; start() begins playback and
// returns the local start time so word times can be placed on the clock.
export function mockMicrophone(text, opts = {}) {
  const ctx = new (globalThis.AudioContext || globalThis.webkitAudioContext)();
  const dest = ctx.createMediaStreamDestination();
  const script = scriptTimings(text, opts);
  const now = opts.now || localNow;
  let nodes = [];
  return {
    stream: dest.stream,
    script,
    context: ctx,
    start() {
      const t0 = ctx.currentTime + 0.05;
      script.words.forEach((w, i) => {
        const osc = ctx.createOscillator();
        const gain = ctx.createGain();
        osc.frequency.value = 440 * (1 + 0.1 * (i % 3));
        const a = t0 + w.start_ms / 1000;
        const b = t0 + w.end_ms / 1000;
        gain.gain.setValueAtTime(0, a);
        gain.gain.linearRampToValueAtTime(0.2, a + 0.005);
        gain.gain.setValueAtTime(0.2, b - 0.005);
        gain.gain.linearRampToValueAtTime(0, b);
        osc.connect(gain).connect(dest);
        osc.start(a);
        osc.stop(b);
        nodes.push(osc);
      });
      return now() + 50;
    },
    stop() {
      nodes.forEach((n) => { try { n.stop(); } catch (_) {} });
      nodes = [];
      ctx.close();
    },
  };
}

function gauss() {
  const u = 1 - Math.random();
  const v = Math.random();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}

function sleep(ms) {
  return ms > 0 ? new Promise((r) => setTimeout(r, ms)) : Promise.resolve();
}
