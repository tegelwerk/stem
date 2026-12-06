import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import { findFigures, figureAt } from "../pdffigures.js";

const OPS = { save: 10, restore: 11, transform: 12, paintFormXObjectBegin: 74, paintFormXObjectEnd: 75, paintImageXObject: 85, paintInlineImageXObject: 86, paintImageXObjectRepeat: 88 };
const VIEW = [0, 0, 612, 792];

test("an image under a transform, and a form with a bbox, become figure boxes with caption numbers", () => {
  const ops = {
    fnArray: [10, 12, 12, 85, 11, 10, 12, 74, 85, 75, 11],
    argsArray: [null, [1, 0, 0, 1, 200, 500], [150, 0, 0, 150, 0, 0], ["img", 10, 10], null,
      null, [0.5, 0, 0, 0.5, 100, 100], [null, [0, 0, 400, 200]], ["inner", 2, 2], null, null],
  };
  const text = [
    { str: "Figure 1: A section.", transform: [1, 0, 0, 1, 180, 480] },
    { str: "Fig. 2. Diameters", transform: [1, 0, 0, 1, 100, 80] },
    { str: "as Figure 3 shows", transform: [1, 0, 0, 1, 100, 300] }, // not a caption: does not start the line
  ];
  const figs = findFigures(ops, OPS, VIEW, text);
  assert.deepEqual(figs.map((f) => f.id), ["fig:1", "fig:2"]);
  assert.deepEqual(figs[0].rect, { x: 200, y: 792 - 650, w: 150, h: 150 });
  assert.deepEqual(figs[1].rect, { x: 100, y: 792 - 200, w: 200, h: 100 });
  assert.deepEqual(figs[1].kinds, ["form"]); // the image inside the form is not counted twice
  const hit = figureAt(figs, 275, 792 - 575);
  assert.equal(hit.figure.id, "fig:1");
  assert.ok(Math.abs(hit.u - 0.5) < 1e-9 && Math.abs(hit.v - 0.5) < 1e-9);
});

test("tiny images (bullets, logos) and full-page backgrounds are ignored", () => {
  const ops = { fnArray: [10, 12, 85, 11, 10, 12, 85, 11], argsArray: [null, [5, 0, 0, 5, 50, 50], ["dot"], null, null, [612, 0, 0, 792, 0, 0], ["bg"], null] };
  assert.deepEqual(findFigures(ops, OPS, VIEW), []);
});

// Against real pdf.js and the sample paper, when a pdf.js legacy build is at hand:
//   GLOSSY_PDFJS=/path/to/pdfjs-dist/legacy/build/pdf.mjs node --test ...
const PDFJS = process.env.GLOSSY_PDFJS;
const PAPER = new URL("../../../toys/pdf-annotate/paper/main.pdf", import.meta.url);
test("sample paper: both figures found with their numbers", { skip: !PDFJS && "set GLOSSY_PDFJS to run" }, async () => {
  const pdfjs = await import(PDFJS);
  const doc = await pdfjs.getDocument({ data: new Uint8Array(fs.readFileSync(PAPER)), verbosity: 0 }).promise;
  const found = [];
  for (let p = 1; p <= doc.numPages; p++) {
    const page = await doc.getPage(p);
    const figs = findFigures(await page.getOperatorList(), pdfjs.OPS, page.view, (await page.getTextContent()).items);
    found.push(...figs.map((f) => `p${p}/${f.id}/${f.kinds.join("+")}`));
  }
  assert.deepEqual(found, ["p1/fig:1/image", "p2/fig:2/form"]);
});
