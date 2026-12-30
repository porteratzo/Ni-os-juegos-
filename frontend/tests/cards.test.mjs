import test from "node:test";
import assert from "node:assert/strict";
import { WHEN } from "../display/keymap.js";
import { cardAllowed, createCardTrigger } from "../display/cards.js";

const at = (tag, name, s = 0.05) => ({ tag, name, corners: [[0.5, 0.5], [0.5 + s, 0.5], [0.5 + s, 0.5 + s], [0.5, 0.5 + s]] });
const photo = at(31, "photo"), pick = at(30, "pick");

function rig(allowed = () => true) {
  const fired = [];
  const trig = createCardTrigger({ onFire: (n) => fired.push(n), allowed });
  let t = 0, last;
  const run = (seconds, cards) => { for (let i = 0; i < Math.round(seconds * 30); i++) last = trig.update((t += 1 / 30), cards); return last; };
  return { fired, run, skip: (s) => (t += s) };
}

test("fires once after 1 second, with the ring filling", () => {
  const { fired, run } = rig();
  const half = run(0.5, [photo]);
  assert.ok(half.progress > 0.4 && half.progress < 0.6);
  assert.deepEqual(fired, []);
  run(0.6, [photo]);
  assert.deepEqual(fired, ["photo"]);
  run(10, [photo]); // left in view: nothing more
  assert.deepEqual(fired, ["photo"]);
});

test("works again only after it left the picture; a short hold does nothing", () => {
  const { fired, run } = rig();
  run(1.1, [photo]); run(0.3, []); run(2, [photo]); // 0.3 s is a flicker, not leaving
  assert.deepEqual(fired, ["photo"]);
  run(0.7, []); run(0.8, [photo]); run(0.1, []); run(0.8, [photo]); // two short holds do not add up
  assert.deepEqual(fired, ["photo"]);
  run(0.4, [photo]);
  assert.deepEqual(fired, ["photo", "photo"]);
});

test("another card works while the first is still in view; the closest card wins", () => {
  const { fired, run } = rig();
  run(1.1, [photo]);
  run(1.1, [photo, pick]);
  assert.deepEqual(fired, ["photo", "pick"]);
  const two = rig();
  two.run(1.1, [at(31, "photo", 0.03), at(30, "pick", 0.09)]);
  assert.deepEqual(two.fired, ["pick"]);
});

test("a card left in view during a game does not start when the game ends", () => {
  let ok = false;
  const { fired, run } = rig(() => ok);
  assert.equal(run(0.5, [photo]).blocked, true);
  run(5, [photo]);
  ok = true;
  run(5, [photo]);
  assert.deepEqual(fired, []);
  run(0.7, []); run(1.1, [photo]);
  assert.deepEqual(fired, ["photo"]);
});

test("a stalled video does not count as holding", () => {
  const { fired, run, skip } = rig();
  run(0.3, [photo]); skip(3); run(0.5, [photo]);
  assert.deepEqual(fired, []);
});

test("only the stop card works during a countdown or a game", () => {
  for (const mode of ["pick", "birthday", "photo", "game"]) {
    for (const c of ["pick", "photo", "balloons", "poses", "stars", "puppies", "heroes", "cake"]) assert.equal(cardAllowed(c, mode, WHEN), false, `${c} in ${mode}`);
    assert.equal(cardAllowed("cancel", mode, WHEN), true, mode);
  }
  for (const c of ["pick", "photo", "balloons", "poses", "stars", "puppies", "heroes", "cake"]) assert.equal(cardAllowed(c, "live", WHEN), true, c);
});
