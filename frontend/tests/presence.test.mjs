// Run: node --test frontend/tests/presence.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createPresence } from "../shared/presence.js";
import { K } from "../shared/keypoints.js";

function kid(id, { n = 17, face = 0.9, ears = 0.9 } = {}) {
  const kp = Array.from({ length: 17 }, (_, i) => ({ x: 0.5, y: i / 20, c: i < n ? 0.9 : 0 }));
  kp[K.LEFT_SHOULDER].c = kp[K.RIGHT_SHOULDER].c = 0.9;
  kp[K.NOSE].c = kp[K.LEFT_EYE].c = kp[K.RIGHT_EYE].c = face;
  kp[K.LEFT_EAR].c = kp[K.RIGHT_EAR].c = ears;
  return { id, keypoints: kp };
}
const dt = 1 / 30;

test("a kid who blinks in for one frame at the edge never gets a costume", () => {
  const pr = createPresence();
  assert.equal(pr.update([kid(1)], 0).length, 0);
  assert.equal(pr.update([], dt).length, 0);
  assert.equal(pr.update([kid(1)], 2 * dt).length, 0);
  assert.equal(pr.update([], 3 * dt).length, 0);
});

test("costume appears after 3 frames in a row, fading in", () => {
  const pr = createPresence();
  pr.update([kid(1)], 0); pr.update([kid(1)], dt);
  const [p] = pr.update([kid(1)], 2 * dt);
  assert.equal(p.id, 1);
  assert.ok(p.alpha < 0.5);
  const [q] = pr.update([kid(1)], 2 * dt + 0.2);
  assert.equal(q.alpha, 1);
});

test("a short dropout keeps the costume on the last pose, a long one fades it out", () => {
  const pr = createPresence();
  for (let i = 0; i < 10; i++) pr.update([kid(1)], i * dt);
  const t0 = 9 * dt;
  assert.equal(pr.update([], t0 + 0.1)[0].alpha, 1); // missed a few frames: no blink
  assert.equal(pr.update([kid(1)], t0 + 0.13)[0].alpha, 1); // back again
  assert.ok(pr.update([], t0 + 0.13 + 0.35)[0].alpha < 1); // fading
  assert.equal(pr.update([], t0 + 0.13 + 0.6).length, 0); // gone
});

test("someone barely seen (no shoulders or few points) is not dressed", () => {
  const pr = createPresence();
  const few = kid(2); few.keypoints.forEach((k, i) => (k.c = [K.LEFT_SHOULDER, K.RIGHT_SHOULDER, K.NOSE, K.LEFT_EYE].includes(i) ? 0.9 : 0));
  for (let i = 0; i < 5; i++) assert.equal(pr.update([few], i * dt).length, 0);
  const noShoulders = kid(3); noShoulders.keypoints[K.LEFT_SHOULDER].c = 0;
  for (let i = 0; i < 5; i++) assert.equal(pr.update([noShoulders], i * dt).length, 0);
});

test("facing away switches with hysteresis, so the head art does not flicker", () => {
  const pr = createPresence();
  const run = (face, i) => pr.update([kid(1, { face })], i * dt)[0];
  for (let i = 0; i < 3; i++) run(0.9, i);
  assert.equal(run(0.9, 3).away, false);
  assert.equal(run(0.1, 4).away, true); // turned round: face points gone, ears seen
  assert.equal(run(0.3, 5).away, true); // in between: stays as it was
  assert.equal(run(0.5, 6).away, false);
  assert.equal(run(0.3, 7).away, false);
});
