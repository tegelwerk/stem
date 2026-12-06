// Find the figures on a PDF page from pdf.js's operator list.
//
// A figure in a typeset paper is almost always an embedded image (painted into
// the unit square under the current transform) or an embedded PDF/EPS, which
// pdflatex and most tools place as a form XObject with its own bounding box.
// Following save/restore/transform through the operator list gives each one's
// box on the page. The caption ("Figure 3: ...", "Fig. 3.") nearest below it,
// or just above it, gives the figure its number.
//
// Not found: figures drawn straight into the page content (TikZ, some
// plotting backends) with no image or form around them. Those can still be
// boxed by hand in the toy (shift-drag).
//
// Boxes are returned in PDF points from the top left of the page, the frame
// used for SyncTeX and RFC 3778 viewrect.

const mul = (m, n) => [
  m[0] * n[0] + m[2] * n[1], m[1] * n[0] + m[3] * n[1],
  m[0] * n[2] + m[2] * n[3], m[1] * n[2] + m[3] * n[3],
  m[0] * n[4] + m[2] * n[5] + m[4], m[1] * n[4] + m[3] * n[5] + m[5],
];
const apply = (m, x, y) => [m[0] * x + m[2] * y + m[4], m[1] * x + m[3] * y + m[5]];

function boxOf(m, x0, y0, x1, y1) {
  const pts = [apply(m, x0, y0), apply(m, x1, y0), apply(m, x0, y1), apply(m, x1, y1)];
  const xs = pts.map((p) => p[0]), ys = pts.map((p) => p[1]);
  return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)];
}

const area = (b) => Math.max(0, b[2] - b[0]) * Math.max(0, b[3] - b[1]);
const overlap = (a, b) => area([Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])]);

const CAPTION = /^\s*(?:Figure|Fig\.?)\s*~?\s*(\d+[a-z]?)\b/i;

// opList: {fnArray, argsArray} from page.getOperatorList(); OPS: pdfjs.OPS.
// view: page.view ([x0, y0, x1, y1] in PDF space). textItems: getTextContent().items.
export function findFigures(opList, OPS, view, textItems = [], { minFrac = 0.004, maxFrac = 0.85 } = {}) {
  const [vx0, vy0, vx1, vy1] = view;
  const pageArea = (vx1 - vx0) * (vy1 - vy0);
  let ctm = [1, 0, 0, 1, 0, 0];
  const stack = [];
  let formDepth = 0;
  const raw = [];
  const { fnArray, argsArray } = opList;
  for (let i = 0; i < fnArray.length; i++) {
    const f = fnArray[i], a = argsArray[i];
    if (f === OPS.save) stack.push(ctm);
    else if (f === OPS.restore) ctm = stack.pop() || [1, 0, 0, 1, 0, 0];
    else if (f === OPS.transform) ctm = mul(ctm, a);
    else if (f === OPS.paintFormXObjectBegin) {
      stack.push(ctm);
      const [matrix, bbox] = a;
      if (matrix) ctm = mul(ctm, matrix);
      if (formDepth === 0 && bbox) raw.push({ kind: "form", box: boxOf(ctm, bbox[0], bbox[1], bbox[2], bbox[3]) });
      formDepth++;
    } else if (f === OPS.paintFormXObjectEnd) {
      ctm = stack.pop() || [1, 0, 0, 1, 0, 0];
      formDepth = Math.max(0, formDepth - 1);
    } else if (formDepth === 0 && (f === OPS.paintImageXObject || f === OPS.paintInlineImageXObject || f === OPS.paintImageXObjectRepeat)) {
      raw.push({ kind: "image", box: boxOf(ctm, 0, 0, 1, 1) });
    }
  }

  // keep plausible sizes, merge boxes that overlap (a figure built from pieces)
  const boxes = [];
  for (const r of raw.filter((r) => area(r.box) / pageArea >= minFrac && area(r.box) / pageArea <= maxFrac)) {
    const hit = boxes.find((b) => overlap(b.box, r.box) > 0.2 * Math.min(area(b.box), area(r.box)));
    if (hit) {
      hit.box = [Math.min(hit.box[0], r.box[0]), Math.min(hit.box[1], r.box[1]), Math.max(hit.box[2], r.box[2]), Math.max(hit.box[3], r.box[3])];
      hit.kinds.add(r.kind);
    } else boxes.push({ box: r.box, kinds: new Set([r.kind]) });
  }

  const captions = textItems
    .map((t) => ({ m: CAPTION.exec(t.str || ""), x: t.transform[4], y: t.transform[5], str: t.str }))
    .filter((c) => c.m);

  return boxes
    .sort((p, q) => q.box[3] - p.box[3] || p.box[0] - q.box[0])
    .map((b, k) => {
      const [x0, y0, x1, y1] = b.box;
      // nearest caption below (within 90 pt) or above (within 40 pt), overlapping horizontally
      let best = null;
      for (const c of captions) {
        const below = y0 - c.y, above = c.y - y1;
        const d = below >= -2 && below <= 90 ? below : above >= 0 && above <= 40 ? above + 50 : null;
        if (d == null || c.x > x1 + 40) continue;
        if (!best || d < best.d) best = { d, c };
      }
      const number = best ? best.c.m[1] : null;
      return {
        id: number ? `fig:${number}` : `fig@${k}`,
        number,
        caption: best ? best.c.str : null,
        kinds: [...b.kinds],
        // PDF points from the page's top left
        rect: { x: x0 - vx0, y: vy1 - y1, w: x1 - x0, h: y1 - y0 },
      };
    });
}

// Is a point (PDF points from the top left) inside a figure? Returns the
// figure and the point's position inside it, 0..1 across and down.
export function figureAt(figures, x, y) {
  for (const f of figures) {
    const { rect: r } = f;
    if (x >= r.x && x <= r.x + r.w && y >= r.y && y <= r.y + r.h) return { figure: f, u: (x - r.x) / r.w, v: (y - r.y) / r.h };
  }
  return null;
}
