// Game: "¡Copia la pose!" (M9). The TV shows a pose (a stick figure and its name); every kid who
// holds it for a moment gets a burst of stars. When everyone in view has done it (or time runs
// out), the next pose comes. Cooperative: the score counts poses done by anyone.
//
// Pose checks are simple rules on the COCO-17 keypoints, scaled by each kid's own torso length so
// they work for a 3-year-old and a parent alike. Pure logic, unit-tested.
import { K, MIN_CONF } from "../../shared/keypoints.js";
import { rng } from "../show/birthday.js";
import { bigText, drawBursts, liveBursts, makeBurst } from "./fx.js";

export const POSE_CFG = {
  hold_s: 0.4,   // a pose counts after being held this long
  round_s: 8,    // at most this long per pose
  pause_s: 1.2,  // "¡Muy bien!" between poses
};

const ok = (k) => k && k.c >= MIN_CONF;
const mid = (a, b) => ({ x: (a.x + b.x) / 2, y: (a.y + b.y) / 2 });

/** Body measures in screen units, or null if the upper body is not visible. */
export function body(person, aspect = 16 / 9) {
  const kp = person.keypoints;
  const ls = kp[K.LEFT_SHOULDER], rs = kp[K.RIGHT_SHOULDER], lh = kp[K.LEFT_HIP], rh = kp[K.RIGHT_HIP];
  if (![ls, rs, lh, rh].every(ok)) return null;
  const sh = mid(ls, rs), hip = mid(lh, rh);
  const torso = Math.hypot((sh.x - hip.x) * aspect, sh.y - hip.y);
  if (torso < 1e-3) return null;
  const nose = ok(kp[K.NOSE]) ? kp[K.NOSE] : { x: sh.x, y: sh.y - torso * 0.45 };
  return { ls, rs, lh, rh, sh, hip, torso, nose, lw: kp[K.LEFT_WRIST], rw: kp[K.RIGHT_WRIST], aspect };
}

// Each check gets body(); wrists may be hidden (c < MIN_CONF), and then that arm does not count.
const up = (b, w) => ok(w) && w.y < b.nose.y;                           // hand above the head
const down = (b, w) => ok(w) && w.y > b.sh.y + b.torso * 0.25;         // hand low, by the side
const out = (b, w, s) => ok(w) && Math.abs(w.x - s.x) * b.aspect > b.torso * 0.75 // far to the side
  && Math.abs(w.y - s.y) < b.torso * 0.45;                              // at shoulder height
const near = (b, w, p, d) => ok(w) && Math.hypot((w.x - p.x) * b.aspect, w.y - p.y) < b.torso * d;

export const POSES = {
  arms_up: { label: "¡Manos arriba!", check: (b) => up(b, b.lw) && up(b, b.rw) },
  star: { label: "¡Como una estrella!", check: (b) => out(b, b.lw, b.ls) && out(b, b.rw, b.rs) },
  one_up: {
    label: "¡Una mano arriba!",
    check: (b) => (up(b, b.lw) && down(b, b.rw)) || (up(b, b.rw) && down(b, b.lw)),
  },
  head: {
    label: "¡Manos a la cabeza!",
    check: (b) => near(b, b.lw, b.nose, 0.55) && near(b, b.rw, b.nose, 0.55) && b.lw.y < b.sh.y && b.rw.y < b.sh.y,
  },
  hips: {
    label: "¡Manos a la cintura!",
    check: (b) => near(b, b.lw, b.lh, 0.45) && near(b, b.rw, b.rh, 0.45),
  },
};

/** Does `person` hold pose `name` right now? */
export function matchPose(name, person, aspect = 16 / 9) {
  const b = body(person, aspect);
  return !!b && POSES[name].check(b);
}

