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
  assert.deepEqual(parseItem(spanItem(12, 19)), { start: 12, end: 19 });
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
