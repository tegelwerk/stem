// GLOSSY accessibility bridge.
//
// Pages built to be accessible already say what their elements are: a role
// (button, img, graphics-symbol, ...) and an accessible name ("Save",
// "vascular bundle 7"). Screen readers read that out; voice-control tools match
// spoken words against it. GLOSSY can read the same tree to learn what the
// pointer was on, without the page implementing the full application contract.
//
// Pages can read only the DOM, not the browser's computed accessibility tree,
// so this file computes a subset of the W3C Accessible Name and Description
// Computation 1.2: aria-labelledby, aria-label, alt, <label>, SVG <title>,
// the title attribute, and name-from-content for roles that allow it. That
// covers labelled controls and labelled SVG graphics. For the full algorithm,
// pass computeName from the dom-accessibility-api package.
//
// Two attributes connect an element to data in Tiled; ARIA has none for that:
//   data-glossy-item  item id (segment, peak, object)
//   data-glossy-uri   Tiled URI of the node the item lives in
//
// What this cannot see: anything drawn into a <canvas> or WebGL context. A
// canvas is one element, so a data viewer still needs hitTest/screenToWorld.

const IMPLICIT = {
  a: (el) => (el.hasAttribute("href") ? "link" : null),
  area: (el) => (el.hasAttribute("href") ? "link" : null),
  article: () => "article",
  aside: () => "complementary",
  button: () => "button",
  canvas: () => null,
  dialog: () => "dialog",
  figure: () => "figure",
  form: () => "form",
  h1: () => "heading", h2: () => "heading", h3: () => "heading",
  h4: () => "heading", h5: () => "heading", h6: () => "heading",
  img: (el) => (el.getAttribute("alt") === "" ? "presentation" : "img"),
  input: (el) => ({
    button: "button", submit: "button", reset: "button", checkbox: "checkbox",
    radio: "radio", range: "slider", number: "spinbutton", search: "searchbox",
  })[(el.getAttribute("type") || "text").toLowerCase()] || "textbox",
  li: () => "listitem",
  main: () => "main",
  nav: () => "navigation",
  ol: () => "list", ul: () => "list",
  option: () => "option",
  select: () => "combobox",
  svg: () => "graphics-document",
  table: () => "table", td: () => "cell", th: () => "columnheader", tr: () => "row",
  textarea: () => "textbox",
};

// Roles whose name may come from their text content (accname 1.2, step 2F).
const NAME_FROM_CONTENT = new Set([
  "button", "cell", "checkbox", "columnheader", "heading", "link", "menuitem",
  "option", "radio", "row", "rowheader", "switch", "tab", "tooltip", "treeitem",
]);

// Roles worth stopping at when walking up from the element under the pointer.
const MEANINGFUL = new Set([
  ...NAME_FROM_CONTENT, "img", "figure", "graphics-symbol", "graphics-object",
  "slider", "spinbutton", "textbox", "searchbox", "combobox", "listitem",
]);

const tag = (el) => (el.tagName || "").toLowerCase();
const clean = (s) => (s || "").replace(/\s+/g, " ").trim();

export function role(el) {
  const explicit = clean(el.getAttribute?.("role")).split(" ")[0];
  if (explicit) return explicit;
  const f = IMPLICIT[tag(el)];
  return f ? f(el) : null;
}

function hidden(el) {
  return el.getAttribute?.("aria-hidden") === "true" || el.hasAttribute?.("hidden");
}

function text(el) {
  if (el.nodeType === 3) return el.textContent || "";
  if (hidden(el)) return "";
  if (tag(el) === "title") return ""; // SVG titles name their parent, not the text
  const kids = el.childNodes ? [...el.childNodes] : [];
  return kids.length ? kids.map(text).join(" ") : el.textContent || "";
}

function byIds(el, attr) {
  const doc = el.ownerDocument;
  const ids = clean(el.getAttribute(attr)).split(" ").filter(Boolean);
  return clean(ids.map((id) => doc?.getElementById(id)).filter(Boolean).map((r) => text(r)).join(" "));
}

