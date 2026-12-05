# GLOSSY and the accessibility tree

GLOSSY runs the accessibility stack in reverse. A screen reader takes what is on screen and speaks it. GLOSSY takes an expert's speech and attaches it to what is on screen. Both need the page to declare what its elements mean, so a page that is already accessible meets part of the GLOSSY application contract (DESIGN.md §8) for free.

## What the tree already gives

Browsers build an accessibility tree from the DOM. Each node has a role (button, img, heading, graphics-symbol), an accessible name, an optional description and states. Name computation is standardised in W3C Accessible Name and Description Computation 1.2. Voice-control tools match spoken words to these names: Apple Voice Control ("show names", "click Save"), Dragon and Windows Voice Access.

For drawings, the WAI-ARIA Graphics Module adds three roles:

- `graphics-document`: a self-contained picture, such as a section view.
- `graphics-object`: a part of the picture with its own parts.
- `graphics-symbol`: an atomic labelled symbol, such as one vascular bundle.

`aria-roledescription` names the kind of symbol, separate from the name of each instance.

## Mapping onto the contract

| Contract need | Accessibility source | Gap |
| --- | --- | --- |
| What the pointer is on | Role and accessible name of the element under it | Names are free text, not ontology IDs |
| Kind of thing | `aria-roledescription` on graphics roles | Free text; match it to ontology terms |
| Where it sits | Names of the labelled containers above it | None for SVG and DOM views |
| Which data item | Nothing in ARIA | `data-glossy-item` and `data-glossy-uri` attributes |
| Voice commands (level 3) | Named interactive elements, as voice control uses them | Execution still belongs to the page |
| Canvas and WebGL views | One unnamed element | `hitTest` and `screenToWorld` are still required |

So the leverage is real but partial:

- **Pages built from DOM or SVG.** The tree gives level 0 grounding to named elements with no other work, and two data attributes bring them to item level.
- **Voice commands.** These get a ready target list.
- **Image viewers.** Viewers that draw into a canvas, as most do, gain nothing for the image itself; they gain only for their toolbars and overlays.

## What ships now (Phase 2 addendum)

`clients/js/a11y.js` has the following parts:

- `role`, `accessibleName`, `accessibleDescription`: a subset of accname 1.2 that runs in the page. It covers aria-labelledby, aria-label, alt, `<label>`, SVG `<title>` and `<desc>`, title, and name-from-content. A page script cannot read the browser's computed tree. For the full algorithm, pass `computeName` from the `dom-accessibility-api` package.
- `describe(el)`: walks up to the nearest meaningful element. It returns `{item, uri, role, name, description, roledescription, context}`.
- `describeAt(root)` and `domHitTest(root)`: plug into `EventLogger`. Its new `describe` option adds the target record to each click.
- `targets(root)`: every named, meaningful element. This is the list a voice-control tool would offer.

`toys/a11y-probe` shows a labelled SVG petiole section next to the same picture drawn in a canvas. Hover either one to see what GLOSSY can read. A switch strips the ARIA from the SVG.

## Routes worth taking next

1. **Accessible names as a grounding cross-check (Phase 3).** Run `glossy ontology match` over the target's name and roledescription. If the expert says "phloem" while resting on an element whose roledescription is phloem, that is agreement and costs nothing. A disagreement is a flag for review.
2. **Voice commands from the target list (Phase 7, level 3).** "Click Save labels" or "zoom in" resolve against `targets()` the way voice control does, so a page with good names gets commands without writing an `execute` table.
3. **Level 0 for pages GLOSSY cannot change.** A browser extension can read the browser's own computed tree through the DevTools protocol (`Accessibility.getFullAXTree`, available to extensions with the debugger permission) instead of the JS subset. That gives exact names for any page, including ones built with frameworks.
4. **Canvas viewers.** The ARIA route for a canvas is fallback DOM: labelled elements kept in step with what is drawn. Few viewers do this. Asking a partner to expose its annotation overlays as labelled SVG is a smaller request, and it makes the viewer more accessible at the same time.

## Why partners might accept this

Work spent meeting the GLOSSY contract this way also improves the application's accessibility (Section 508, WCAG 2.5.3 "Label in Name"), which facilities must already meet. That turns a GLOSSY integration request into something the partner already has a reason to do.
