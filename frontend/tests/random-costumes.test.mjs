import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRandomDresser } from "../display/random-costumes.js";
import { createCostumePicker } from "../display/costumes.js";

const read = (f) => JSON.parse(readFileSync(new URL(f, import.meta.url)));

test("everyone gets a different costume while there are enough, then they repeat evenly", () => {
  const d = createRandomDresser({ names: ["a", "b", "c"] });
  d.start();
  for (let i = 0; i < 50; i++) {
    assert.equal(new Set(d.assign([1, 2, 3], new Map()).values()).size, 3);
    const six = [...d.assign([1, 2, 3, 4, 5, 6], new Map()).values()].sort();
    assert.deepEqual(six, ["a", "a", "b", "b", "c", "c"]);
  }
});

test("newcomers avoid what others wear; people with a costume keep it", () => {
  const d = createRandomDresser({ names: ["a", "b"] });
  d.start();
  assert.deepEqual([...d.assign([1, 2], new Map([[1, "a"]]))], [[2, "b"]]);
  // Someone who left does not block their costume for the people in view.
  assert.equal(d.assign([1, 2], new Map([[1, "a"], [9, "b"]])).get(2), "b");
});

test("off, or costumes still loading: nobody is dressed", () => {
  const d = createRandomDresser({ names: ["a"] });
  assert.equal(d.assign([1], new Map()).size, 0);
  d.start();
  assert.equal(d.assign([1], new Map(), null).size, 0);
  assert.equal(d.assign([1], new Map()).size, 1);
});

test("a costume that failed to load is never given out", () => {
  const d = createRandomDresser({ names: ["a", "b", "c"] });
  d.start();
  assert.deepEqual([...d.assign([1, 2], new Map(), new Set(["a", "c"])).values()].sort(), ["a", "c"]);
});

test("the party's random costumes are 12 that exist", () => {
  const { random_costumes: r } = read("../display/show/party.json"), { effects } = read("../effects/index.json");
  assert.equal(new Set(r).size, 12);
  for (const n of r) assert.ok(effects.includes(n), n);
});

test("the picker starts random and R asks for new ones; a slow earlier pick cannot undo it", async () => {
  const log = [];
  const releases = [];
  const p = createCostumePicker({ names: ["a", "b"], load: (n) => new Promise((r) => releases.push(() => r({ name: n }))),
    onChange: (e) => log.push(e && e.name), onRandom: () => log.push("random") });
  assert.deepEqual(log, ["random"]);
  p.handleKey("1"); p.handleKey("r");
  releases.forEach((f) => f());
  await new Promise((r) => setTimeout(r, 0));
  assert.deepEqual(log, ["random", "random"]);
});
