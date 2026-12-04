// Run: node --test frontend/tests/
import test from "node:test";
import assert from "node:assert/strict";
import { FALLBACK_QUAD, floorMap, footPoint, screenQuad, tileAt, tileCorners } from "../display/show/floor.js";

const close = (a, b, eps = 1e-9) => a.every((v, i) => Math.abs(v - b[i]) < eps);
const quad = [[0.3, 0.45], [0.7, 0.45], [0.95, 0.95], [0.05, 0.95]]; // a floor in perspective

test("floor map sends the unit square corners to the quad and back", () => {
  const m = floorMap(quad);
  [[0, 0], [1, 0], [1, 1], [0, 1]].forEach(([u, v], i) => assert.ok(close(m.toScreen(u, v), quad[i])));
  const [u, v] = m.toFloor(...m.toScreen(0.37, 0.81));
  assert.ok(close([u, v], [0.37, 0.81]));
});

test("perspective: the floor's middle is farther up the screen than the quad's middle", () => {
  const [, y] = floorMap(quad).toScreen(0.5, 0.5);
  assert.ok(y < 0.7, `expected the far half to look shorter, got y=${y}`);
});

test("mirroring swaps left and right but keeps back/front", () => {
  const camera = [[0.125, 0.5], [0.625, 0.5], [0.75, 0.9], [0.0, 0.9]];
  assert.deepEqual(screenQuad({ quad: camera }, true), [[0.375, 0.5], [0.875, 0.5], [1, 0.9], [0.25, 0.9]]);
  assert.deepEqual(screenQuad({ quad: camera }, false), camera);
  assert.deepEqual(screenQuad(null, true), FALLBACK_QUAD);
});

test("tileAt: row-major, off the floor is -1", () => {
  assert.equal(tileAt(0.1, 0.1, 3, 2), 0);
  assert.equal(tileAt(0.9, 0.1, 3, 2), 2);
  assert.equal(tileAt(0.5, 0.9, 3, 2), 4);
  assert.equal(tileAt(1.0, 0.5, 3, 2), -1);
  assert.equal(tileAt(-0.01, 0.5, 3, 2), -1);
});

test("tile corners stay inside the floor", () => {
  const m = floorMap(quad);
  for (const [x, y] of tileCorners(m, 4, 3, 2)) {
    const [u, v] = m.toFloor(x, y);
    assert.ok(u > 0 && u < 1 && v > 0 && v < 1);
  }
});

function person(points) {
  const kp = Array.from({ length: 17 }, () => ({ x: 0, y: 0, c: 0 }));
  for (const [i, x, y] of points) kp[i] = { x, y, c: 0.9 };
  return { id: 1, keypoints: kp };
}

test("footPoint: ankles, one ankle, hips, nothing", () => {
  assert.deepEqual(footPoint(person([[15, 0.4, 0.9], [16, 0.6, 0.9]])), [0.5, 0.9]);
  assert.deepEqual(footPoint(person([[16, 0.6, 0.8], [11, 0.1, 0.1]])), [0.6, 0.8]);
  assert.deepEqual(footPoint(person([[11, 0.4, 0.6], [12, 0.6, 0.6]])), [0.5, 0.6]);
  assert.equal(footPoint(person([[0, 0.5, 0.2]])), null);
});
