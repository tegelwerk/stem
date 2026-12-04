// node --test clients/js/test
import test from "node:test";
import assert from "node:assert/strict";
import { ClockSync, estimateOffset } from "../clock.js";
import { scriptTimings, skewedNow } from "../mock.js";

// A fully virtual world: true time advances only when we say so.
function virtualWorld({ serverOffset = 0, clientOffset = 0, up = 10, down = 10, jitter = 0 }) {
  let t = 1_000_000;
  const clientNow = () => t + clientOffset;
  const fetch = async (url) => {
    const u = new URL(url);
    const t0 = Number(u.searchParams.get("t0"));
    t += up + (jitter ? Math.random() * jitter : 0);
    const t1 = t + serverOffset;
    const t2 = t1 + 0.1;
    t += down + (jitter ? Math.random() * jitter : 0);
    return { ok: true, json: async () => ({ t0, t1, t2 }) };
  };
  return { clientNow, fetch };
}

test("estimateOffset recovers a known offset with symmetric delay", () => {
  const s = [{ t0: 0, t1: 510, t2: 510, t3: 20 }]; // server 500 ms ahead, 10 ms each way
  const e = estimateOffset(s);
  assert.equal(e.offset, 500);
  assert.equal(e.rtt, 20);
});

test("estimateOffset prefers fast samples", () => {
  const s = [
    { t0: 0, t1: 105, t2: 105, t3: 10 }, // offset 100, rtt 10
    { t0: 0, t1: 100, t2: 100, t3: 400 }, // delayed reply: biased offset, rtt 400
    { t0: 0, t1: 104, t2: 104, t3: 8 }, // offset 100, rtt 8
  ];
  const e = estimateOffset(s);
  assert.ok(Math.abs(e.offset - 100) < 1, `offset ${e.offset}`);
});

test("ClockSync measures server-ahead and client-ahead skews", async () => {
  for (const [server, client] of [[250, 0], [0, -1200], [37, 80]]) {
    const w = virtualWorld({ serverOffset: server, clientOffset: client });
    const c = new ClockSync({ baseUrl: "http://x", sessionId: "s", token: "t", now: w.clientNow, fetch: w.fetch });
    const e = await c.measure();
    assert.ok(Math.abs(e.offset - (server - client)) < 0.5, `got ${e.offset}`);
  }
});

test("asymmetric delay biases the offset by half the asymmetry", async () => {
  const w = virtualWorld({ serverOffset: 0, up: 50, down: 10 });
  const c = new ClockSync({ baseUrl: "http://x", sessionId: "s", token: "t", now: w.clientNow, fetch: w.fetch });
  const e = await c.measure();
  assert.ok(Math.abs(e.offset - 20) < 0.5, `got ${e.offset}`); // (50 - 10) / 2
});

test("skewedNow applies offset and drift", () => {
  let t = 0;
  const now = skewedNow({ offsetMs: 100, driftPpm: 1000, base: () => t });
  assert.equal(now(), 100);
  t = 10_000;
  assert.equal(now(), 10_000 + 100 + 10); // 1000 ppm of 10 s = 10 ms
});

test("scriptTimings matches the Python layout", () => {
  const s = scriptTimings("this is a cat");
  assert.equal(s.words.length, 4);
  assert.equal(s.words[0].start_ms, 300);
  assert.ok(s.words.every((w, i) => i === 0 || w.start_ms > s.words[i - 1].end_ms));
});
