// Declarative effect: attach an image to a body anchor. Pure geometry, unit-testable in Node.
//
// Anchors (see docs/ADDING_A_COSTUME.md):
//   head       point = nose (else an eye), unit = head size,   image bottom sits on the point
//   face       point = between the eyes,   unit = head size,   image centered on the point
//   shoulders  point = between shoulders,  unit = shoulder width, image top hangs from the point
//   hand       point = wrist,  unit = head size, image "up" points along elbow -> wrist (fingers)
//   foot       point = ankle,  unit = head size, image "down" points along knee -> ankle (toes)
//
// hand / foot attachments draw once per side ("side": "both" (default) | "left" | "right", the
// kid's own left/right). Draw the art for the limb on the SCREEN-LEFT side of the body (thumb or
// big toe on the image's right, toward the body); the other side is mirrored automatically, which
// also works when the TV view is mirrored.
//
// All anchors share these manifest fields:
//   width            image width in anchor units (alias: width_per_head, width_per_shoulders)
//   height_per_torso optional; stretch the image height to this many torso lengths (shoulders -> hips)
//   offset_x/offset_y shift in anchor units (head keeps its historic offset_y scale of 2 head units)
//   rotate_with      "shoulders" | "eyes" | omitted (no rotation)
//   align            override where the point sits on the image: "bottom" | "center" | "top"
//   pivot_y          where the point sits, as a fraction of the image height from the top (beats align)
//   rotate_with      also "limb" (hand / foot only; their default): follow the forearm / shin
//   rotate_scale     multiply the rotation (e.g. 0.4 so boots stay flatter than the shin)
import { K, MIN_CONF } from "./keypoints.js";

export const ANCHORS = ["head", "face", "shoulders", "hand", "foot"];
export const LIMB_ANCHORS = ["hand", "foot"];
const MAX_SHOULDER_TILT = 0.5; // rad (~29 deg)
const MIN_SHOULDER_PER_TORSO = 0.5;
const FACE_ON_EYES_PER_HEAD = 0.3; // eye gap / ear gap is ~0.45 face-on
// Ear-to-ear / body scale measured face-on on the kids reference clip: median 0.50 (adults ~0.4).
const HEAD_PER_BODY = 0.5;
const DEFAULT_ALIGN = { head: "bottom", face: "center", shoulders: "top", hand: "bottom", foot: "top" };
// [end joint, joint before it, joint before that, same-side shoulder] per limb anchor and side.
const LIMBS = {
  hand: { left: [K.LEFT_WRIST, K.LEFT_ELBOW, K.LEFT_SHOULDER], right: [K.RIGHT_WRIST, K.RIGHT_ELBOW, K.RIGHT_SHOULDER] },
  foot: { left: [K.LEFT_ANKLE, K.LEFT_KNEE, K.LEFT_HIP], right: [K.RIGHT_ANKLE, K.RIGHT_KNEE, K.RIGHT_HIP] },
};
const SHOULDER = { left: K.LEFT_SHOULDER, right: K.RIGHT_SHOULDER };
const HIP = { left: K.LEFT_HIP, right: K.RIGHT_HIP };

const ok = (p) => p && p.c >= MIN_CONF;
const dist = (a, b, W, H) => Math.hypot((a.x - b.x) * W, (a.y - b.y) * H);
const mid = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });

/** Body scale in pixels: shoulder width, but at least half the torso length, so it holds steady when a
 *  kid turns sideways. 0 if the shoulders are not visible. */
export function bodyScale(kp, W, H) {
  if (!ok(kp[K.LEFT_SHOULDER]) || !ok(kp[K.RIGHT_SHOULDER])) return 0;
  return Math.max(dist(kp[K.LEFT_SHOULDER], kp[K.RIGHT_SHOULDER], W, H), MIN_SHOULDER_PER_TORSO * torsoLength(kp, W, H));
}

/** Head size in pixels (the unit for head, face, hand and foot pieces).
 *  From the body scale when the shoulders are visible: the ear and eye keypoints are a few pixels
 *  apart, so their distance jumped 10-50% from frame to frame (and the ears are often not seen at all),
 *  which made hoods, gloves and boots pulse in size on the kids' reference clip. Without shoulders
 *  (a face close to the camera) it falls back to ear-to-ear, else eye-to-eye * 2. 0 if unknown. */
