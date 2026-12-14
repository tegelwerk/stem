// A synthetic X-ray fluorescence cube for the spectral-cube toy: a leaf-like
// map (96 x 64 pixels) with 256 energy channels. Iron sits in a vein, zinc in
// a few spots, calcium everywhere with a gradient, on a smooth background with
// deterministic noise, so tests and screenshots repeat exactly.

export const LINES = [
  { name: "Ca Ka", keV: 3.69 },
  { name: "Fe Ka", keV: 6.4 },
  { name: "Fe Kb", keV: 7.06 },
  { name: "Cu Ka", keV: 8.05 },
  { name: "Zn Ka", keV: 8.64 },
];

function rng(seed) {
  let s = seed >>> 0;
  return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296);
}

export function abundance(y, x, ny, nx) {
  const u = x / nx, v = y / ny;
  const leaf = ((u - 0.5) / 0.48) ** 2 + ((v - 0.5) / 0.45) ** 2 < 1 ? 1 : 0.05;
  const vein = Math.exp(-(((v - 0.5 - 0.15 * Math.sin(6 * u)) / 0.04) ** 2)) * leaf;
  const spots = [[0.3, 0.3], [0.7, 0.62], [0.58, 0.25]].reduce((a, [sx, sy]) => a + Math.exp(-(((u - sx) ** 2 + (v - sy) ** 2) / 0.0012)), 0) * leaf;
  return { Ca: leaf * (0.4 + 0.6 * u), Fe: 0.1 * leaf + 2.2 * vein, Cu: 0.15 * leaf, Zn: 0.05 * leaf + 1.8 * spots };
}

// coefficients: channel -> keV, as in the layer declaration (keV = c0 + c1 i + ...).
export function makeCube({ ny = 64, nx = 96, nc = 256, coefficients = [0, 0.04], seed = 7, counts = 40 } = {}) {
  const keV = (i) => coefficients.reduce((w, c, k) => w + c * i ** k, 0);
  const energies = Float32Array.from({ length: nc }, (_, i) => keV(i));
  const data = new Float32Array(ny * nx * nc);
  const r = rng(seed);
  const peak = (e, e0, h) => h * Math.exp(-(((e - e0) / 0.12) ** 2) / 2);
  for (let y = 0; y < ny; y++) for (let x = 0; x < nx; x++) {
    const a = abundance(y, x, ny, nx);
    const base = (y * nx + x) * nc;
    for (let c = 0; c < nc; c++) {
      const e = energies[c];
      let v = 0.6 * Math.exp(-e / 4) + peak(e, 3.69, a.Ca) + peak(e, 6.4, a.Fe) + peak(e, 7.06, 0.13 * a.Fe) + peak(e, 8.05, a.Cu) + peak(e, 8.64, a.Zn);
      v *= counts;
      data[base + c] = Math.max(0, v + Math.sqrt(v + 1) * (r() - 0.5) * 1.5);
    }
  }
  return { ny, nx, nc, energies, data };
}

// Sum over channels [c0, c1) for every pixel.
export function windowSum(cube, c0, c1) {
  const { ny, nx, nc, data } = cube;
  const lo = Math.max(0, Math.floor(Math.min(c0, c1))), hi = Math.min(nc, Math.ceil(Math.max(c0, c1)));
  const out = new Float32Array(ny * nx);
  for (let p = 0; p < ny * nx; p++) {
    let s = 0;
    for (let c = lo; c < hi; c++) s += data[p * nc + c];
    out[p] = s;
  }
  return out;
}

export function spectrumAt(cube, y, x) {
  const { nx, nc, data } = cube;
  const p = (Math.floor(y) * nx + Math.floor(x)) * nc;
  return data.slice(p, p + nc);
}

// Mean spectrum of pixels [y0, y1) x [x0, x1).
export function regionMean(cube, y0, x0, y1, x1) {
  const { ny, nx, nc, data } = cube;
  const [ya, yb] = [Math.max(0, Math.floor(Math.min(y0, y1))), Math.min(ny, Math.ceil(Math.max(y0, y1)))];
  const [xa, xb] = [Math.max(0, Math.floor(Math.min(x0, x1))), Math.min(nx, Math.ceil(Math.max(x0, x1)))];
  const out = new Float32Array(nc);
  let n = 0;
  for (let y = ya; y < yb; y++) for (let x = xa; x < xb; x++, n++) {
    const p = (y * nx + x) * nc;
    for (let c = 0; c < nc; c++) out[c] += data[p + c];
  }
  return n ? out.map((v) => v / n) : out;
}
