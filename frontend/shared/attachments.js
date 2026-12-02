// Declarative effect: attach an image to a body anchor. Pure geometry, unit-testable in Node.
//
// Anchors (see docs/ADDING_A_COSTUME.md):
//   head       point = nose (else an eye), unit = head size,   image bottom sits on the point
//   face       point = between the eyes,   unit = head size,   image centered on the point
//   shoulders  point = between shoulders,  unit = shoulder width, image top hangs from the point
//
// All anchors share these manifest fields:
//   width            image width in anchor units (alias: width_per_head, width_per_shoulders)
//   height_per_torso optional; stretch the image height to this many torso lengths (shoulders -> hips)
//   offset_x/offset_y shift in anchor units (head keeps its historic offset_y scale of 2 head units)
//   rotate_with      "shoulders" | "eyes" | omitted (no rotation)
//   align            override where the point sits on the image: "bottom" | "center" | "top"
import { K, MIN_CONF } from "./keypoints.js";

export const ANCHORS = ["head", "face", "shoulders"];
const DEFAULT_ALIGN = { head: "bottom", face: "center", shoulders: "top" };

const ok = (p) => p && p.c >= MIN_CONF;
const dist = (a, b, W, H) => Math.hypot((a.x - b.x) * W, (a.y - b.y) * H);
const mid = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });

/** Head size in pixels: ear-to-ear, else eye-to-eye * 2, else shoulder width * 0.5. 0 if unknown. */
export function headSize(kp, W, H) {
  const eyes = [kp[K.LEFT_EYE], kp[K.RIGHT_EYE]].filter(ok);
  const ears = [kp[K.LEFT_EAR], kp[K.RIGHT_EAR]].filter(ok);
  if (ears.length === 2) return dist(ears[0], ears[1], W, H);
  if (eyes.length === 2) return 2 * dist(eyes[0], eyes[1], W, H);
  if (ok(kp[K.LEFT_SHOULDER]) && ok(kp[K.RIGHT_SHOULDER]))
    return 0.5 * dist(kp[K.LEFT_SHOULDER], kp[K.RIGHT_SHOULDER], W, H);
  return 0;
}

/** Angle of the line between two keypoints, ordered left-to-right ON SCREEN so a mirrored view
 *  (x flipped) still gives a small tilt, not ~180 deg. */
function lineAngle(l, r, W, H) {
  const [a, b] = l.x <= r.x ? [l, r] : [r, l];
  return Math.atan2((b.y - a.y) * H, (b.x - a.x) * W);
}

function rotation(kp, att, W, H) {
  const pair = att.rotate_with === "shoulders" ? [K.LEFT_SHOULDER, K.RIGHT_SHOULDER]
             : att.rotate_with === "eyes" ? [K.LEFT_EYE, K.RIGHT_EYE] : null;
  if (!pair) return 0;
  const l = kp[pair[0]], r = kp[pair[1]];
  return ok(l) && ok(r) ? lineAngle(l, r, W, H) : 0;
}

/** Anchor point (normalized), unit size (px) and default y-offset scale for one anchor, or null. */
function anchorFrame(kp, anchor, W, H) {
  if (anchor === "head") {
    const eyes = [kp[K.LEFT_EYE], kp[K.RIGHT_EYE]].filter(ok);
    const point = ok(kp[K.NOSE]) ? kp[K.NOSE] : eyes[0];
    return point ? { point, unit: headSize(kp, W, H), yScale: 2 } : null;
  }
  if (anchor === "face") {
    const l = kp[K.LEFT_EYE], r = kp[K.RIGHT_EYE];
    const point = ok(l) && ok(r) ? mid(l, r) : ok(kp[K.NOSE]) ? kp[K.NOSE] : null;
    return point ? { point, unit: headSize(kp, W, H), yScale: 1 } : null;
  }
  if (anchor === "shoulders") {
    const l = kp[K.LEFT_SHOULDER], r = kp[K.RIGHT_SHOULDER];
    if (!ok(l) || !ok(r)) return null;
    return { point: mid(l, r), unit: dist(l, r, W, H), yScale: 1 };
  }
  return null;
}

/** Shoulder-midpoint to hip-midpoint distance in pixels, or 0 when the hips are not visible. */
export function torsoLength(kp, W, H) {
  const ls = kp[K.LEFT_SHOULDER], rs = kp[K.RIGHT_SHOULDER], lh = kp[K.LEFT_HIP], rh = kp[K.RIGHT_HIP];
  if (![ls, rs, lh, rh].every(ok)) return 0;
  return dist(mid(ls, rs), mid(lh, rh), W, H);
}

/** Where to put an attachment for one person, in pixel space. Returns null if keypoints are missing.
 *  Result: { x, y, width, height (null = keep image aspect), angle, align }. */
export function placeAttachment(person, att, W, H) {
  const kp = person.keypoints;
  const f = anchorFrame(kp, att.anchor, W, H);
  if (!f || f.unit <= 1) return null; // missing keypoint: degrade gracefully

  const scale = att.width ?? att.width_per_head ?? att.width_per_shoulders ?? 1;
  let height = null;
  if (att.height_per_torso) {
    const torso = torsoLength(kp, W, H);
    // No hips in view (kid close to the camera): fall back to the image's own aspect ratio.
    if (torso > 1) height = torso * att.height_per_torso;
  }
  return {
    x: f.point.x * W + (att.offset_x || 0) * f.unit,
    y: f.point.y * H + (att.offset_y || 0) * f.unit * f.yScale,
    width: f.unit * scale,
    height,
    angle: rotation(kp, att, W, H),
    align: att.align || DEFAULT_ALIGN[att.anchor],
  };
}

/** Top-left corner offset of an image of height h relative to the anchor point, per alignment. */
export function alignOffsetY(align, h) {
  return align === "top" ? 0 : align === "center" ? -h / 2 : -h;
}

/** Problems with a manifest, as a list of strings (empty = valid). Used by tests and the loader. */
export function validateManifest(m) {
  const errs = [];
  if (!m || typeof m !== "object") return ["manifest is not an object"];
  if (typeof m.name !== "string" || !m.name) errs.push("missing name");
  if (!Array.isArray(m.attachments)) errs.push("attachments must be a list");
  for (const [i, a] of (m.attachments || []).entries()) {
    if (!ANCHORS.includes(a.anchor)) errs.push(`attachment ${i}: unknown anchor ${a.anchor}`);
    if (typeof a.image !== "string") errs.push(`attachment ${i}: missing image`);
    if (a.align && !["top", "center", "bottom"].includes(a.align)) errs.push(`attachment ${i}: bad align`);
    if (a.rotate_with && !["shoulders", "eyes"].includes(a.rotate_with))
      errs.push(`attachment ${i}: bad rotate_with`);
  }
  return errs;
}
