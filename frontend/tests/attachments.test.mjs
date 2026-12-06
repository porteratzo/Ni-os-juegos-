// Run: node --test frontend/tests/attachments.test.mjs
import test from "node:test";
import assert from "node:assert/strict";
import { placeAttachment } from "../shared/attachments.js";
import { K } from "../shared/keypoints.js";

const att = { anchor: "head", width_per_head: 2.4, offset_x: 0, offset_y: -0.35, rotate_with: "shoulders" };
const W = 1280, H = 720;
const blank = () => Array.from({ length: 17 }, () => ({ x: 0, y: 0, c: 0 }));
function person({ mirror = false } = {}) {
  const kp = blank(); const fx = (x) => (mirror ? 1 - x : x);
  const set = (i, x, y) => (kp[i] = { x: fx(x), y, c: 0.9 });
  set(K.NOSE, 0.5, 0.2); set(K.LEFT_EAR, 0.47, 0.2); set(K.RIGHT_EAR, 0.53, 0.2);
  set(K.LEFT_SHOULDER, 0.4, 0.4); set(K.RIGHT_SHOULDER, 0.6, 0.4);
  return { keypoints: kp };
}

test("places cap above the head, sized from the body (head = half the shoulder width)", () => {
  const r = placeAttachment(person(), att, W, H);
  assert.ok(Math.abs(r.width - 2.4 * 0.1 * W) < 1);
  assert.ok(r.y < 0.2 * H);
  assert.ok(Math.abs(r.angle) < 1e-6);
});

test("mirrored view does not flip the cap upside down", () => {
  const r = placeAttachment(person({ mirror: true }), att, W, H);
  assert.ok(Math.abs(r.angle) < 0.01, `angle was ${r.angle}`);
});

test("tilted shoulders rotate the cap", () => {
  const p = person(); p.keypoints[K.RIGHT_SHOULDER].y = 0.45;
  assert.ok(placeAttachment(p, att, W, H).angle > 0.1);
});

test("missing keypoints degrade to null instead of throwing", () => {
  assert.equal(placeAttachment({ keypoints: blank() }, att, W, H), null);
  const p = person(); p.keypoints[K.NOSE].c = 0; p.keypoints[K.LEFT_EYE].c = 0; p.keypoints[K.RIGHT_EYE].c = 0;
  assert.equal(placeAttachment(p, att, W, H), null);
});

// ---- M2 anchors ----
import { alignOffsetY, validateManifest, torsoLength } from "../shared/attachments.js";

function body() {
  const p = person();
  p.keypoints[K.LEFT_EYE] = { x: 0.485, y: 0.19, c: 0.9 };
  p.keypoints[K.RIGHT_EYE] = { x: 0.515, y: 0.19, c: 0.9 };
  p.keypoints[K.LEFT_HIP] = { x: 0.45, y: 0.6, c: 0.9 };
  p.keypoints[K.RIGHT_HIP] = { x: 0.55, y: 0.6, c: 0.9 };
  return p;
}

test("old manifests keep their exact placement (width_per_head alias, bottom align)", () => {
  const r = placeAttachment(person(), att, W, H);
  assert.equal(r.align, "bottom");
  assert.equal(r.height, null);
  assert.ok(Math.abs(r.y - (0.2 * H - 0.35 * 0.1 * W * 2)) < 1e-6);
});

test("face anchor centers between the eyes and rotates with them", () => {
  const p = body(); p.keypoints[K.RIGHT_EYE].y = 0.2;
  const r = placeAttachment(p, { anchor: "face", width: 1.3, rotate_with: "eyes" }, W, H);
  assert.ok(Math.abs(r.x - 0.5 * W) < 1e-6);
  assert.ok(Math.abs(r.y - 0.195 * H) < 1e-6);
  assert.equal(r.align, "center");
  assert.ok(r.angle > 0.1);
});

test("shoulders anchor hangs from the shoulder midpoint, sized by shoulder width and torso", () => {
  const p = body();
  const r = placeAttachment(p, { anchor: "shoulders", width: 2, height_per_torso: 1.5 }, W, H);
  assert.ok(Math.abs(r.x - 0.5 * W) < 1e-6 && Math.abs(r.y - 0.4 * H) < 1e-6);
  assert.ok(Math.abs(r.width - 2 * 0.2 * W) < 1e-6);
  assert.ok(Math.abs(r.height - 1.5 * 0.2 * H) < 1e-6);
  assert.ok(Math.abs(torsoLength(p.keypoints, W, H) - 0.2 * H) < 1e-6);
  assert.equal(r.align, "top");
});

