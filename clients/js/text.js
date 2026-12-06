// GLOSSY text grounding.
//
// The image toys ground "this" to a shape or segment. Here the target is a
// span of text on the page: the word the pointer rests on, or a selection made
// while talking ("these three words are the method", "this sentence is wrong").
//
// Items are character spans of the root's text, written "t:<start>-<end>", so
// the existing grounding (clicks, selections, fixations, hovers) works on text
// unchanged. Each span is also exported as W3C Web Annotation selectors:
//   TextPositionSelector  {start, end} in the root's text
//   TextQuoteSelector     {exact, prefix, suffix}, which re-anchors after edits
//
// Pure functions (tokenize, quote, anchor, expand, spanItem) need no DOM and
// are tested in node. TextSurface wraps a DOM element.

const WORD = /[\p{L}\p{N}][\p{L}\p{N}'’\-]*/gu;

export function tokenize(text) {
  const out = [];
  for (const m of text.matchAll(WORD)) out.push({ start: m.index, end: m.index + m[0].length, text: m[0] });
  return out;
}

export const spanItem = (start, end) => `t:${start}-${end}`;
export function parseItem(item) {
  const m = /^t:(\d+)-(\d+)$/.exec(item || "");
  return m ? { start: +m[1], end: +m[2] } : null;
}

export function quote(text, start, end, context = 32) {
  return {
    type: "TextQuoteSelector",
    exact: text.slice(start, end),
    prefix: text.slice(Math.max(0, start - context), start),
    suffix: text.slice(end, end + context),
  };
}

export function selectors(text, start, end) {
  return [{ type: "TextPositionSelector", start, end }, quote(text, start, end)];
}

// Find a TextQuoteSelector in (possibly edited) text: every occurrence of the
// exact string, scored by how much of the prefix and suffix still match.
export function anchor(text, sel) {
  const { exact, prefix = "", suffix = "" } = sel;
  if (!exact) return null;
  let best = null;
  for (let i = text.indexOf(exact); i >= 0; i = text.indexOf(exact, i + 1)) {
    let p = 0;
    while (p < prefix.length && text[i - 1 - p] === prefix[prefix.length - 1 - p]) p++;
    let s = 0;
    const j = i + exact.length;
    while (s < suffix.length && text[j + s] === suffix[s]) s++;
    const score = p + s;
    if (!best || score > best.score) best = { start: i, end: j, score };
  }
  return best;
}

// Grow a span to the sentence or paragraph around it ("this sentence").
export function expand(text, start, end, unit) {
  if (unit === "word") {
    const w = tokenize(text).find((t) => t.end > start && t.start < Math.max(end, start + 1));
    return w ? { start: w.start, end: w.end } : { start, end };
  }
  const stop = unit === "paragraph" ? /\n\s*\n/g : /[.!?](?=\s|$)|\n\s*\n/g;
  let s = 0, e = text.length;
  for (const m of text.matchAll(stop)) {
    const after = m.index + m[0].length;
    if (after <= start) s = after;
    else if (m.index >= end - 1) { e = unit === "paragraph" ? m.index : after; break; }
  }
  while (s < e && /\s/.test(text[s])) s++;
  while (e > s && /\s/.test(text[e - 1])) e--;
  return { start: s, end: e };
}

// Words for "this word / sentence / paragraph" in a transcript.
export const UNITS = { word: "word", words: "word", sentence: "sentence", sentences: "sentence", line: "sentence",
  paragraph: "paragraph", paragraphs: "paragraph", section: "paragraph" };

// Turn a GLOSSY link (word "this", item "t:120-131") and the words that follow
// it into a Web Annotation target; a unit noun right after the deictic widens
// the span ("this sentence").
export function linkTarget(text, link, transcriptWords = [], source = null) {
  const span = parseItem(link.item);
  if (!span) return null;
  const next = (transcriptWords[link.word_index + 1]?.word || "").toLowerCase().replace(/[^a-z]/g, "");
  const unit = UNITS[next] || null;
  const { start, end } = unit && unit !== "word" ? expand(text, span.start, span.end, unit) : span;
  return { source, unit: unit || "span", selector: selectors(text, start, end) };
}

// ---- DOM ------------------------------------------------------------------

function caretAt(doc, x, y) {
  if (doc.caretPositionFromPoint) {
    const p = doc.caretPositionFromPoint(x, y);
    return p ? { node: p.offsetNode, offset: p.offset } : null;
  }
  if (doc.caretRangeFromPoint) {
    const r = doc.caretRangeFromPoint(x, y);
    return r ? { node: r.startContainer, offset: r.startOffset } : null;
  }
  return null;
}

// A block of text on the page (an article, a log, a protocol) that GLOSSY can
// point into. Coordinates are relative to the element, as for EventLogger.
export class TextSurface {
  constructor(root, { source = null } = {}) {
    this.root = root;
    this.doc = root.ownerDocument;
    this.source = source || root.getAttribute?.("data-glossy-uri") || this.doc.location?.href || null;
    this.reindex();
  }

  // Concatenate text nodes; block elements are separated by a blank line so
  // sentence and paragraph boundaries survive.
  reindex() {
    const nodes = [];
    let text = "";
    const BLOCK = /^(P|DIV|LI|H[1-6]|PRE|BLOCKQUOTE|TR|SECTION|ARTICLE)$/;
    const walk = (el) => {
      for (const c of el.childNodes) {
        if (c.nodeType === 3) { nodes.push({ node: c, start: text.length }); text += c.textContent; }
        else if (c.nodeType === 1 && c.getAttribute("aria-hidden") !== "true") {
          const block = BLOCK.test(c.tagName);
          if (block && text && !text.endsWith("\n\n")) text += "\n\n";
          walk(c);
          if (block && !text.endsWith("\n\n")) text += "\n\n";
        }
      }
    };
    walk(this.root);
    this.text = text;
    this.nodes = nodes;
    this.words = tokenize(text);
  }

  offsetOf(node, offset) {
    const n = this.nodes.find((x) => x.node === node);
    return n ? n.start + offset : null;
  }

  rangeFor(start, end) {
    const r = this.doc.createRange();
    const at = (o, isEnd) => {
      const n = [...this.nodes].reverse().find((x) => x.start <= o && (isEnd || o < x.start + x.node.textContent.length));
      return n ? [n.node, Math.min(o - n.start, n.node.textContent.length)] : null;
    };
    const a = at(start, false), b = at(end, true);
    if (!a || !b) return null;
    r.setStart(...a); r.setEnd(...b);
    return r;
  }

  // The word under (x, y), only if the point is actually on it (caret APIs
  // snap to the nearest character even in margins).
  wordAt(x, y, slackPx = 2) {
    const box = this.root.getBoundingClientRect();
    const cx = box.left + x, cy = box.top + y;
    const c = caretAt(this.doc, cx, cy);
    if (!c || !this.root.contains(c.node)) return null;
    const o = this.offsetOf(c.node, c.offset);
    if (o == null) return null;
    const w = this.words.find((t) => t.start <= o && o <= t.end);
    if (!w) return null;
    const rect = [...(this.rangeFor(w.start, w.end)?.getClientRects() || [])]
      .find((r) => cx >= r.left - slackPx && cx <= r.right + slackPx && cy >= r.top - slackPx && cy <= r.bottom + slackPx);
    return rect ? w : null;
  }

  hitTest() {
    return (x, y) => {
      const w = this.wordAt(x, y);
      return w ? spanItem(w.start, w.end) : null;
    };
  }

  // The current selection inside the root, snapped out to whole words.
  selection() {
    const sel = this.doc.getSelection?.();
    if (!sel || sel.isCollapsed || !sel.rangeCount) return null;
    const r = sel.getRangeAt(0);
    if (!this.root.contains(r.startContainer) || !this.root.contains(r.endContainer)) return null;
    let s = this.offsetOf(r.startContainer, r.startOffset), e = this.offsetOf(r.endContainer, r.endOffset);
    if (s == null || e == null || e <= s) return null;
    const ws = this.words.filter((w) => w.end > s && w.start < e);
    if (!ws.length) return null;
    s = Math.min(s, ws[0].start); e = Math.max(e, ws[ws.length - 1].end);
    return { start: s, end: e, item: spanItem(s, e), text: this.text.slice(s, e), selector: selectors(this.text, s, e) };
  }

  // Log selections as "select" events: GLOSSY already treats them like clicks.
  bindSelection(logger) {
    let last = null;
    const done = () => {
      const s = this.selection();
      if (!s || s.item === last) return;
      last = s.item;
      logger.log("select", { item: s.item, text: s.text, selector: s.selector, source: this.source });
    };
    this.root.addEventListener("pointerup", done);
    this.root.addEventListener("keyup", done);
    return () => { this.root.removeEventListener("pointerup", done); this.root.removeEventListener("keyup", done); };
  }
}
