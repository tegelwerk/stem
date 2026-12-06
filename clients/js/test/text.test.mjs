import test from "node:test";
import assert from "node:assert/strict";
import { anchor, expand, linkTarget, parseItem, quote, spanItem, tokenize } from "../text.js";

const TEXT =
  "The petiole has a ring of vascular bundles. Each bundle has phloem outside and xylem inside.\n\n" +
  "Collenchyma lies under the epidermis. The pith is parenchyma.";

test("tokenize keeps hyphens and apostrophes inside words", () => {
  assert.deepEqual(tokenize("cell-wall isn't  thick").map((w) => w.text), ["cell-wall", "isn't", "thick"]);
});

test("items round-trip", () => {
  assert.deepEqual(parseItem(spanItem(12, 19)), { surface: null, start: 12, end: 19 });
  assert.equal(parseItem("s3"), null);
});

test("a quote re-anchors after the text is edited, and picks the right repeat", () => {
  const s = TEXT.indexOf("bundle has"), sel = quote(TEXT, s, s + 6);
  const edited = "NOTE: revised. " + TEXT.replace("ring of", "single ring of");
  const a = anchor(edited, sel);
  assert.equal(edited.slice(a.start, a.end), "bundle");
  assert.ok(edited.slice(a.end).startsWith(" has phloem")); // not the "bundles" earlier
});

test("expand grows a word to its sentence or paragraph", () => {
  const s = TEXT.indexOf("phloem");
  const sent = expand(TEXT, s, s + 6, "sentence");
  assert.equal(TEXT.slice(sent.start, sent.end), "Each bundle has phloem outside and xylem inside.");
  const para = expand(TEXT, s, s + 6, "paragraph");
  assert.ok(TEXT.slice(para.start, para.end).startsWith("The petiole"));
  assert.ok(TEXT.slice(para.start, para.end).endsWith("xylem inside."));
  const w = expand(TEXT, s + 2, s + 2, "word");
  assert.equal(TEXT.slice(w.start, w.end), "phloem");
});

test("a link becomes a Web Annotation target; 'this sentence' widens it", () => {
  const s = TEXT.indexOf("pith");
  const words = [{ word: "this" }, { word: "sentence" }, { word: "is" }, { word: "wrong" }];
  const t = linkTarget(TEXT, { word_index: 0, item: spanItem(s, s + 4) }, words, "doc://x");
  assert.equal(t.unit, "sentence");
  assert.equal(t.selector[1].exact, "The pith is parenchyma.");
  const plain = linkTarget(TEXT, { word_index: 2, item: spanItem(s, s + 4) }, words);
  assert.equal(plain.unit, "span");
  assert.equal(plain.selector[1].exact, "pith");
});

// ---- PDF pages -------------------------------------------------------------
import { SurfaceSet, TextSurface, exactOf, selectors } from "../text.js";

test("items can carry a page prefix", () => {
  assert.equal(spanItem(5, 11, "p2"), "p2/t:5-11");
  assert.deepEqual(parseItem("p2/t:5-11"), { surface: "p2", start: 5, end: 11 });
  assert.deepEqual(parseItem("t:5-11"), { surface: null, start: 5, end: 11 });
});

test("with a page, selectors refine an RFC 3778 page fragment", () => {
  const sels = selectors(TEXT, 4, 11, 2);
  assert.equal(sels[0].type, "FragmentSelector");
  assert.equal(sels[0].value, "page=2");
  assert.deepEqual(sels[0].refinedBy, { type: "TextPositionSelector", start: 4, end: 11 });
  assert.equal(exactOf(sels), "petiole");
  assert.equal(exactOf(selectors(TEXT, 4, 11)), "petiole");
});

// A pdf.js text layer: one <span> per run, <br> at line ends, no spaces between.
function textLayer(lines) {
  const doc = { location: { href: "https://x/sample.pdf" } };
  const node = (tagName, kids = []) => {
    const el = { nodeType: 1, tagName, ownerDocument: doc, childNodes: kids, getAttribute: () => null, hasAttribute: () => false };
    return el;
  };
  const kids = [];
  for (const runs of lines) {
    for (const r of runs) kids.push(node("SPAN", [{ nodeType: 3, textContent: r }]));
    kids.push(node("BR"));
  }
  return node("DIV", kids);
}

test("a PDF text layer is joined with spaces between runs and newlines at <br>", () => {
  const root = textLayer([["In micro-CT the", "xylem vessels"], ["are dark voids."]]);
  const s = new TextSurface(root, { id: "p2", page: 2, separateElements: true });
  assert.equal(s.text, "In micro-CT the xylem vessels\nare dark voids.\n");
  assert.deepEqual(s.words.map((w) => w.text), ["In", "micro-CT", "the", "xylem", "vessels", "are", "dark", "voids"]);
  // each node's offset still points at its own characters
  const n = s.nodes[1];
  assert.equal(s.text.slice(n.start, n.start + n.node.textContent.length), "xylem vessels");
  // links route to the right page
  const set = new SurfaceSet(null, [s]);
  const x = s.text.indexOf("xylem");
  const t = set.linkTarget({ word_index: 0, item: spanItem(x, x + 5, "p2") }, [{ word: "this" }, { word: "is" }]);
  assert.equal(t.page, 2);
  assert.equal(t.exact, "xylem");
  assert.equal(t.selector[1].value, "page=2");
  const sent = set.linkTarget({ word_index: 0, item: spanItem(x, x + 5, "p2") }, [{ word: "this" }, { word: "sentence" }]);
  assert.equal(sent.exact, "In micro-CT the xylem vessels\\nare dark voids.".replace("\\n", "\n"));
});
