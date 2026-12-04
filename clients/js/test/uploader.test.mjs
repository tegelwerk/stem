import test from "node:test";
import assert from "node:assert/strict";
import { MemoryStorage, Uploader } from "../uploader.js";

function fakeServer() {
  const stored = new Map();
  let failNext = 0;
  let calls = 0;
  const fetch = async (url, opts) => {
    calls += 1;
    if (failNext > 0) { failNext -= 1; throw new TypeError("network down"); }
    const id = decodeURIComponent(url.split("/").pop());
    const meta = JSON.parse(opts.body.get("meta"));
    const existed = stored.has(id);
    if (!existed) stored.set(id, meta);
    return { status: existed ? 200 : 201, json: async () => ({ utterance_id: id, ...stored.get(id) }), text: async () => "" };
  };
  return { stored, fetch, fail(n) { failNext = n; }, get calls() { return calls; } };
}

const clip = (id, t) => ({ id, blob: new Blob(["x"]), mime: "audio/webm", pressStart: t, pressEnd: t + 1000, audioStart: t + 20 });
const until = async (cond, ms = 3000) => {
  const t0 = Date.now();
  while (!cond()) { if (Date.now() - t0 > ms) throw new Error("timeout"); await new Promise((r) => setTimeout(r, 5)); }
};

test("uploads with clock data and empties the queue", async () => {
  const srv = fakeServer();
  const clock = { estimate: { offset: 250, rtt: 12 } };
  const up = new Uploader({ baseUrl: "http://x", sessionId: "s", token: "t", clock, fetch: srv.fetch, storage: new MemoryStorage() });
  await up.add(clip("a", 1000));
  await until(() => up.status.get("a")?.state === "sent");
  assert.equal(srv.stored.get("a").clock_offset_ms, 250);
  assert.equal(srv.stored.get("a").audio_start_local_ms, 1020);
  assert.equal((await up.pending()).length, 0);
});

test("offline clips are kept and delivered in order after reconnect", async () => {
  const srv = fakeServer();
  const up = new Uploader({ baseUrl: "http://x", sessionId: "s", token: "t", fetch: srv.fetch });
  up.setOnline(false);
  await up.add(clip("c1", 1));
  await up.add(clip("c2", 2));
  await up.add(clip("c3", 3));
  await new Promise((r) => setTimeout(r, 50));
  assert.equal(srv.calls, 0);
  assert.equal((await up.pending()).length, 3);
  up.setOnline(true);
  await until(() => srv.stored.size === 3);
  assert.deepEqual([...srv.stored.keys()], ["c1", "c2", "c3"]);
});

test("network failures are retried with backoff, without duplicates", async () => {
  const srv = fakeServer();
  const up = new Uploader({ baseUrl: "http://x", sessionId: "s", token: "t", fetch: srv.fetch, minBackoffMs: 10 });
  srv.fail(3);
  const states = [];
  up.onStatus((id, s) => states.push(s.state));
  await up.add(clip("r1", 1));
  await until(() => srv.stored.has("r1"));
  assert.equal(states.filter((s) => s === "retrying").length, 3);
  assert.equal(states.at(-1), "sent");
});

test("a resent id is reported as a duplicate, not stored twice", async () => {
  const srv = fakeServer();
  const up = new Uploader({ baseUrl: "http://x", sessionId: "s", token: "t", fetch: srv.fetch });
  let last;
  up.onStatus((id, s) => { if (s.state === "sent") last = s; });
  await up.add(clip("d1", 1));
  await until(() => last);
  last = null;
  await up.add(clip("d1", 1));
  await until(() => last);
  assert.equal(last.duplicate, true);
  assert.equal(srv.stored.size, 1);
});

test("a 4xx rejection leaves the queue", async () => {
  const fetch = async () => ({ status: 422, json: async () => ({}), text: async () => "bad meta" });
  const up = new Uploader({ baseUrl: "http://x", sessionId: "s", token: "t", fetch });
  let st;
  up.onStatus((id, s) => { st = s; });
  await up.add(clip("bad", 1));
  await until(() => st?.state === "rejected");
  assert.equal((await up.pending()).length, 0);
});