export function headSize(kp, W, H) {
  const body = bodyScale(kp, W, H);
  if (body > 1) return HEAD_PER_BODY * body;
  const eyes = [kp[K.LEFT_EYE], kp[K.RIGHT_EYE]].filter(ok);
  const ears = [kp[K.LEFT_EAR], kp[K.RIGHT_EAR]].filter(ok);
  if (ears.length === 2) return dist(ears[0], ears[1], W, H);
  if (eyes.length === 2) return 2 * dist(eyes[0], eyes[1], W, H);
  return 0;
}

/** Angle of the line between two keypoints, ordered left-to-right ON SCREEN so a mirrored view
 *  (x flipped) still gives a small tilt, not ~180 deg. */
function lineAngle(l, r, W, H) {
  const [a, b] = l.x <= r.x ? [l, r] : [r, l];
  return Math.atan2((b.y - a.y) * H, (b.x - a.x) * W);
}

/** Hand / foot frame for one side: point, the limb direction angle, and whether to mirror the art. */
function limbFrame(kp, anchor, side, W, H) {
  const [end, mid1, root] = LIMBS[anchor][side];
  if (!ok(kp[end])) return null;
  const from = ok(kp[mid1]) ? kp[mid1] : ok(kp[root]) ? kp[root] : null;
  // Image "up" for hands follows elbow -> wrist; image "down" for feet follows knee -> ankle.
  let angle = 0;
  if (from) {
    const dx = (kp[end].x - from.x) * W, dy = (kp[end].y - from.y) * H;
    if (Math.hypot(dx, dy) > 1) angle = anchor === "hand" ? Math.atan2(dx, -dy) : Math.atan2(-dx, dy);
  }
  // Art is drawn for the limb on the screen-left of the body; mirror it when this side is on the
  // screen-right. Decide by the shoulders (else hips), so a raised or crossed arm does not flip.
  const other = side === "left" ? "right" : "left";
  const pair = [SHOULDER, HIP].find((m) => ok(kp[m[side]]) && ok(kp[m[other]]));
  const flip = pair ? kp[pair[side]].x > kp[pair[other]].x : false;
  return { point: kp[end], angle, flip };
}

/** Hand / foot attachments are listed once with side "both"; this expands them per side. */
export function limbSides(att) {
  if (!LIMB_ANCHORS.includes(att.anchor)) return [null];
  return att.side === "left" || att.side === "right" ? [att.side] : ["left", "right"];
}

function rotation(kp, att, W, H) {
  const pair = att.rotate_with === "shoulders" ? [K.LEFT_SHOULDER, K.RIGHT_SHOULDER]
             : att.rotate_with === "eyes" ? [K.LEFT_EYE, K.RIGHT_EYE] : null;
  if (!pair) return 0;
  const l = kp[pair[0]], r = kp[pair[1]];
  if (!ok(l) || !ok(r)) return 0;
  const a = lineAngle(l, r, W, H);
  // Turned sideways, the two points nearly overlap on screen. Their line then flips between about
  // +90 and -90 degrees from frame to frame (which point is "left" changes with tiny jitter), and the
  // piece jumped between two tilts. So the tilt fades to zero as the points' horizontal gap closes:
  // continuous through the flip, unchanged when the kid faces the camera.
  const gap = Math.abs(l.x - r.x) * W;
  const ref = att.rotate_with === "shoulders" ? MIN_SHOULDER_PER_TORSO * torsoLength(kp, W, H)
                                              : FACE_ON_EYES_PER_HEAD * headSize(kp, W, H);
  const fade = ref > 1 ? Math.min(1, gap / ref) ** 2 : 1;
  const tilt = a * fade;
  return att.rotate_with === "shoulders" ? Math.max(-MAX_SHOULDER_TILT, Math.min(MAX_SHOULDER_TILT, tilt)) : tilt;
}

/** Anchor point (normalized), unit size (px) and default y-offset scale for one anchor, or null. */
function anchorFrame(kp, anchor, W, H) {
  if (anchor === "head") {
    const eyes = [kp[K.LEFT_EYE], kp[K.RIGHT_EYE]].filter(ok);
    const point = ok(kp[K.NOSE]) ? kp[K.NOSE] : eyes[0];
    return point ? { point, unit: headSize(kp, W, H), yScale: 2 } : null;
  }
  if (anchor === "face") {
    const point = headCenter(kp);
    return point ? { point, unit: headSize(kp, W, H), yScale: 1 } : null;
  }
  if (anchor === "shoulders") {
    const l = kp[K.LEFT_SHOULDER], r = kp[K.RIGHT_SHOULDER];
    if (!ok(l) || !ok(r)) return null;
    // Turned sideways, the shoulders nearly overlap on screen; keep the body piece at least half a torso
    // wide instead of collapsing into a thin strip.
    return { point: mid(l, r), unit: bodyScale(kp, W, H), yScale: 1 };
  }
  return null;
}

