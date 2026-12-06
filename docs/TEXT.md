# Annotating text

GLOSSY grounds speech to text on a page the same way it grounds speech to image items. The target is a span of characters rather than a segment, so an expert can talk through a paper, protocol, logbook or report while pointing at it.

## How a span becomes an item

`clients/js/text.js` indexes the text of a page element (`TextSurface`). Block elements are separated by a blank line, so sentence and paragraph boundaries survive. Each span is an item written `t:<start>-<end>`, in characters of that text. There are three ways to point at a span:

- **Resting** the pointer on a word. `wordAt` uses the browser's caret position from a point, falling back to `caretRangeFromPoint`. It then checks that the point really lies on the word, because caret lookups snap to the nearest character even in margins.
- **Clicking** a word.
- **Selecting** a passage. Selections are snapped out to whole words and logged as `select` events.

The server needed no change. `select` was already an explicit event type, and the rest detection works on any item ID. Links from selections now carry `event_type: "select"`.

## Units

A unit noun right after the deictic widens the span: "this sentence", "this paragraph", "these words". `linkTarget` applies the widening when the link is turned into an annotation, so the stored link keeps what the pointer actually touched.

## Export

Each link becomes a W3C Web Annotation target with two selectors:

- `TextPositionSelector {start, end}`: exact, but it breaks if the text changes.
- `TextQuoteSelector {exact, prefix, suffix}`: re-anchors after edits. `anchor()` finds every occurrence of the exact text and keeps the one whose prefix and suffix still match best.

The body is the transcript. The page or document URI is the target source, taken from `data-glossy-uri` on the element when it is set.

## Toy

`toys/text-annotate` has three paragraphs of petiole anatomy and works with the microphone or mock speech. Hovering shows which word GLOSSY would ground to. When the server's links come back, they are highlighted in place: blue for spans, violet for widened sentences or paragraphs. The page also shows the Web Annotation JSON of the last utterance.

## Not done yet

- **PDFs.** pdf.js renders a text layer of positioned spans, so `TextSurface` should work on it, keyed by page. This is untested.
- **Ontology over the span.** Matching ontology terms against both the spoken words and the selected text (Phase 3) would give "this is a phloem term" style labels, like named-entity training data.
- **Long documents.** These need the surface indexed per section, so offsets stay stable when other sections change.
