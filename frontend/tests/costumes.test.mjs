// Run: node --test frontend/tests/
import test from "node:test";
import assert from "node:assert/strict";
import { createCostumePicker } from "../display/costumes.js";

const names = ["cap", "hero", "wizard", "royal", "cat"];
function setup(opts = {}) {
  const seen = [];
  const loads = [];
  const picker = createCostumePicker({
    names,
    load: async (n) => { loads.push(n); return { name: n }; },
    onChange: (e) => seen.push(e && e.name),
    ...opts,
  });
  return { picker, seen, loads };
}
const settle = () => new Promise((r) => setTimeout(r, 0));

test("starts on the first costume, or on a valid saved one", async () => {
  let s = setup(); await s.picker.ready; assert.deepEqual(s.seen, ["cap"]);
  s = setup({ initial: "royal" }); await s.picker.ready; assert.deepEqual(s.seen, ["royal"]);
  s = setup({ initial: "gone" }); await s.picker.ready; assert.deepEqual(s.seen, ["cap"]);
});

test("number keys, arrows, space and 0", async () => {
  const { picker, seen } = setup(); await picker.ready;
  assert.equal(picker.handleKey("3"), true); await settle();
  picker.handleKey("ArrowRight"); await settle();
  picker.handleKey(" "); await settle();
  picker.handleKey("ArrowRight"); await settle(); // wraps
  picker.handleKey("ArrowLeft"); await settle();
  picker.handleKey("0"); await settle();
  picker.handleKey("PageDown"); await settle(); // from none, next = first
  assert.deepEqual(seen, ["cap", "wizard", "royal", "cat", "cap", "cat", null, "cap"]);
});

test("keys beyond the list and unrelated keys", async () => {
  const { picker, seen } = setup(); await picker.ready;
  assert.equal(picker.handleKey("9"), true); // swallowed, no change
  assert.equal(picker.handleKey("a"), false);
  await settle();
  assert.deepEqual(seen, ["cap"]);
});

test("random never repeats the current costume", async () => {
  const { picker } = setup({ random: () => 0 }); await picker.ready; // current = 0
  picker.handleKey("r"); await settle();
  assert.equal(picker.name, "hero");
});

test("each costume loads once, and all are preloaded", async () => {
  const { picker, loads } = setup(); await picker.ready; await settle();
  picker.handleKey("2"); picker.handleKey("2"); await settle();
  assert.deepEqual([...loads].sort(), [...names].sort());
});

test("a slow load does not override a newer choice", async () => {
  const seen = [];
  let releaseHero;
  const picker = createCostumePicker({
    names,
    load: (n) => (n === "hero" ? new Promise((r) => (releaseHero = () => r({ name: n }))) : Promise.resolve({ name: n })),
    onChange: (e) => seen.push(e && e.name),
  });
  await picker.ready;
  picker.handleKey("2"); picker.handleKey("3"); await settle();
  releaseHero(); await settle();
  assert.deepEqual(seen, ["cap", "wizard"]);
});