export function accessibleName(el) {
  if (!el || hidden(el)) return "";
  if (el.getAttribute("aria-labelledby")) {
    const n = byIds(el, "aria-labelledby");
    if (n) return n;
  }
  const label = clean(el.getAttribute("aria-label"));
  if (label) return label;
  const t = tag(el);
  if (t === "img" || (t === "input" && el.getAttribute("type") === "image")) {
    const alt = clean(el.getAttribute("alt"));
    if (alt) return alt;
  }
  if (el.labels && el.labels.length) return clean([...el.labels].map(text).join(" "));
  const svgTitle = (el.children ? [...el.children] : []).find((c) => tag(c) === "title");
  if (svgTitle) return clean(svgTitle.textContent);
  if (NAME_FROM_CONTENT.has(role(el))) {
    const n = clean(text(el));
    if (n) return n;
  }
  return clean(el.getAttribute("title"));
}

export function accessibleDescription(el) {
  if (el.getAttribute("aria-describedby")) return byIds(el, "aria-describedby");
  const d = clean(el.getAttribute("aria-description"));
  if (d) return d;
  const desc = (el.children ? [...el.children] : []).find((c) => tag(c) === "desc");
  return desc ? clean(desc.textContent) : "";
}

// What GLOSSY records about an element: the nearest meaningful element at or
// above it, its role, name, description and data reference, and the names of
// the labelled containers above it (e.g. "Petiole section 3" > "bundle 7").
export function describe(el, { computeName = accessibleName } = {}) {
  let node = el;
  while (node && node.getAttribute) {
    const r = role(node);
    if (node.hasAttribute("data-glossy-item") || MEANINGFUL.has(r) || (r && node.getAttribute("aria-label"))) break;
    node = node.parentElement;
  }
  if (!node || !node.getAttribute) return null;
  const context = [];
  for (let p = node.parentElement; p && p.getAttribute; p = p.parentElement) {
    const r = role(p);
    if (r === "graphics-document" || r === "group" || r === "figure" || r === "region" || p.hasAttribute("data-glossy-uri")) {
      const n = computeName(p);
      if (n) context.unshift(n);
    }
  }
  const up = (attr) => {
    for (let p = node; p && p.getAttribute; p = p.parentElement) if (p.hasAttribute(attr)) return p.getAttribute(attr);
    return null;
  };
  return {
    item: node.getAttribute("data-glossy-item") || null,
    uri: up("data-glossy-uri"),
    role: role(node),
    name: computeName(node),
    description: accessibleDescription(node) || null,
    roledescription: clean(node.getAttribute("aria-roledescription")) || null,
    context,
  };
}

// A hitTest for EventLogger: (x, y) relative to root -> item id, else the
// accessible name, else null. Pair with describeAt for the full record.
export function domHitTest(root, opts = {}) {
  const at = describeAt(root, opts);
  return (x, y) => {
    const d = at(x, y);
    return d ? d.item || d.name || null : null;
  };
}

export function describeAt(root, opts = {}) {
  const doc = root.ownerDocument;
  return (x, y) => {
    const r = root.getBoundingClientRect();
    const el = doc.elementFromPoint(r.left + x, r.top + y);
    return el && root.contains(el) ? describe(el, opts) : null;
  };
}

// Every named, meaningful element under root: what a voice-control tool would
// offer as targets ("click Save"), and what GLOSSY can match spoken words to.
export function targets(root, opts = {}) {
  const { computeName = accessibleName } = opts;
  const out = [];
  const walk = (el) => {
    if (!el.getAttribute || hidden(el)) return;
    const r = role(el);
    if ((MEANINGFUL.has(r) || el.hasAttribute("data-glossy-item")) && computeName(el)) out.push(describe(el, opts));
    for (const c of el.children || []) walk(c);
  };
  walk(root);
  return out;
}
