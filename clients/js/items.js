// Item grammars: the strings an application puts in payload.item.
//
// Grounding treats an item as an opaque key, so any string works. These are
// the grammars stem defines, so that every application writes the same target
// the same way (docs/contract/v0.md, section D). The Python twin is
// tegel_stem/items.py; both are tested against schemas/v0/examples/items.json.
//
//   t:120-151              text span on a text surface
//   p3/t:120-151           text span on surface "p3" (a PDF page)
//   p2/fig:1               Figure 1 on page 2 (numbered from its caption)
//   p2/fig@0               the first unnumbered figure on page 2
//   p3/box:72,96.5,200,80  a box on page 3: x, y, w, h in PDF points from the
//                          page's top left
//
// Items of declared layers start with the layer ID:
//
//   cube/px:120,88               a pixel: integer level-0 indices, layer axis order
//   labels/seg:204               segment 204 of a label layer
//   cube/roi:r3                  region r3 (the roi event's roi_id)
//   cube/range:6.2..6.6          a range on the spectral axis, world units
//   cube/roi:r3/range:6.2..6.6   a region and a range together
//
// Anything else is an application item ("s3"): valid, opaque to stem.

const NUM = String.raw`-?\d+(?:\.\d+)?`;
export const TEXT = /^(?:([^/]+)\/)?t:(\d+)-(\d+)$/;
export const FIGURE = /^p(\d+)\/(fig[:@][^/]+)$/;
export const BOX = new RegExp(String.raw`^p(\d+)/box:(${NUM}),(${NUM}),(${NUM}),(${NUM})$`);
const LAYER = String.raw`[A-Za-z][A-Za-z0-9_.-]{0,63}`;
export const PIXEL = new RegExp(String.raw`^(${LAYER})/px:(\d+(?:,\d+)*)$`);
export const SEGMENT = new RegExp(String.raw`^(${LAYER})/seg:([^/]+)$`);
export const REGION = new RegExp(String.raw`^(${LAYER})/roi:([^/]+)$`);
export const RANGE = new RegExp(String.raw`^(${LAYER})/range:(${NUM})\.\.(${NUM})$`);
export const JOINT = new RegExp(String.raw`^(${LAYER})/roi:([^/]+)/range:(${NUM})\.\.(${NUM})$`);

// {kind: "text" | "figure" | "box" | "app", ...}, or null for a missing item.
export function parseAnyItem(item) {
  if (!item) return null;
  let m = TEXT.exec(item);
  if (m) return { kind: "text", surface: m[1] || null, start: +m[2], end: +m[3] };
  m = FIGURE.exec(item);
  if (m) return { kind: "figure", page: +m[1], figure: m[2] };
  m = BOX.exec(item);
  if (m) return { kind: "box", page: +m[1], rect: m.slice(2).map(Number) };
  m = PIXEL.exec(item);
  if (m) return { kind: "pixel", layer: m[1], index: m[2].split(",").map(Number) };
  m = SEGMENT.exec(item);
  if (m) return { kind: "segment", layer: m[1], label: m[2] };
  m = JOINT.exec(item);
  if (m) return { kind: "joint", layer: m[1], roi: m[2], from: +m[3], to: +m[4] };
  m = REGION.exec(item);
  if (m) return { kind: "region", layer: m[1], roi: m[2] };
  m = RANGE.exec(item);
  if (m) return { kind: "range", layer: m[1], from: +m[2], to: +m[3] };
  return { kind: "app", item };
}

export { spanItem } from "./text.js";
export const figureItem = (page, figureId) => `p${page}/${figureId}`;
export const boxItem = (page, rect) => `p${page}/box:${rect.map((x) => +(+x).toFixed(2)).join(",")}`;
const num = (x) => String(+(+x).toFixed(2));
export const pixelItem = (layer, index) => `${layer}/px:${index.map((i) => Math.trunc(i)).join(",")}`;
export const segmentItem = (layer, label) => `${layer}/seg:${label}`;
export const regionItem = (layer, roiId) => `${layer}/roi:${roiId}`;
export const rangeItem = (layer, lo, hi) => `${layer}/range:${num(lo)}..${num(hi)}`;
export const jointItem = (layer, roiId, lo, hi) => `${regionItem(layer, roiId)}/range:${num(lo)}..${num(hi)}`;
