// A viewer session made with stem's own browser clients (view.js, events.js,
// items.js, mock.js), printed as JSON for make_viewer_fixture.py.
//
// The page: a map of a spectral cube (96 x 64 pixels, 2 um, 256 channels at
// 40 eV) and a spectrum view under it, both in one container the EventLogger is
// bound to, so every x, y and every view offset is in container pixels. Four
// remarks:
//   1. "this pixel is rich in iron"          click on a map pixel
//   2. "this band is iron K alpha"           range dragged on the spectrum
//   3. "this region and that band together"  zoom, box on the map, joint
//   4. "that spot looks damaged"             pointer resting on the zoomed map
//
//   node conformance/viewer_session.mjs > session.json

import { LinearView, toWorld } from "../clients/js/view.js";
import { EventLogger } from "../clients/js/events.js";
import { scriptTimings } from "../clients/js/mock.js";
import { rangeItem, regionItem, jointItem } from "../clients/js/items.js";

const CUBE = {
  layer_id: "cube",
  uri: "http://127.0.0.1:8001/api/v1/array/full/synthetic/cube",
  kind: "spectral_cube",
  shape: [64, 96, 256],
  dtype: "float32",
  axes: [
    { name: "y", type: "space", unit: "um", scale: 2, translation: 1000 },
    { name: "x", type: "space", unit: "um", scale: 2, translation: 500 },
    { name: "channel", type: "spectral", unit: "keV" },
  ],
  spectral: { axis: "channel", coefficients: [0.0, 0.04], unit: "keV" },
  displayed: ["x", "y"],
  view_group: "g1",
};
const ROI_SPECTRUM = {
  layer_id: "cube_r1",
  uri: null,
  kind: "spectrum",
  shape: [256],
  axes: [{ name: "channel", type: "spectral", unit: "keV" }],
  spectral: { axis: "channel", coefficients: [0.0, 0.04], unit: "keV" },
  derived: { from: "cube", region: "cube/roi:r1", reduction: "mean", over: ["y", "x"] },
  view_group: "g1",
};

// Map canvas at (0, 0), 384 x 256; spectrum canvas at (0, 280), 512 x 160.
const map = new LinearView({ view: "map", layer: CUBE, axes: ["x", "y"], viewGroup: "g1" });
map.fit(0, 0, 96, 384).fit(1, 0, 64, 256);
const spec = new LinearView({ view: "spec", layer: CUBE, axes: ["channel"], viewGroup: "g1", slice: { y: 20, x: 40 } });
spec.fit(0, 0, 256, 512);
const inMap = (x, y) => x >= 0 && x < 384 && y >= 0 && y < 256;
const inSpec = (x, y) => x >= 0 && x < 512 && y >= 280 && y < 440;

let t = 0;
const logger = new EventLogger({
  clientId: "pointer",
  now: () => t,
  sampleHz: 30,
  bufferMs: 60000,
  hitTest: (x, y) => (inMap(x, y) ? map.pixelItem(x, y) : null),
  locate: (x, y) => (inMap(x, y) ? map.locus(x, y) : inSpec(x, y) ? spec.locus(x) : null),
});
const view = (v) => logger.log("view", v.state());

const utterances = [];
function remark(id, text, press, act) {
  const script = scriptTimings(text, { leadMs: 300 });
  const at = (k) => press + script.words[k].start_ms + 40; // just after word k starts
  act(at);
  const end = press + script.durationMs;
  utterances.push({ id, press, end, script: { ...script, mock: true }, window: logger.window(press - 1500, end + 600) });
}

t = 0;
view(map);
view(spec);

remark("v1", "this pixel is rich in iron", 2000, (at) => {
  t = at(0) - 100; logger.move(161.3, 82.7);
  t = at(0); logger.click(161.3, 82.7);
});

remark("v2", "this band is iron K alpha", 6000, (at) => {
  const [lo, hi] = [spec.toIndex(318)[0], spec.toIndex(330)[0]];
  const [wlo, whi] = [toWorld(CUBE, "channel", lo), toWorld(CUBE, "channel", hi)];
  t = at(0);
  logger.log("range", { layer: "cube", axis: "channel", from: wlo, to: whi, from_index: lo, to_index: hi,
    view: "spec", view_group: "g1", item: rangeItem("cube", wlo, whi) });
});

remark("v3", "this region and that band together", 10000, (at) => {
  t = at(0) - 600;
  map.zoomAt(2, 200, 120);
  view(map);
  const p0 = map.toIndex(150, 90), p1 = map.toIndex(230, 150);
  t = at(0);
  logger.log("roi", { roi_id: "r1", layer: "cube", shape: "box", axes: ["x", "y"], points: [p0, p1],
    world: [map.toWorld(p0), map.toWorld(p1)], view: "map", view_group: "g1", item: regionItem("cube", "r1") });
  const [wlo, whi] = [6.2, 6.6];
  t = at(3);
  logger.log("joint", { layer: "cube", roi_id: "r1", axis: "channel", from: wlo, to: whi, view_group: "g1",
    item: jointItem("cube", "r1", wlo, whi) });
});

remark("v4", "that spot looks damaged", 15000, (at) => {
  const t0 = at(0) - 400;
  for (let k = 0; k < 30; k++) { t = t0 + k * 33.4; logger.move(240 + (k % 3) * 0.4, 101 + (k % 2) * 0.3); }
});

// All events, as EventLogger.flush would send them (view events fall outside the windows).
console.log(JSON.stringify({ layers: [CUBE, ROI_SPECTRUM], events: logger.events, utterances }, null, 1));
