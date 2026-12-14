// Compile-only check of the type declarations (tsc --noEmit, see CI): uses the
// clients the way a partner application does (modelled on proef's voice.ts and
// PdfPane.tsx). Not run.
import { ClockSync } from "../clock.js";
import { PushToTalk, type Clip } from "../recorder.js";
import { Uploader, MemoryStorage } from "../uploader.js";
import { ResultStream } from "../stream.js";
import { EventLogger } from "../events.js";
import { mockMicrophone } from "../mock.js";
import { SurfaceSet, TextSurface, parseItem } from "../text.js";
import { findFigures, figureAt, type Figure } from "../pdffigures.js";
import { parseAnyItem, boxItem, figureItem, spanItem } from "../items.js";

export async function session(base: string, token: string, sessionId: string, host: HTMLElement): Promise<void> {
  const common = { baseUrl: base, sessionId, token };
  const clock = new ClockSync({ ...common, intervalMs: 60000 });
  await clock.measure();
  clock.start();
  const logger = new EventLogger({ clientId: "pointer", clock, ...common }).start();
  const uploader = new Uploader({ ...common, clientId: "microphone", clock, storage: new MemoryStorage(), minBackoffMs: 300 });
  const stream = new ResultStream(common).connect();
  stream.on((m) => {
    if (m.type === "transcript") console.log(m.utterance.utterance_id, m.transcript.text);
    if (m.type === "links") console.log(m.utterance_id, m.links.links, m.links.clauses);
  });
  const ptt = new PushToTalk({ key: "Alt", keepStream: true, blurOnPress: false });
  const mock = mockMicrophone("this is phloem");
  ptt.stream = mock.stream;
  ptt.on("start", () => undefined);
  ptt.on("error", (e) => console.log(e.name));
  ptt.on("clip", (clip: Clip) => {
    const t1 = logger.now();
    void uploader.add(clip, logger.window(t1 - 1500, t1 + 600));
  });
  const unbind: (() => void)[] = [ptt.bindKey(window, () => ({})), ptt.bindButton(host, () => ({}))];
  const set = new SurfaceSet(host);
  set.add(new TextSurface(host, { id: "p1", page: 1, source: "paper.pdf", separateElements: true }));
  logger.hitTest = (x, y) => set.wordAt(x, y)?.item ?? null;
  unbind.push(logger.bind(host), set.bindSelection(logger));
  const span = parseItem("p1/t:0-4");
  if (span) set.surfaces.get(span.surface as string)?.rangeFor(span.start, span.end);
  const figures: Figure[] = findFigures({ fnArray: [], argsArray: [] }, {}, [0, 0, 612, 792], []);
  const hit = figureAt(figures, 10, 10);
  logger.log("box", { item: boxItem(1, [1, 2, 3, 4]), page: 1, figure: hit?.figure.id ?? null });
  const p = parseAnyItem(figureItem(2, "fig:1"));
  if (p?.kind === "figure") console.log(p.page, spanItem(0, 4));
  unbind.forEach((f) => f());
  clock.stop();
  stream.close();
}

// A map and its spectrum (a viewer such as the spectral-cube toy).
import { LinearView, declareLayer, toWorld, type Layer } from "../view.js";
import { rangeItem, regionItem, jointItem, pixelItem } from "../items.js";

export async function viewer(base: string, token: string, sessionId: string): Promise<void> {
  const cube: Layer = {
    layer_id: "cube", kind: "spectral_cube", shape: [64, 96, 256],
    axes: [{ name: "y", scale: 2 }, { name: "x", scale: 2 }, { name: "channel", type: "spectral" }],
    spectral: { axis: "channel", coefficients: [0, 0.04], unit: "keV" },
  };
  await declareLayer({ baseUrl: base, sessionId, token }, cube);
  const map = new LinearView({ view: "map", layer: cube, axes: ["x", "y"], scale: [4, 4], viewGroup: "g" });
  const spec = new LinearView({ view: "spec", layer: cube, axes: ["channel"] }).fit(0, 0, 256, 512);
  const logger = new EventLogger({ locate: (x, y) => map.locus(x, y), hitTest: (x, y) => map.pixelItem(x, y) ?? pixelItem("cube", [0, 0]) });
  logger.log("view", { ...map.state() });
  map.zoomAt(2, 100, 100);
  logger.log("view", { ...map.state() });
  const [lo, hi] = [toWorld(cube, "channel", 150), toWorld(cube, "channel", 160)];
  logger.log("range", { layer: "cube", axis: "channel", from: lo, to: hi, view: spec.view, item: rangeItem("cube", lo, hi) });
  logger.log("roi", { roi_id: "r1", layer: "cube", shape: "box", points: [[1, 2], [5, 6]], item: regionItem("cube", "r1") });
  logger.log("joint", { layer: "cube", roi_id: "r1", from: lo, to: hi, item: jointItem("cube", "r1", lo, hi) });
}
