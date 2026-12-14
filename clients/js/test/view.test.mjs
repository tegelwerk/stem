import test from "node:test";
import assert from "node:assert/strict";
import { LinearView, toWorld, toIndex, worldPerIndex, declareLayer } from "../view.js";
import { EventLogger } from "../events.js";

const CUBE = {
  layer_id: "cube", kind: "spectral_cube", shape: [64, 96, 256],
  axes: [
    { name: "y", type: "space", unit: "um", scale: 2, translation: 100 },
    { name: "x", type: "space", unit: "um", scale: 2, translation: 50 },
    { name: "channel", type: "spectral", unit: "keV" },
  ],
  spectral: { axis: "channel", coefficients: [0.05, 0.039, 2e-6], unit: "keV" },
};

test("index and world agree both ways, linear and calibrated", () => {
  assert.equal(toWorld(CUBE, "x", 10), 70);
  assert.equal(toIndex(CUBE, "x", 70), 10);
  for (const i of [0, 17.25, 128, 255]) {
    const w = toWorld(CUBE, "channel", i);
    assert.ok(Math.abs(toIndex(CUBE, "channel", w) - i) < 1e-8);
  }
  assert.ok(Math.abs(worldPerIndex(CUBE, "channel", 100) - (0.039 + 2 * 2e-6 * 100)) < 1e-12);
});

test("screen to index to screen within half a pixel at 20 zoom and pan settings", () => {
  const v = new LinearView({ view: "map", layer: CUBE, axes: ["x", "y"], scale: [4, 4], offset: [0, 0] });
  let worst = 0;
  for (let k = 0; k < 20; k++) {
    v.zoomAt(k % 2 ? 1.37 : 0.81, 37 * k % 500, 23 * k % 300).panBy(k * 3.3 - 20, -k * 1.7);
    for (const [sx, sy] of [[0, 0], [123.4, 56.7], [499, 299]]) {
      const [bx, by] = v.toScreen(...v.toIndex(sx, sy));
      worst = Math.max(worst, Math.abs(bx - sx), Math.abs(by - sy));
    }
  }
  assert.ok(worst < 1e-9, `worst ${worst}`);
});

test("zooming keeps the data under the cursor", () => {
  const v = new LinearView({ view: "map", layer: CUBE, axes: ["x", "y"], scale: [3, 3], offset: [10, 20] });
  const before = v.toIndex(200, 150);
  v.zoomAt(2.5, 200, 150);
  const after = v.toIndex(200, 150);
  assert.ok(Math.abs(before[0] - after[0]) < 1e-12 && Math.abs(before[1] - after[1]) < 1e-12);
});

test("locus and state carry what the contract asks for", () => {
  const v = new LinearView({ view: "map", layer: CUBE, axes: ["x", "y"], scale: [4, 2], offset: [8, 6], viewGroup: "g1" });
  const l = v.locus(48, 26);
  assert.deepEqual(l.index, [10, 10]);
  assert.deepEqual(l.world, [70, 120]);
  assert.deepEqual(l.px, [0.25, 0.5]);
  assert.deepEqual(l.footprint, [0.75, 1.5]);
  assert.deepEqual(v.state(), { view: "map", layer: "cube", axes: ["x", "y"], scale: [4, 2], offset: [8, 6], level: 0, view_group: "g1" });
  const s = new LinearView({ view: "spec", layer: CUBE, axes: ["channel"] }).fit(0, 0, 256, 512);
  const ls = s.locus(256);
  assert.deepEqual(ls.index, [128]);
  assert.ok(Math.abs(ls.world[0] - toWorld(CUBE, "channel", 128)) < 1e-12);
});

test("EventLogger adds locus to clicks and trace only when asked", () => {
  let t = 0;
  const v = new LinearView({ view: "map", layer: CUBE, axes: ["x", "y"], scale: [4, 4], offset: [0, 0] });
  const plain = new EventLogger({ now: () => t });
  plain.move(4, 4);
  assert.equal(plain.trace[0].length, 4);
  assert.equal("locus" in plain.click(4, 4).payload, false);
  const log = new EventLogger({ now: () => t, locate: (x, y) => v.locus(x, y) });
  log.move(8, 4);
  assert.deepEqual(log.trace[0][4].index, [2, 1]);
  const ev = log.click(8, 4);
  assert.deepEqual(ev.payload.locus.index, [2, 1]);
  assert.equal(ev.payload.view, "map");
});

test("declareLayer PUTs the declaration", async () => {
  let seen;
  const fetch = async (url, init) => { seen = { url, init }; return { ok: true, json: async () => ({ ...CUBE, version: 1 }) }; };
  const out = await declareLayer({ baseUrl: "http://s/stem/", sessionId: "a b", token: "dev", fetch }, CUBE);
  assert.equal(seen.url, "http://s/stem/sessions/a%20b/layers/cube");
  assert.equal(seen.init.method, "PUT");
  assert.equal(out.version, 1);
});

test("pixel items are in the layer's axis order, null outside", () => {
  const v = new LinearView({ view: "map", layer: CUBE, axes: ["x", "y"], scale: [4, 4], offset: [0, 0] });
  assert.equal(v.pixelItem(4 * 40.5, 4 * 20.2), "cube/px:20,40"); // y, x
  assert.equal(v.pixelItem(-1, 5), null);
  assert.equal(v.pixelItem(4 * 96 + 1, 5), null);
  const s = new LinearView({ view: "spec", layer: CUBE, axes: ["channel"] });
  assert.equal(s.pixelItem(10), null); // channel is not a leading axis
});