test("cape without hips in view keeps the image aspect; without shoulders it is skipped", () => {
  const p = person(); // no hips
  assert.equal(placeAttachment(p, { anchor: "shoulders", width: 2, height_per_torso: 1.5 }, W, H).height, null);
  p.keypoints[K.LEFT_SHOULDER].c = 0;
  assert.equal(placeAttachment(p, { anchor: "shoulders", width: 2 }, W, H), null);
});

test("mirrored cape does not flip upside down", () => {
  const r = placeAttachment(person({ mirror: true }), { anchor: "shoulders", width: 2, rotate_with: "shoulders" }, W, H);
  assert.ok(Math.abs(r.angle) < 0.01);
});

test("alignment offsets", () => {
  assert.equal(alignOffsetY("top", 100), 0);
  assert.equal(alignOffsetY("center", 100), -50);
  assert.equal(alignOffsetY("bottom", 100), -100);
});

test("manifest validation catches typos", () => {
  assert.deepEqual(validateManifest({ name: "x", attachments: [{ image: "a.png", anchor: "head" }] }), []);
  assert.equal(validateManifest({ name: "x", attachments: [{ image: "a.png", anchor: "hed" }] }).length, 1);
  assert.ok(validateManifest({ attachments: [{ anchor: "face", rotate_with: "hips" }] }).length >= 3);
});

// ---- hand / foot anchors (semi full-body costumes) ----
import { limbSides } from "../shared/attachments.js";

function fullBody({ mirror = false } = {}) {
  const p = body();
  const fx = (x) => (mirror ? 1 - x : x);
  const set = (i, x, y) => (p.keypoints[i] = { x: fx(x), y, c: 0.9 });
  if (mirror) for (const k of p.keypoints) if (k.c > 0) k.x = 1 - k.x;
  // Left arm raised straight up, right arm hanging straight down.
  set(K.LEFT_ELBOW, 0.4, 0.3); set(K.LEFT_WRIST, 0.4, 0.2);
  set(K.RIGHT_ELBOW, 0.6, 0.5); set(K.RIGHT_WRIST, 0.6, 0.6);
  set(K.LEFT_KNEE, 0.45, 0.75); set(K.LEFT_ANKLE, 0.45, 0.9);
  set(K.RIGHT_KNEE, 0.55, 0.75); set(K.RIGHT_ANKLE, 0.6, 0.9);
  return p;
}
const hand = { anchor: "hand", image: "glove.png", width: 0.8 };
const foot = { anchor: "foot", image: "boot.png", width: 0.9 };

test("hand and foot attachments draw once per side unless a side is named", () => {
  assert.deepEqual(limbSides(hand), ["left", "right"]);
  assert.deepEqual(limbSides({ ...hand, side: "right" }), ["right"]);
  assert.deepEqual(limbSides({ anchor: "head" }), [null]);
});

test("hand sits on the wrist, sized by head, fingers along the forearm", () => {
  const p = fullBody();
  const up = placeAttachment(p, hand, W, H, "left");
  assert.ok(Math.abs(up.x - 0.4 * W) < 1e-6 && Math.abs(up.y - 0.2 * H) < 1e-6);
  assert.ok(Math.abs(up.width - 0.8 * 0.1 * W) < 1e-6);
  assert.ok(Math.abs(up.angle) < 1e-6, "raised arm: glove upright");
  const down = placeAttachment(p, hand, W, H, "right");
  assert.ok(Math.abs(Math.abs(down.angle) - Math.PI) < 1e-6, "hanging arm: glove upside down");
  assert.equal(up.align, "bottom");
});

test("limb art is mirrored for the side on the screen-right, also in a mirrored view", () => {
  const p = fullBody();
  // Unmirrored: the kid's left shoulder (x 0.4) is screen-left, so the left hand is not flipped.
  assert.equal(placeAttachment(p, hand, W, H, "left").flip, false);
  assert.equal(placeAttachment(p, hand, W, H, "right").flip, true);
  const m = fullBody({ mirror: true });
  assert.equal(placeAttachment(m, hand, W, H, "left").flip, true);
  assert.equal(placeAttachment(m, hand, W, H, "right").flip, false);
});