/** Middle of the head at eye level (y from the eyes, else the ears), x from whatever face points are seen. Face-on this is the eye
 *  midpoint, as before. In profile the eye and nose are at the front of the head and the ear at the
 *  back, so their average is the middle; from behind only the ears are seen. The old rule (eye
 *  midpoint, else nose) put the hood beside a half-turned kid's head. With a single point seen, x is
 *  pulled halfway to the middle of the shoulders. null if no face point is seen. */
export function headCenter(kp) {
  const xs = [K.NOSE, K.LEFT_EYE, K.RIGHT_EYE, K.LEFT_EAR, K.RIGHT_EAR].filter((i) => ok(kp[i]));
  if (!xs.length) return null;
  const eyes = xs.filter((i) => i === K.LEFT_EYE || i === K.RIGHT_EYE);
  const level = eyes.length ? eyes : xs.filter((i) => i !== K.NOSE); // eye level; ears when no eye is seen
  let x = xs.reduce((a, i) => a + kp[i].x, 0) / xs.length;
  const y = level.length ? level.reduce((a, i) => a + kp[i].y, 0) / level.length : kp[K.NOSE].y;
  if (xs.length === 1 && ok(kp[K.LEFT_SHOULDER]) && ok(kp[K.RIGHT_SHOULDER]))
    x = (x + (kp[K.LEFT_SHOULDER].x + kp[K.RIGHT_SHOULDER].x) / 2) / 2;
  return { x, y };
}

/** Shoulder-midpoint to hip-midpoint distance in pixels, or 0 when the hips are not visible. */
export function torsoLength(kp, W, H) {
  const ls = kp[K.LEFT_SHOULDER], rs = kp[K.RIGHT_SHOULDER], lh = kp[K.LEFT_HIP], rh = kp[K.RIGHT_HIP];
  if (![ls, rs, lh, rh].every(ok)) return 0;
  return dist(mid(ls, rs), mid(lh, rh), W, H);
}

/** Where to put an attachment for one person, in pixel space. Returns null if keypoints are missing.
 *  Result: { x, y, width, height (null = keep image aspect), angle, align }. */
export function placeAttachment(person, att, W, H, side = null) {
  const kp = person.keypoints;
  if (LIMB_ANCHORS.includes(att.anchor)) return placeLimb(kp, att, W, H, side || "left");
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
    align: att.pivot_y ?? att.align ?? DEFAULT_ALIGN[att.anchor],
    flip: false,
  };
}

/** Hand or foot on one side. Offsets are along the image's own axes (they turn with the limb). */
function placeLimb(kp, att, W, H, side) {
  const f = limbFrame(kp, att.anchor, side, W, H);
  const unit = headSize(kp, W, H);
  if (!f || unit <= 1) return null;
  const follow = (att.rotate_with ?? "limb") === "limb";
  const angle = follow ? f.angle * (att.rotate_scale ?? 1) : 0;
  const ox = (att.offset_x || 0) * unit * (f.flip ? -1 : 1), oy = (att.offset_y || 0) * unit;
  return {
    x: f.point.x * W + ox * Math.cos(angle) - oy * Math.sin(angle),
    y: f.point.y * H + ox * Math.sin(angle) + oy * Math.cos(angle),
    width: unit * (att.width ?? 1),
    height: null,
    angle,
    align: att.pivot_y ?? att.align ?? DEFAULT_ALIGN[att.anchor],
    flip: f.flip,
  };
}

/** Top-left corner offset of an image of height h relative to the anchor point, per alignment
 *  ("top" | "center" | "bottom", or a number = fraction of the height from the top). */
export function alignOffsetY(align, h) {
  if (typeof align === "number") return -align * h;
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
    const limb = LIMB_ANCHORS.includes(a.anchor);
    const rotations = limb ? ["limb", "none"] : ["shoulders", "eyes"];
    if (a.rotate_with && !rotations.includes(a.rotate_with)) errs.push(`attachment ${i}: bad rotate_with`);
    if (a.side !== undefined && !(limb && ["both", "left", "right"].includes(a.side)))
      errs.push(`attachment ${i}: bad side`);
    if (a.back_image !== undefined && typeof a.back_image !== "string") errs.push(`attachment ${i}: bad back_image`);
    if (a.pivot_y !== undefined && !(typeof a.pivot_y === "number" && a.pivot_y >= 0 && a.pivot_y <= 1))
      errs.push(`attachment ${i}: pivot_y must be 0..1`);
  }
  return errs;
}
