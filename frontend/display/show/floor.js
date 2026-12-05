// Floor geometry for the party show (ARCHITECTURE.md D11, D14). Pure math, unit-tested in Node.
//
// The vision service sends the calibrated play area as 4 points in *camera* image coordinates
// (header.floor.quad: back-left, back-right, front-right, front-left). The TV shows the image
// mirrored, so everything here works in *screen* coordinates (normalized 0..1, after mirroring).
import { K, MIN_CONF } from "../../shared/keypoints.js";

/** Used when the floor was never calibrated: the bottom 35% of the picture. */
export const FALLBACK_QUAD = [[0.04, 0.65], [0.96, 0.65], [1.0, 0.99], [0.0, 0.99]];

/** Screen-space floor quad (bl, br, fr, fl as seen on the TV) from the stream header. */
export function screenQuad(floor, mirror) {
  if (!floor || !floor.quad || floor.quad.length !== 4) return FALLBACK_QUAD;
  const [bl, br, fr, fl] = floor.quad;
  if (!mirror) return [bl, br, fr, fl];
  const m = ([x, y]) => [1 - x, y];
  return [m(br), m(bl), m(fl), m(fr)]; // left and right swap on a mirrored screen
}

/** Homography taking the unit square (u right, v toward the camera) onto quad [p0..p3]
 *  = (0,0), (1,0), (1,1), (0,1). Heckbert's closed form. Returns a 3x3 row-major array. */
export function squareToQuad(q) {
  const [[x0, y0], [x1, y1], [x2, y2], [x3, y3]] = q;
  const dx1 = x1 - x2, dx2 = x3 - x2, dy1 = y1 - y2, dy2 = y3 - y2;
  const sx = x0 - x1 + x2 - x3, sy = y0 - y1 + y2 - y3;
  let g = 0, h = 0;
  if (Math.abs(sx) > 1e-12 || Math.abs(sy) > 1e-12) {
    const den = dx1 * dy2 - dx2 * dy1;
    g = (sx * dy2 - dx2 * sy) / den;
    h = (dx1 * sy - sx * dy1) / den;
  }
  return [
    x1 - x0 + g * x1, x3 - x0 + h * x3, x0,
    y1 - y0 + g * y1, y3 - y0 + h * y3, y0,
    g, h, 1,
  ];
}

export function invert3(m) {
  const [a, b, c, d, e, f, g, h, i] = m;
  const A = e * i - f * h, B = -(d * i - f * g), C = d * h - e * g;
  const det = a * A + b * B + c * C;
  if (Math.abs(det) < 1e-12) throw new Error("degenerate floor quad");
  return [
    A / det, -(b * i - c * h) / det, (b * f - c * e) / det,
    B / det, (a * i - c * g) / det, -(a * f - c * d) / det,
    C / det, -(a * h - b * g) / det, (a * e - b * d) / det,
  ];
}

export function apply(m, x, y) {
  const w = m[6] * x + m[7] * y + m[8];
  return [(m[0] * x + m[1] * y + m[2]) / w, (m[3] * x + m[4] * y + m[5]) / w];
}

/** Mapping both ways between screen points and floor (u, v) in 0..1. */
export function floorMap(quad) {
  const toScreen = squareToQuad(quad);
  const toFloor = invert3(toScreen);
  return {
    quad,
    toScreen: (u, v) => apply(toScreen, u, v),
    toFloor: (x, y) => apply(toFloor, x, y),
  };
}

const ok = (k) => k && k.c >= MIN_CONF;

/** Where a kid stands, in screen coordinates: between the ankles (or the one visible ankle);
 *  the hips if both ankles are hidden (D11). null if neither is visible. */
export function footPoint(person) {
  const kp = person.keypoints;
  for (const [a, b] of [[K.LEFT_ANKLE, K.RIGHT_ANKLE], [K.LEFT_HIP, K.RIGHT_HIP]]) {
    const pts = [kp[a], kp[b]].filter(ok);
    if (pts.length) return [pts.reduce((s, p) => s + p.x, 0) / pts.length, pts.reduce((s, p) => s + p.y, 0) / pts.length];
  }
  return null;
}

/** Tile index (row-major, left to right, back to front) under (u, v), or -1 off the floor. */
export function tileAt(u, v, cols, rows) {
  if (!(u >= 0 && u < 1 && v >= 0 && v < 1)) return -1;
  return Math.floor(v * rows) * cols + Math.floor(u * cols);
}

/** The 4 screen corners of tile i, shrunk by `gap` (fraction of a tile) so tiles read as separate. */
export function tileCorners(map, i, cols, rows, gap = 0.06) {
  const c = i % cols, r = Math.floor(i / cols);
  const u0 = (c + gap) / cols, u1 = (c + 1 - gap) / cols, v0 = (r + gap) / rows, v1 = (r + 1 - gap) / rows;
  return [map.toScreen(u0, v0), map.toScreen(u1, v0), map.toScreen(u1, v1), map.toScreen(u0, v1)];
}
