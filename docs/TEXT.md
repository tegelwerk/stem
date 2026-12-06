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

## PDFs

`toys/pdf-annotate` renders a PDF with pdf.js 6.5 (loaded from jsDelivr). Each page gets a canvas with pdf.js's text layer on top. The text layer holds transparent, positioned text that the browser can select and that caret lookups can hit. Each page's text layer is its own `TextSurface`, and `SurfaceSet` routes pointer hits and links to the page under the pointer.

- **Items** carry the page: `p3/t:120-151`.
- **Run joining.** pdf.js puts each text run in its own span with `<br>` at line ends, often with no space between runs. With `separateElements`, runs are joined with a space and line ends become newlines, so words and sentences come out right.
- **Export.** Each selector is a refinement of a page fragment, `FragmentSelector` with `page=N` (RFC 3778, the PDF fragment syntax), refined by the position and quote selectors.
- **Sample document.** `scripts/make_sample_pdf.py` writes `sample.pdf`, two pages of petiole notes. The toy also opens any local PDF or URL.

Limits:

- **Paragraphs.** PDFs carry no paragraph marks, so "this paragraph" widens to the whole page; sentences work.
- **Scanned PDFs.** These have no text layer and need OCR first. The toy reports zero words when that is the case.
- **Hyphenation.** A word hyphenated across a line ("paren-" / "chyma") stays two words.

## Figures in a PDF

`clients/js/pdffigures.js` finds figures from pdf.js's operator list. It follows the current transform through save, restore and transform operators. An embedded image is painted into the unit square under that transform; an embedded PDF or EPS (how pdflatex places vector figures) is a form XObject with its own bounding box. Each one's box on the page comes out of that.

- **Filtering.** Boxes under 0.4 % or over 85 % of the page are dropped (bullets, logos, backgrounds). Overlapping boxes are merged.
- **Numbering.** The caption that starts a line with "Figure N" or "Fig. N", just below the box (or just above it), gives the number. The item is `p2/fig:2`, or `p2/fig@0` without a caption.
- **Pointing.** Resting the pointer on a figure or clicking it links to the figure. Words win where text and a figure overlap (labels inside a plot).
- **Boxes.** Shift-drag draws a box, logged as a `box` event with item `p2/box:x,y,w,h` (PDF points from the top left) and the figure it falls in. A box is how to say "this peak" or "this region" inside a figure.
- **Missing figures.** Figures drawn straight into the page content (TikZ, some plotting backends) are not found. Boxing them by hand still works.

Against real pdf.js and the sample paper, detection finds both figures with their numbers: the PNG on page 1 and the vector PDF on page 2. Run that test with `GLOSSY_PDFJS=<pdfjs-dist>/legacy/build/pdf.mjs node --test clients/js/test/`.

## Clauses

One utterance often holds several remarks. The server splits each transcript into clauses (`glossy.clauses`) and stores them with the links:

- A sentence end closes a clause.
- A connector ("and", "also", "then", "but", ...) or a comma opens a new clause, when a deictic follows within two words and the clause so far already says something about its own deictic. "this is phloem and this is xylem" splits; "this and this are phloem" does not.
- A clause with no deictic of its own ("Cut it in half.") joins its neighbour.

The PDF toy exports one Web Annotation per clause. The body is the clause, and the targets are all the links in that clause: text spans, figures and boxes. The whole utterance travels along as `glossy:utterance`.

## Not done yet

- **The text toy** still exports one annotation per link; only the PDF toy uses clauses.
- **Ontology over the span.** Matching ontology terms against both the spoken words and the selected text (Phase 3) would give "this is a phloem term" style labels, like named-entity training data.
- **Long documents.** These need the surface indexed per section, so offsets stay stable when other sections change.
- **Paragraph detection in PDFs** from line spacing.