test("foot sits on the ankle with its top there; rotate_scale keeps boots flatter than the shin", () => {
  const p = fullBody();
  const straight = placeAttachment(p, foot, W, H, "left");
  assert.equal(straight.align, "top");
  assert.ok(Math.abs(straight.angle) < 1e-6);
  const slanted = placeAttachment(p, foot, W, H, "right");
  const damped = placeAttachment(p, { ...foot, rotate_scale: 0.5 }, W, H, "right");
  assert.ok(Math.abs(slanted.angle) > 0.1);
  assert.ok(Math.abs(damped.angle - slanted.angle / 2) < 1e-9);
  assert.equal(placeAttachment(p, { ...foot, rotate_with: "none" }, W, H, "right").angle, 0);
});

test("pivot_y places the joint inside the image; offsets turn with the limb", () => {
  const p = fullBody();
  const r = placeAttachment(p, { ...hand, pivot_y: 0.8, offset_y: -0.5 }, W, H, "right"); // arm down
  assert.equal(r.align, 0.8);
  assert.equal(alignOffsetY(0.8, 100), -80);
  assert.ok(r.y > 0.6 * H, "offset 'up the glove' points down the screen for a hanging arm");
});

test("missing wrist or ankle skips that piece; missing elbow keeps the glove upright", () => {
  const p = fullBody();
  p.keypoints[K.LEFT_WRIST].c = 0;
  assert.equal(placeAttachment(p, hand, W, H, "left"), null);
  p.keypoints[K.RIGHT_ELBOW].c = 0; p.keypoints[K.RIGHT_SHOULDER].c = 0;
  assert.equal(placeAttachment(p, hand, W, H, "right").angle, 0);
  p.keypoints[K.LEFT_ANKLE].c = 0;
  assert.equal(placeAttachment(p, foot, W, H, "left"), null);
});

test("manifest validation for hand / foot fields", () => {
  assert.deepEqual(validateManifest({ name: "x", attachments: [
    { image: "g.png", anchor: "hand", side: "both", rotate_with: "limb", pivot_y: 0.8 },
    { image: "b.png", anchor: "foot", rotate_with: "none", rotate_scale: 0.4 }] }), []);
  assert.equal(validateManifest({ name: "x", attachments: [{ image: "g.png", anchor: "hand", rotate_with: "eyes" }] }).length, 1);
  assert.equal(validateManifest({ name: "x", attachments: [{ image: "g.png", anchor: "head", side: "left" }] }).length, 1);
  assert.equal(validateManifest({ name: "x", attachments: [{ image: "g.png", anchor: "foot", pivot_y: 2 }] }).length, 1);
});

test("kid turned sideways: torso piece keeps half a torso of width and does not tip over", () => {
  const p = body(); // shoulders 0.4/0.6 at y 0.4, hips at y 0.6 -> torso 0.2 H
  p.keypoints[K.LEFT_SHOULDER] = { x: 0.5, y: 0.38, c: 0.9 }; // shoulders nearly on top of each other
  p.keypoints[K.RIGHT_SHOULDER] = { x: 0.505, y: 0.42, c: 0.9 };
  const r = placeAttachment(p, { anchor: "shoulders", width: 1.6, height_per_torso: 1.25, rotate_with: "shoulders" }, W, H);
  assert.ok(r.width >= 1.6 * 0.5 * 0.2 * H - 1e-6, `width ${r.width}`);
  assert.ok(Math.abs(r.angle) <= 0.5 + 1e-9, `angle ${r.angle}`);
});

test("head turned sideways: costume does not shrink with the ear distance", () => {
  const p = body(); // shoulders 0.2 W apart
  p.keypoints[K.LEFT_EAR] = { x: 0.505, y: 0.2, c: 0.9 }; // profile: ears almost on top of each other
  p.keypoints[K.RIGHT_EAR] = { x: 0.5, y: 0.2, c: 0.9 };
  const r = placeAttachment(p, { anchor: "face", width: 3 }, W, H);
  assert.ok(r.width >= 3 * 0.3 * 0.2 * W - 1e-6, `width ${r.width}`);
});