export function createPoses({ seed = 1, cfg = POSE_CFG, order = Object.keys(POSES) } = {}) {
  const r = rng(seed);
  let pose = null, roundStart = 0, pauseUntil = -1, score = 0, bursts = [];
  let holding = new Map(); // kid id -> since when they hold the pose
  let done = new Set();    // kids who did this round's pose

  function next(t) {
    const choices = order.filter((p) => p !== pose);
    pose = choices[Math.floor(r() * choices.length)];
    roundStart = t; holding = new Map(); done = new Set();
  }

  return {
    title: "¡Copia la pose!",
    hint: "Haz la misma pose que el muñequito",
    unit: ["pose", "poses"],
    get score() { return score; },
    get pose() { return pose; },
    get done() { return done; },

    update(t, people, { aspect = 16 / 9 } = {}) {
      if (pose === null) next(t);
      const events = [];
      if (pauseUntil >= 0) {
        if (t < pauseUntil) return events;
        pauseUntil = -1;
        next(t);
      }
      for (const p of people) {
        if (done.has(p.id)) continue;
        if (!matchPose(pose, p, aspect)) { holding.delete(p.id); continue; }
        if (!holding.has(p.id)) holding.set(p.id, t);
        if (t - holding.get(p.id) >= cfg.hold_s) {
          done.add(p.id);
          score++;
          const head = body(p, aspect)?.nose || p.keypoints[K.NOSE];
          for (let i = 0; i < 3; i++) bursts.push(makeBurst(head.x, head.y - 0.05, t + i * 0.12, ["#ffd23f", "#4cc9f0", "#f15bb5"][i], r));
          events.push({ type: "pose", by: p.id, pose });
        }
      }
      const present = people.filter((p) => body(p, aspect));
      const allDone = present.length > 0 && present.every((p) => done.has(p.id));
      if (allDone || t - roundStart >= cfg.round_s) {
        if (allDone) events.push({ type: "round", pose });
        pauseUntil = t + (allDone ? cfg.pause_s : 0.3);
      }
      bursts = liveBursts(bursts, t);
      return events;
    },

    drawUnder() {},
    drawOver(ctx, W, H, t, people = []) {
      drawBursts(ctx, W, H, bursts, t);
      // Green ring around the heads of kids who did it this round.
      ctx.save();
      ctx.lineWidth = H * 0.008; ctx.strokeStyle = "#3bceac";
      for (const p of people) {
        if (!done.has(p.id)) continue;
        const b = body(p);
        if (!b) continue;
        ctx.beginPath(); ctx.arc(b.nose.x * W, b.nose.y * H, b.torso * H * 0.45, 0, Math.PI * 2); ctx.stroke();
      }
      ctx.restore();
      if (!pose) return;
      // The pose card, top left: a stick figure and its name.
      const cw = H * 0.3, ch = H * 0.38, cx = H * 0.03, cy = H * 0.03;
      ctx.save();
      ctx.fillStyle = "rgba(18,32,58,.82)";
      roundRect(ctx, cx, cy, cw, ch, H * 0.03); ctx.fill();
      const pulse = 1 + 0.05 * Math.sin(t * 6);
      drawStickPose(ctx, pose, cx + cw / 2, cy + ch * 0.47, ch * 0.62 * pulse);
      ctx.restore();
      const label = pauseUntil >= 0 && done.size ? "¡Muy bien!" : POSES[pose].label;
      bigText(ctx, label, W / 2, H * 0.1, H * 0.085, pauseUntil >= 0 && done.size ? "#3bceac" : "#ffd23f");
      // Time left in the round, as a shrinking bar under the label.
      const left = Math.max(0, 1 - (t - roundStart) / cfg.round_s);
      ctx.save();
      ctx.fillStyle = "rgba(255,255,255,.85)";
      ctx.fillRect(W / 2 - W * 0.15, H * 0.165, W * 0.3 * left, H * 0.012);
      ctx.restore();
    },
  };
}

function roundRect(ctx, x, y, w, h, r) {
  ctx.beginPath();
  ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
}

// Stick figures for the pose card, as [x, y] in a unit box (y down): head, then arm end points.
const FIG = {
  arms_up: { l: [[-0.22, -0.2], [-0.3, -0.5]], r: [[0.22, -0.2], [0.3, -0.5]] },
  star: { l: [[-0.3, -0.04], [-0.55, -0.06]], r: [[0.3, -0.04], [0.55, -0.06]] },
  one_up: { l: [[-0.22, -0.2], [-0.3, -0.5]], r: [[0.16, 0.12], [0.18, 0.3]] },
  head: { l: [[-0.3, -0.14], [-0.08, -0.36]], r: [[0.3, -0.14], [0.08, -0.36]] },
  hips: { l: [[-0.28, 0.08], [-0.13, 0.22]], r: [[0.28, 0.08], [0.13, 0.22]] },
};

export function drawStickPose(ctx, pose, x, y, size) {
  const f = FIG[pose];
  const P = ([px, py]) => [x + px * size, y + py * size];
  ctx.save();
  ctx.strokeStyle = "#ffd23f"; ctx.fillStyle = "#ffd23f";
  ctx.lineWidth = size * 0.07; ctx.lineCap = "round"; ctx.lineJoin = "round";
  const line = (...pts) => { ctx.beginPath(); pts.map(P).forEach(([a, b], i) => (i ? ctx.lineTo(a, b) : ctx.moveTo(a, b))); ctx.stroke(); };
  line([0, -0.06], [0, 0.22]);                      // body
  line([-0.12, 0.5], [0, 0.22], [0.12, 0.5]);       // legs
  line(...[f.l[1], f.l[0], [0, -0.04], f.r[0], f.r[1]]); // arms through the shoulders
  ctx.beginPath(); ctx.arc(...P([0, -0.2]), size * 0.11, 0, Math.PI * 2); ctx.fill(); // head
  ctx.restore();
}
