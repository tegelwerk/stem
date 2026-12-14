// Reference view transforms for partner viewers (stem contract, layers and locus).
//
// A view shows one declared layer on screen. Its state is linear per screen
// axis:   screen = offset + scale * index   (index: level-0 array index)
// and the layer declaration turns an index into world units:
//   world = translation + scale * index           (OME-NGFF, per axis)
//   world = c0 + c1*i + c2*i^2 + ...              (spectral calibration)
//
// A viewer logs a "view" event whenever its state changes (view.state()) and
// puts view.locus(x, y) on clicks and trace samples (EventLogger's locate
// option). stem can then check every logged position against the declared
// transforms (the conformance check) and resolve it to data, at any zoom.
//
// A 2D map view has two screen axes (layer axes for screen x and y); a
// spectrum view has one (the spectral axis on screen x). Nothing here needs a
// DOM; the toys and tests use it in the browser and in node.

import { pixelItem } from "./items.js";

// ---- layer: index <-> world -------------------------------------------------------

export function axisOf(layer, name) {
  const a = (layer.axes || []).find((x) => x.name === name);
  if (!a) throw new Error(`layer ${layer.layer_id} has no axis ${name}`);
  return a;
}

function poly(c, i) {
  let w = 0;
  for (let k = c.length - 1; k >= 0; k--) w = w * i + c[k];
  return w;
}

function dpoly(c, i) {
  let d = 0;
  for (let k = c.length - 1; k >= 1; k--) d = d * i + k * c[k];
  return d;
}

function calibration(layer, name) {
  const s = layer.spectral;
  return s && s.axis === name && s.coefficients?.length ? s.coefficients : null;
}

// World value of index i on the named axis.
export function toWorld(layer, name, i) {
  const c = calibration(layer, name);
  if (c) return poly(c, i);
  const a = axisOf(layer, name);
  return (a.translation ?? 0) + (a.scale ?? 1) * i;
}

// d world / d index at i: world units per index unit.
export function worldPerIndex(layer, name, i = 0) {
  const c = calibration(layer, name);
  if (c) return c.length > 1 ? dpoly(c, i) : 0;
  return axisOf(layer, name).scale ?? 1;
}

// Index of world value w on the named axis (Newton's method for a calibration).
export function toIndex(layer, name, w) {
  const c = calibration(layer, name);
  if (!c) {
    const a = axisOf(layer, name);
    return (w - (a.translation ?? 0)) / (a.scale ?? 1);
  }
  if (c.length < 2 || c.every((x, k) => k < 2 || x === 0)) return (w - c[0]) / c[1];
  let i = (w - c[0]) / c[1];
  for (let k = 0; k < 50; k++) {
    const step = (poly(c, i) - w) / dpoly(c, i);
    i -= step;
    if (Math.abs(step) < 1e-10) break;
  }
  return i;
}

// ---- view: screen <-> index ---------------------------------------------------------

export class LinearView {
  // view: ID of this canvas; layer: the declaration (as sent to stem);
  // axes: layer axes on screen x (and y); scale, offset: per screen axis.
  constructor({ view, layer, axes, scale, offset, level = 0, viewGroup = null, slice = null, tolerance = 3 }) {
    if (!axes?.length || axes.length > 2) throw new Error("a view shows one or two layer axes");
    Object.assign(this, { view, layer, axes: [...axes], level, viewGroup, slice, tolerance });
    this.scale = scale ? [...scale] : axes.map(() => 1);
    this.offset = offset ? [...offset] : axes.map(() => 0);
  }

  get dims() { return this.axes.length; }

  toIndex(...screen) { return this.axes.map((_, k) => (screen[k] - this.offset[k]) / this.scale[k]); }
  toScreen(...index) { return this.axes.map((_, k) => this.offset[k] + this.scale[k] * index[k]); }
  toWorld(index) { return this.axes.map((a, k) => toWorld(this.layer, a, index[k])); }

  // Zoom by factor f keeping the screen point (sx, sy) on the same data.
  zoomAt(f, ...screen) {
    for (let k = 0; k < this.dims; k++) {
      const i = (screen[k] - this.offset[k]) / this.scale[k];
      this.scale[k] *= f;
      this.offset[k] = screen[k] - this.scale[k] * i;
    }
    return this;
  }

  panBy(...d) { for (let k = 0; k < this.dims; k++) this.offset[k] += d[k] ?? 0; return this; }

  // Show index range [lo, hi] on axis k across `pixels` screen pixels.
  fit(k, lo, hi, pixels, margin = 0) {
    this.scale[k] = (pixels - 2 * margin) / (hi - lo);
    this.offset[k] = margin - this.scale[k] * lo;
    return this;
  }

  // Payload of a "view" event (schemas/v0/event.schema.json#/$defs/view).
  state() {
    const s = { view: this.view, layer: this.layer.layer_id, axes: [...this.axes], scale: [...this.scale], offset: [...this.offset], level: this.level };
    if (this.viewGroup) s.view_group = this.viewGroup;
    if (this.slice) s.slice = { ...this.slice };
    return s;
  }

  // The pixel item under screen point (sx[, sy]), indices in the layer's axis
  // order ("cube/px:<y>,<x>" for a map with x across), or null outside the
  // data. The view's axes must be the layer's leading axes (any order).
  pixelItem(...screen) {
    const names = this.layer.axes.map((a) => a.name);
    const pos = this.axes.map((a) => names.indexOf(a));
    if ([...pos].sort((a, b) => a - b).some((p, k) => p !== k)) return null;
    const index = this.toIndex(...screen), out = new Array(pos.length);
    pos.forEach((p, k) => { out[p] = Math.floor(index[k]); });
    const shape = this.layer.shape || [];
    if (out.some((v, k) => v < 0 || (shape[k] != null && v >= shape[k]))) return null;
    return pixelItem(this.layer.layer_id, out);
  }

  // Where screen point (sx[, sy]) is in data: schemas/v0/common.schema.json#/$defs/locus.
  locus(...screen) {
    const index = this.toIndex(...screen);
    const px = this.scale.map((s) => 1 / s);
    return {
      layer: this.layer.layer_id, view: this.view, axes: [...this.axes],
      index, world: this.toWorld(index), px, footprint: px.map((p) => p * this.tolerance),
    };
  }
}

// ---- declaring layers ----------------------------------------------------------------

// PUT the declaration to stem. Returns the stored record (with version).
export async function declareLayer({ baseUrl, sessionId, token, fetch: f = (...a) => globalThis.fetch(...a) }, layer) {
  const url = `${baseUrl.replace(/\/$/, "")}/sessions/${encodeURIComponent(sessionId)}/layers/${encodeURIComponent(layer.layer_id)}`;
  const r = await f(url, { method: "PUT", headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: JSON.stringify(layer) });
  if (!r.ok) throw new Error(`layer ${layer.layer_id}: ${r.status}`);
  return r.json();
}