test("sideways kid: tiny shoulder jitter does not flip the torso between two tilts", () => {
  // Shoulders almost on top of each other; one frame the left one is 2 px left, the next 2 px right.
  const att = { anchor: "shoulders", width: 1.6, height_per_torso: 1.25, rotate_with: "shoulders" };
  const frame = (dx) => {
    const p = body();
    p.keypoints[K.LEFT_SHOULDER] = { x: 0.5 + dx / W, y: 0.38, c: 0.9 };
    p.keypoints[K.RIGHT_SHOULDER] = { x: 0.5, y: 0.42, c: 0.9 };
    return placeAttachment(p, att, W, H).angle;
  };
  const a = frame(-2), b = frame(2);
  assert.ok(Math.abs(a - b) < 0.05, `tilt jumped ${a} -> ${b}`);
  // Facing the camera, a real lean still tilts the piece.
  const p = body(); p.keypoints[K.RIGHT_SHOULDER].y = 0.45;
  assert.ok(placeAttachment(p, att, W, H).angle > 0.1);
});

test("head in profile: eye jitter does not flip the hood", () => {
  const att = { anchor: "face", width: 2.8, rotate_with: "eyes" };
  const frame = (dx) => {
    const p = body();
    p.keypoints[K.LEFT_EYE] = { x: 0.5 + dx / W, y: 0.185, c: 0.9 };
    p.keypoints[K.RIGHT_EYE] = { x: 0.5, y: 0.195, c: 0.9 };
    return placeAttachment(p, att, W, H).angle;
  };
  assert.ok(Math.abs(frame(-1) - frame(1)) < 0.05);
});

test("head pieces do not pulse when the ear and eye keypoints flicker", () => {
  const a = body(), b = body();
  b.keypoints[K.LEFT_EAR].c = 0; // ears lost this frame
  b.keypoints[K.LEFT_EYE] = { x: 0.49, y: 0.19, c: 0.9 }; // and the eyes jittered closer
  const att = { anchor: "face", width: 2.8 };
  assert.equal(placeAttachment(a, att, W, H).width, placeAttachment(b, att, W, H).width);
  const hand = { anchor: "hand", image: "g.png", width: 1.2 };
  a.keypoints[K.LEFT_WRIST] = b.keypoints[K.LEFT_WRIST] = { x: 0.6, y: 0.5, c: 0.9 };
  assert.equal(placeAttachment(a, hand, W, H, "left").width, placeAttachment(b, hand, W, H, "left").width);
});

test("no shoulders in view (face close to the camera): head size falls back to the ears", () => {
  const p = person(); p.keypoints[K.LEFT_SHOULDER].c = 0;
  assert.ok(Math.abs(placeAttachment(p, { anchor: "face", width: 1 }, W, H).width - 0.06 * W) < 1e-6);
});

test("hood sits on the head centre, also for a half-turned or turned-away kid", async () => {
  const { headCenter } = await import("../shared/attachments.js");
  const face = body(); // eyes 0.485/0.515 at y 0.19, ears 0.47/0.53 at y 0.2
  const c = headCenter(face.keypoints);
  assert.ok(Math.abs(c.x - 0.5) < 1e-9, "face-on: centred");
  // Profile: eye and nose at the front (x 0.53), ear at the back (x 0.47): centre is between them.
  const side = body(); const k = side.keypoints;
  k[K.RIGHT_EYE].c = 0; k[K.RIGHT_EAR].c = 0;
  k[K.NOSE] = { x: 0.54, y: 0.21, c: 0.9 }; k[K.LEFT_EYE] = { x: 0.53, y: 0.19, c: 0.9 }; k[K.LEFT_EAR] = { x: 0.47, y: 0.2, c: 0.9 };
  assert.ok(headCenter(k).x < 0.52, `profile centre ${headCenter(k).x} should be behind the nose`);
  // Back of the head: only the ears.
  const back = body(); for (const i of [K.NOSE, K.LEFT_EYE, K.RIGHT_EYE]) back.keypoints[i].c = 0;
  assert.ok(Math.abs(headCenter(back.keypoints).x - 0.5) < 1e-9);
  assert.ok(placeAttachment(back, { anchor: "face", width: 2.8 }, W, H), "still drawn from behind");
});
