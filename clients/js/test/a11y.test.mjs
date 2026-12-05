import test from "node:test";
import assert from "node:assert/strict";
import { accessibleName, describe, role, targets } from "../a11y.js";
import { EventLogger } from "../events.js";

// A minimal DOM: enough of Element for a11y.js, no browser needed.
class Doc { constructor() { this.ids = new Map(); } getElementById(id) { return this.ids.get(id) || null; } }
class Txt { constructor(s) { this.nodeType = 3; this.textContent = s; } }
class El {
  constructor(doc, tagName, attrs = {}, kids = []) {
    Object.assign(this, { ownerDocument: doc, tagName: tagName.toUpperCase(), nodeType: 1, attrs, parentElement: null });
    this.childNodes = kids.map((k) => (typeof k === "string" ? new Txt(k) : k));
    this.children = this.childNodes.filter((k) => k.nodeType === 1);
    this.children.forEach((c) => (c.parentElement = this));
    if (attrs.id) doc.ids.set(attrs.id, this);
  }
  getAttribute(a) { return a in this.attrs ? String(this.attrs[a]) : null; }
  hasAttribute(a) { return a in this.attrs; }
  get textContent() { return this.childNodes.map((k) => k.textContent).join(""); }
}

function petiolePage() {
  const d = new Doc();
  const h = (t, a, k) => new El(d, t, a, k);
  const phloem = h("path", { d: "M0" });
  const bundle = h("g", { role: "graphics-symbol", "aria-roledescription": "vascular bundle", "data-glossy-item": "seg-7" }, [
    h("title", {}, ["bundle 7"]), h("desc", {}, ["Phloem outside, xylem inside"]), phloem,
  ]);
  const svg = h("svg", { "aria-labelledby": "cap", "data-glossy-uri": "tiled://petiole/s3/labels" }, [bundle]);
  const cap = h("h2", { id: "cap" }, ["Petiole section 3"]);
  const save = h("button", {}, [h("svg", { "aria-hidden": "true" }), "Save ", h("span", {}, ["labels"])]);
  const zoom = h("button", { "aria-label": "Zoom in" }, ["+"]);
  const root = h("main", {}, [cap, svg, save, zoom]);
  return { root, svg, bundle, phloem, save, zoom };
}

test("roles: explicit first token wins, otherwise the element's implicit role", () => {
  const { svg, bundle, save } = petiolePage();
  assert.equal(role(svg), "graphics-document");
  assert.equal(role(bundle), "graphics-symbol");
  assert.equal(role(save), "button");
});

test("names follow accname order: labelledby, label, SVG title, content", () => {
  const { svg, bundle, save, zoom } = petiolePage();
  assert.equal(accessibleName(svg), "Petiole section 3");
  assert.equal(accessibleName(bundle), "bundle 7");
  assert.equal(accessibleName(save), "Save labels"); // hidden icon skipped
  assert.equal(accessibleName(zoom), "Zoom in");
});

test("describe walks up to the labelled symbol and carries its data reference", () => {
  const { phloem } = petiolePage();
  assert.deepEqual(describe(phloem), {
    item: "seg-7",
    uri: "tiled://petiole/s3/labels",
    role: "graphics-symbol",
    name: "bundle 7",
    description: "Phloem outside, xylem inside",
    roledescription: "vascular bundle",
    context: ["Petiole section 3"],
  });
});

test("targets lists what a voice-control tool would offer", () => {
  const { root } = petiolePage();
  assert.deepEqual(targets(root).map((t) => t.name), ["Petiole section 3", "bundle 7", "Save labels", "Zoom in"]);
});

test("EventLogger adds the target record to clicks when given describe", () => {
  const { phloem } = petiolePage();
  const log = new EventLogger({ now: () => 0, hitTest: () => "seg-7", describe: () => describe(phloem) });
  const ev = log.click(3, 4);
  assert.equal(ev.payload.target.name, "bundle 7");
  assert.equal(ev.payload.item, "seg-7");
});
