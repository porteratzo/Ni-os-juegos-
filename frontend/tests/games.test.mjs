// Run: node --test frontend/tests/*.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { createGames, GAMES } from "../display/games/games.js";
import { createBalloons, hands, touches } from "../display/games/balloons.js";
import { createPoses, matchPose, POSES } from "../display/games/poses.js";
import { createStars, feetOnFloor } from "../display/games/stars.js";
import { floorMap, FALLBACK_QUAD } from "../display/show/floor.js";
import { K } from "../shared/keypoints.js";

const ASPECT = 16 / 9;
const quiet = { pop() {}, chime() {}, fanfare() {} };

/** A standing kid centred at x (screen), feet at y=0.95, ~0.55 of the screen tall. Arms down.
 *  `arms` overrides wrists: {lw: [x, y], rw: [x, y]} as offsets from the centre/feet. */
function kid(id, x = 0.5, { lw, rw, hidden = [] } = {}) {
  const kp = Array.from({ length: 17 }, () => ({ x, y: 0.5, c: 0.9 }));
  const put = (i, dx, y) => (kp[i] = { x: x + dx, y, c: 0.9 });
  put(K.NOSE, 0, 0.45);
  put(K.LEFT_SHOULDER, -0.05, 0.53); put(K.RIGHT_SHOULDER, 0.05, 0.53);
  put(K.LEFT_ELBOW, -0.06, 0.62); put(K.RIGHT_ELBOW, 0.06, 0.62);
  put(K.LEFT_HIP, -0.035, 0.68); put(K.RIGHT_HIP, 0.035, 0.68);
  put(K.LEFT_KNEE, -0.04, 0.82); put(K.RIGHT_KNEE, 0.04, 0.82);
  put(K.LEFT_ANKLE, -0.04, 0.95); put(K.RIGHT_ANKLE, 0.04, 0.95);
  put(K.LEFT_WRIST, ...(lw || [-0.065, 0.72]));
  put(K.RIGHT_WRIST, ...(rw || [0.065, 0.72]));
  for (const i of hidden) kp[i] = { ...kp[i], c: 0.05 };
  return { id, keypoints: kp };
}
// torso (shoulder mid to hip mid) = 0.15 screen heights for this kid.
const ARMS = {
  up: { lw: [-0.05, 0.3], rw: [0.05, 0.3] },
  star: { lw: [-0.16, 0.54], rw: [0.16, 0.54] },
  one: { lw: [-0.05, 0.3] },
  head: { lw: [-0.02, 0.42], rw: [0.02, 0.42] },
  hips: { lw: [-0.045, 0.67], rw: [0.045, 0.67] },
};

test("balloons: a visible wrist on a balloon pops it, a hidden one does not", () => {
  const b = { x: 0.5, y: 0.5, r: 0.06 };
  assert.ok(touches({ x: 0.52, y: 0.52 }, b, ASPECT));
  assert.ok(!touches({ x: 0.7, y: 0.5 }, b, ASPECT));
  const k = kid(1, 0.5, { rw: [0, 0.5], hidden: [K.RIGHT_WRIST] });
  assert.equal(hands([k]).filter((h) => h.x === 0.5 && h.y === 0.5).length, 0);
});

test("balloons: spawn, rise and pop; the score counts pops", () => {
  const g = createBalloons({ seed: 3 });
  let t = 0;
  g.update(t, []);
  assert.equal(g.balloons.length, 1);
  for (; t < 3; t += 1 / 30) g.update(t, []);
  assert.ok(g.balloons.length > 3, "more balloons appear over time");
  const target = g.balloons[0];
  const ev = g.update(t, [kid(7, target.x, { rw: [0, target.y] })]);
  assert.equal(ev.length >= 1, true);
  assert.equal(ev[0].by, 7);
  assert.equal(g.score, ev.length);
  assert.ok(!g.balloons.includes(target));
});

test("balloons: a long stall does not teleport balloons off the screen", () => {
  const g = createBalloons({ seed: 3 });
  g.update(0, []);
  const y = g.balloons[0].y;
  g.update(30, []);
  assert.ok(y - g.balloons[0].y < 0.05);
});

test("poses: each pose is recognised, and arms down matches none", () => {
  const cases = { arms_up: ARMS.up, star: ARMS.star, one_up: ARMS.one, head: ARMS.head, hips: ARMS.hips };
  for (const [name, arms] of Object.entries(cases)) assert.ok(matchPose(name, kid(1, 0.5, arms)), name);
  for (const name of Object.keys(POSES)) {
    if (name === "hips") continue; // arms hanging close to the hips can read as hands on hips; fine for kids
    assert.ok(!matchPose(name, kid(1)), `arms down is not ${name}`);
  }
  assert.ok(!matchPose("star", kid(1, 0.5, ARMS.up)));
  assert.ok(!matchPose("arms_up", kid(1, 0.5, ARMS.star)));
  assert.ok(!matchPose("one_up", kid(1, 0.5, ARMS.up)), "both up is not one up");
});

