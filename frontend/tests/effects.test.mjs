// Run: node --test frontend/tests/
// Every costume listed in effects/index.json must have a valid manifest and its image files.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync, existsSync, readdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";
import { validateManifest } from "../shared/attachments.js";

const EFFECTS = join(dirname(fileURLToPath(import.meta.url)), "..", "effects");
const index = JSON.parse(readFileSync(join(EFFECTS, "index.json"), "utf8")).effects;

test("there are 4 to 9 costumes (keys 1-9) and no duplicates", () => {
  assert.ok(index.length >= 4 && index.length <= 9);
  assert.equal(new Set(index).size, index.length);
});

test("every effect folder is listed in index.json", () => {
  const folders = readdirSync(EFFECTS, { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name);
  assert.deepEqual([...folders].sort(), [...index].sort());
});

for (const name of index) {
  test(`costume ${name}: valid manifest, files exist`, () => {
    const dir = join(EFFECTS, name);
    const m = JSON.parse(readFileSync(join(dir, "manifest.json"), "utf8"));
    assert.deepEqual(validateManifest(m), []);
    for (const a of m.attachments) assert.ok(existsSync(join(dir, a.image)), `${name}/${a.image} missing`);
    if (m.thumbnail) assert.ok(existsSync(join(dir, m.thumbnail)), `${name}/${m.thumbnail} missing`);
  });
}
