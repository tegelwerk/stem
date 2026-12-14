// The browser-client surface partner applications rely on (contract v0).
// Each conformance/<app>-surface.json lists the exports, methods and
// properties an application uses; removing or renaming any of them fails here.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, readdirSync } from "node:fs";

const dir = new URL("../../../conformance/", import.meta.url);
const surfaces = readdirSync(dir).filter((f) => f.endsWith("-surface.json"));

for (const file of surfaces) {
  const spec = JSON.parse(readFileSync(new URL(file, dir)));
  for (const [mod, names] of Object.entries(spec.modules)) {
    test(`${file}: ${mod}`, async () => {
      const m = await import(new URL(`../${mod}`, import.meta.url));
      for (const [name, want] of Object.entries(names)) {
        assert.equal(typeof m[name], "function", `${mod} no longer exports ${name}`);
        for (const meth of want.methods || []) {
          assert.equal(typeof m[name].prototype[meth], "function", `${mod}: ${name}.${meth} is gone`);
        }
        if (want.build) {
          const obj = new m[name]();
          for (const p of want.properties || []) assert.ok(p in obj, `${mod}: ${name} instances lack ${p}`);
        }
      }
    });
  }
}

test("at least one application surface is guarded", () => assert.ok(surfaces.length >= 1));