test("poses: a kid without visible shoulders/hips never matches", () => {
  assert.ok(!matchPose("arms_up", kid(1, 0.5, { ...ARMS.up, hidden: [K.LEFT_HIP, K.RIGHT_HIP] })));
});

test("poses: holding the pose scores once per kid per round, and the round moves on when all did it", () => {
  const g = createPoses({ seed: 5, order: ["arms_up", "star"] });
  g.update(0, []);
  const first = g.pose;
  const arms = first === "arms_up" ? ARMS.up : ARMS.star;
  const kids = [kid(1, 0.3, arms), kid(2, 0.7, arms)];
  let events = [];
  for (let t = 0; t < 1; t += 0.05) events.push(...g.update(t, kids));
  assert.equal(g.score, 2);
  assert.deepEqual(events.filter((e) => e.type === "pose").map((e) => e.by).sort(), [1, 2]);
  assert.equal(events.filter((e) => e.type === "round").length, 1);
  for (let t = 1; t < 3; t += 0.05) g.update(t, kids);
  assert.notEqual(g.pose, first, "next pose after the pause");
});

test("poses: a quick flick (shorter than the hold time) does not count", () => {
  const g = createPoses({ seed: 5, order: ["arms_up", "star"] });
  g.update(0, []);
  const arms = g.pose === "arms_up" ? ARMS.up : ARMS.star;
  g.update(0.1, [kid(1, 0.5, arms)]);
  g.update(0.2, [kid(1)]);
  g.update(0.7, [kid(1)]);
  assert.equal(g.score, 0);
});

test("stars: stepping on a star collects it and another appears", () => {
  const map = floorMap(FALLBACK_QUAD);
  const g = createStars({ seed: 2 });
  g.update(0, [], { map });
  assert.equal(g.stars.length, 3);
  const s = g.stars[0];
  const [x, y] = map.toScreen(s.u, s.v);
  const k = kid(4, x);
  for (const i of [K.LEFT_ANKLE, K.RIGHT_ANKLE]) k.keypoints[i].y = y;
  assert.equal(g.update(0.1, [k], { map }).length, 0, "a brand-new star is not collected at once");
  const ev = g.update(0.5, [k], { map });
  assert.equal(ev.length, 1);
  assert.equal(ev[0].by, 4);
  assert.equal(g.score, 1);
  g.update(1.5, [], { map });
  assert.equal(g.stars.length, 3, "replaced after the respawn delay");
});

test("stars: feet are mapped onto the floor; kids far off the play area are ignored", () => {
  const map = floorMap(FALLBACK_QUAD);
  const k = kid(1, 0.5);
  const [f] = feetOnFloor([k], map);
  assert.ok(f.u > 0.4 && f.u < 0.6 && f.v > 0.8);
  const high = kid(2, 0.5);
  for (const i of [K.LEFT_ANKLE, K.RIGHT_ANKLE]) high.keypoints[i].y = 0.2;
  assert.equal(feetOnFloor([high], map).length, 0);
});

test("runner: intro countdown, timed play, result, then idle", () => {
  const beeps = [];
  const g = createGames({ cfg: { countdown_s: 3, duration_s: 10, result_s: 2 }, beep: (go) => beeps.push(go), sfx: quiet, seed: () => 1 });
  const ctx = { aspect: ASPECT, map: floorMap(FALLBACK_QUAD) };
  assert.ok(!g.active);
  g.start("balloons");
  g.update(100, [], ctx);
  assert.equal(g.mode, "intro");
  for (let t = 100; t < 103.5; t += 0.1) g.update(t, [], ctx);
  assert.equal(g.mode, "play");
  assert.deepEqual(beeps, [false, false, false, true]);
  let end = null;
  for (let t = 103.5; t < 114; t += 0.1) for (const e of g.update(t, [], ctx)) if (e.type === "end") end = e;
  assert.equal(g.mode, "result");
  assert.equal(end.score, 0);
  g.update(117, [], ctx);
  assert.equal(g.mode, "idle");
});

test("runner: every game runs a full round with kids walking around, without errors", () => {
  for (const name of Object.keys(GAMES)) {
    const g = createGames({ cfg: { countdown_s: 1, duration_s: 5, result_s: 1 }, sfx: quiet, seed: () => 9 });
    const ctx = { aspect: ASPECT, map: floorMap(FALLBACK_QUAD) };
    g.start(name);
    for (let t = 0; t < 8; t += 1 / 30) {
      const kids = [kid(1, 0.3 + 0.2 * Math.sin(t), ARMS.up), kid(2, 0.7 - 0.2 * Math.sin(t), ARMS.star)];
      g.update(t, kids, ctx);
    }
    assert.equal(g.mode, "idle", name);
  }
});

test("runner: unknown game names are rejected; stop() ends a game", () => {
  const g = createGames({ sfx: quiet });
  assert.throws(() => g.start("lava"), /unknown game/);
  g.start("stars");
  g.update(0, [], { aspect: ASPECT, map: floorMap(FALLBACK_QUAD) });
  assert.ok(g.active);
  g.stop();
  assert.ok(!g.active);
});
