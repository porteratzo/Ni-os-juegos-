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

test("places cap above the head, sized from ear distance", () => {
  const r = placeAttachment(person(), att, W, H);
  assert.ok(Math.abs(r.width - 2.4 * 0.06 * W) < 1);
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
  assert.ok(Math.abs(r.y - (0.2 * H - 0.35 * 0.06 * W * 2)) < 1e-6);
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
