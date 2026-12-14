import test from "node:test";
import assert from "node:assert/strict";
import { makeCube, windowSum, spectrumAt, regionMean, abundance } from "./cube.js";

const cube = makeCube({ ny: 32, nx: 48, nc: 256 });

test("cube has the declared shape and repeats", () => {
  assert.equal(cube.data.length, 32 * 48 * 256);
  assert.deepEqual(makeCube({ ny: 32, nx: 48 }).data.slice(0, 50), cube.data.slice(0, 50));
});

test("the iron window is brighter on the vein than off it", () => {
  const fe = windowSum(cube, 6.2 / 0.04, 6.6 / 0.04);
  let on = null, off = null;
  for (let y = 0; y < 32; y++) for (let x = 0; x < 48; x++) {
    const a = abundance(y, x, 32, 48);
    if (a.Fe > 1.5 && on === null) on = fe[y * 48 + x];
    if (a.Fe < 0.2 && a.Ca > 0.3 && off === null) off = fe[y * 48 + x];
  }
  assert.ok(on > 3 * off, `${on} vs ${off}`);
});

test("a one-pixel region mean is that pixel's spectrum", () => {
  assert.deepEqual(Array.from(regionMean(cube, 5, 7, 6, 8)), Array.from(spectrumAt(cube, 5, 7)));
});
