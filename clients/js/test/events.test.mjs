import test from "node:test";
import assert from "node:assert/strict";
import { EventLogger } from "../events.js";

test("trace samples a resting pointer on a timer and keeps a rolling buffer", async () => {
  let t = 0;
  const log = new EventLogger({ now: () => t, hitTest: (x) => (x < 50 ? "a" : "b"), sampleHz: 10, bufferMs: 1000 });
  log.move(10, 10);
  for (let k = 0; k < 30; k++) { t += 100; log.sampleNow(); } // 3 s at rest
  assert.equal(log.trace.length, 11); // 1 s buffer at 10 Hz
  assert.ok(log.trace.every((s) => s[3] === "a"));
});

test("clicks carry the item under the pointer; window() selects by time", () => {
  let t = 1000;
  const clock = { estimate: { offset: 250 } };
  const log = new EventLogger({ now: () => t, clock, hitTest: (x) => (x < 50 ? "a" : "b") });
  log.click(10, 5); t = 2000; log.click(80, 5); t = 5000; log.click(10, 5);
  const w = log.window(900, 2500);
  assert.deepEqual(w.events.events.map((e) => e.payload.item), ["a", "b"]);
  assert.equal(w.events.clock_offset_ms, 250);
  assert.equal(w.trace.samples.length, 2);
});

test("flush sends pending events once and keeps them on failure", async () => {
  let fail = true;
  const sent = [];
  const fetch = async (url, opts) => {
    if (fail) throw new TypeError("down");
    sent.push(...JSON.parse(opts.body).events);
    return { ok: true };
  };
  const log = new EventLogger({ baseUrl: "http://x", sessionId: "s", token: "t", fetch });
  log.log("click", { item: "a" });
  await assert.rejects(log.flush());
  assert.equal(log.pending.length, 1);
  fail = false;
  assert.equal(await log.flush(), 1);
  assert.equal(await log.flush(), 0);
  assert.equal(sent.length, 1);
});
