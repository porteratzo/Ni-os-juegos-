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

test("no duplicate costumes; keys 1-9 reach the first nine, arrows and the floor picker the rest", () => {
  assert.ok(index.length >= 4);
  assert.equal(new Set(index).size, index.length);
});

test("the 12 party slots come first: floor page 1 = pups, page 2 = heroes (D20, D27)", () => {
  assert.deepEqual(index.slice(0, 12), ["celeste", "coral", "nube", "canela", "lila", "pecas",
    "saltarin", "robotin", "capitan-sol", "gigante-roca", "guerrero-trueno", "jaguar"]);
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

test("private art replaces only the files that exist in assets/private (D12)", async () => {
  const { artUrl } = await import("../shared/effects.js");
  assert.equal(artUrl("celeste", "ears.png", ["ears.png"]), "/private-art/celeste/ears.png");
  assert.equal(artUrl("celeste", "nose.png", ["ears.png"]), "/static/effects/celeste/nose.png");
});

test("a private manifest.json replaces the costume layout (so private art can add hands and feet)", async () => {
  const { manifestUrl } = await import("../shared/effects.js");
  assert.equal(manifestUrl("celeste", ["manifest.json", "paw.png"]), "/private-art/celeste/manifest.json");
  assert.equal(manifestUrl("celeste", ["ears.png"]), "/static/effects/celeste/manifest.json");
});

test("imported costumes come right after the party costumes; number keys and order of the rest stay (D35)", async () => {
  const { withPack } = await import("../shared/effects.js");
  const pack = { costumes: [{ id: "dragon", name: "Dragón" }, { id: "a", name: "clash" }] };
  assert.deepEqual(withPack(["a", "b", "mago"], ["a", "b"], pack), ["a", "b", "dragon", "mago"]);
  assert.deepEqual(withPack(["a", "b", "mago"], ["a", "b"], { costumes: [] }), ["a", "b", "mago"]);
});
