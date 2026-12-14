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
// Anything else is an application item ("s3"): valid, opaque to stem.

const NUM = String.raw`-?\d+(?:\.\d+)?`;
export const TEXT = /^(?:([^/]+)\/)?t:(\d+)-(\d+)$/;
export const FIGURE = /^p(\d+)\/(fig[:@][^/]+)$/;
export const BOX = new RegExp(String.raw`^p(\d+)/box:(${NUM}),(${NUM}),(${NUM}),(${NUM})$`);

// {kind: "text" | "figure" | "box" | "app", ...}, or null for a missing item.
export function parseAnyItem(item) {
  if (!item) return null;
  let m = TEXT.exec(item);
  if (m) return { kind: "text", surface: m[1] || null, start: +m[2], end: +m[3] };
  m = FIGURE.exec(item);
  if (m) return { kind: "figure", page: +m[1], figure: m[2] };
  m = BOX.exec(item);
  if (m) return { kind: "box", page: +m[1], rect: m.slice(2).map(Number) };
  return { kind: "app", item };
}

export { spanItem } from "./text.js";
export const figureItem = (page, figureId) => `p${page}/${figureId}`;
export const boxItem = (page, rect) => `p${page}/box:${rect.map((x) => +(+x).toFixed(2)).join(",")}`;
