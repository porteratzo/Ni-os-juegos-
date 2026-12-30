// Run: node --test frontend/tests/
// Leaning forward puts the head in front of the chest: the costume's own body piece must not show
// through the hood's face hole.
import test from "node:test";
import assert from "node:assert/strict";
import { findOpenings } from "../shared/face-hole.js";
import { drawPieces } from "../shared/effects.js";

const W = 1000, H = 1000;
const grid = (rows) => [Uint8Array.from(rows.join(""), (c) => (c === "#" ? 255 : 0)), rows[0].length, rows.length];
const HOOD = [
  "............",
  ".##########.",
  ".##########.",
  ".###....###.",
  ".###....###.",
  ".###....###.",
  ".###....###.",
  ".##########.",
  ".##########.",
  "............",
];

const inside = (pts, x, y) => {
  let odd = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const [ax, ay] = pts[i], [bx, by] = pts[j];
    if ((ay > y) !== (by > y) && x < ((bx - ax) * (y - ay)) / (by - ay) + ax) odd = !odd;
  }
  return odd;
};

/** A canvas stand-in that records, per drawn image, the outlines cut out of it. */
function recorder() {
  const drawn = [], stack = [];
  let cut = [], path = [];
  return {
    drawn,
    save() { stack.push(cut); }, restore() { cut = stack.pop(); },
    beginPath() { path = []; }, rect() {}, closePath() {}, translate() {}, rotate() {}, scale() {},
    moveTo(x, y) { path.push([x, y]); }, lineTo(x, y) { path.push([x, y]); },
    clip(rule) { assert.equal(rule, "evenodd"); cut = [...cut, path]; },
    drawImage(img) { drawn.push({ name: img.name, cut }); },
  };
}

// Leaning far forward: the face is below the shoulder line, in front of the chest.
const kp = Array.from({ length: 17 }, () => ({ x: 0, y: 0, c: 0 }));
const put = (i, x, y) => (kp[i] = { x, y, c: 0.9 });
put(0, 0.5, 0.45); put(1, 0.52, 0.43); put(2, 0.48, 0.43); put(3, 0.56, 0.43); put(4, 0.44, 0.43);
put(5, 0.6, 0.38); put(6, 0.4, 0.38); put(11, 0.57, 0.75); put(12, 0.43, 0.75);

const attachments = [
  { image: "torso", anchor: "shoulders", width: 1.6, height_per_torso: 1.25 },
  { image: "hood", back_image: "back", anchor: "face", width: 3, pivot_y: 0.5, rotate_with: "eyes" },
];
const images = Object.fromEntries(["torso", "hood", "back"].map((name) => [name, { name, width: 120, height: 100 }]));
const openings = { hood: findOpenings(...grid(HOOD)), back: [] };

test("a closed hole is found; the outside, notches and specks are not", () => {
  assert.equal(findOpenings(...grid(HOOD)).length, 1);
  assert.equal(findOpenings(...grid(HOOD.map((r, i) => (i > 6 ? r.replace("######", "##..##") : r)))).length, 0);
  assert.equal(findOpenings(...grid(["#####", "##.##", "#####"])).length, 0);
});

test("the body piece is cut out of the face hole when the kid leans forward", () => {
  const ctx = recorder();
  drawPieces(ctx, { keypoints: kp }, attachments, images, openings, W, H);
  assert.deepEqual(ctx.drawn.map((d) => d.name), ["torso", "hood"]);
  const [torso, hood] = ctx.drawn;
  assert.ok(torso.cut.some((o) => inside(o, 500, 430)), "the face is covered by the kid's own body piece");
  assert.ok(!torso.cut.some((o) => inside(o, 500, 700)), "the belly must still be drawn");
  assert.equal(hood.cut.length, 0);
});

test("facing away there is no face hole, so nothing is cut", () => {
  const ctx = recorder();
  drawPieces(ctx, { keypoints: kp, away: true }, attachments, images, openings, W, H);
  assert.deepEqual(ctx.drawn.map((d) => [d.name, d.cut.length]), [["torso", 0], ["back", 0]]);
});

test("other head pieces are left whole: glasses with open lenses do not cut the mask under them", () => {
  const ctx = recorder();
  const mask = { image: "back", anchor: "face", width: 2 };
  drawPieces(ctx, { keypoints: kp }, [mask, attachments[1]], images, openings, W, H);
  assert.deepEqual(ctx.drawn.map((d) => [d.name, d.cut.length]), [["back", 0], ["hood", 0]]);
});
