import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { parseAnyItem, spanItem, figureItem, boxItem } from "../items.js";
import { parseItem } from "../text.js";

const { cases } = JSON.parse(readFileSync(new URL("../../../schemas/v0/examples/items.json", import.meta.url)));

test("every shared example parses as listed", () => {
  for (const c of cases) assert.deepEqual(parseAnyItem(c.item), c.parsed, String(c.item));
});

test("builders round-trip through the parser", () => {
  assert.deepEqual(parseAnyItem(spanItem(3, 9, "p2")), { kind: "text", surface: "p2", start: 3, end: 9 });
  assert.deepEqual(parseAnyItem(figureItem(4, "fig:2")), { kind: "figure", page: 4, figure: "fig:2" });
  assert.equal(boxItem(3, [72, 96.5, 200.004, 80.129]), "p3/box:72,96.5,200,80.13");
  assert.deepEqual(parseAnyItem(boxItem(3, [72, 96.5, 200, 80])).rect, [72, 96.5, 200, 80]);
});

test("text.js parseItem and items.js agree on text spans", () => {
  for (const c of cases.filter((x) => x.parsed?.kind === "text")) {
    const { kind, ...rest } = c.parsed;
    assert.deepEqual(parseItem(c.item), rest);
  }
});
