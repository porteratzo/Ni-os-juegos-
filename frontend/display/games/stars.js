// Game: "¡Pisa las estrellas!" (M9). Stars appear on the floor (the calibrated play area, D14, or
// the bottom of the picture without calibration); stepping on one collects it and a new one
// appears somewhere else. Cooperative, shared score.
//
// Stars live in floor coordinates (u, v in 0..1) and are drawn through the floor mapping, so they
// look painted on the floor with the right perspective, like the costume tiles. Pure logic.
import { footPoint } from "../show/floor.js";
import { rng } from "../show/birthday.js";
import { COLORS, drawBursts, liveBursts, makeBurst, starPoints } from "./fx.js";

export const STARS = {
  count: 3,      // stars on the floor at once
  radius: 0.08,  // star size: tip to centre, as a fraction of the play area width
  reach: 0.13,   // a foot this close to a star's centre collects it (floor units)
  apart: 0.3,    // new stars keep at least this far from the others
  respawn_s: 0.6,
};

/** Where each kid stands on the floor: [{id, u, v}], kids off the play area left out. */
export function feetOnFloor(people, map) {
  const out = [];
  for (const p of people) {
    const f = footPoint(p);
    if (!f) continue;
    const [u, v] = map.toFloor(f[0], f[1]);
    if (u >= -0.1 && u <= 1.1 && v >= -0.1 && v <= 1.1) out.push({ id: p.id, u, v });
  }
  return out;
}

export function createStars({ seed = 1, cfg = STARS } = {}) {
  const r = rng(seed);
  let stars = [], waiting = [], bursts = [], score = 0;

  function place(t, feet = []) {
    // Try a few spots; prefer one away from other stars and from where kids stand right now,
    // so the next star makes them move.
    let best = null, bestD = -1;
    for (let i = 0; i < 12; i++) {
      const u = 0.12 + r() * 0.76, v = 0.15 + r() * 0.7;
      const others = [...stars, ...feet];
      const d = others.length ? Math.min(...others.map((s) => Math.hypot(s.u - u, s.v - v))) : 1;
      if (d >= cfg.apart) { best = { u, v }; break; }
      if (d > bestD) { bestD = d; best = { u, v }; }
    }
    stars.push({ ...best, born: t, color: COLORS[Math.floor(r() * COLORS.length)], spin: r() * 6 });
  }

  return {
    title: "¡Pisa las estrellas!",
    hint: "Salta encima de las estrellas del piso",
    unit: ["estrella", "estrellas"],
    get score() { return score; },
    get stars() { return stars; },

    /** `map` is the floor mapping (floor.js floorMap) for this frame. */
    update(t, people, { map }) {
      const feet = feetOnFloor(people, map);
      waiting = waiting.filter((at) => (t >= at ? (place(t, feet), false) : true));
      while (stars.length + waiting.length < cfg.count) place(t, feet);
      const events = [];
      stars = stars.filter((s) => {
        if (t - s.born < 0.25) return true; // just appeared: give it a moment
        const f = feet.find((f) => Math.hypot(f.u - s.u, f.v - s.v) <= cfg.reach);
        if (!f) return true;
        score++;
        const [x, y] = map.toScreen(s.u, s.v);
        bursts.push(makeBurst(x, y, t, s.color, r, 24));
        events.push({ type: "star", by: f.id, u: s.u, v: s.v });
        waiting.push(t + cfg.respawn_s);
        return false;
      });
      bursts = liveBursts(bursts, t);
      return events;
    },

    /** Under the kids: the play area outline and the stars, warped onto the floor. */
    drawUnder(ctx, W, H, t, map) {
      ctx.save();
      const edge = [[0, 0], [1, 0], [1, 1], [0, 1]].map(([u, v]) => map.toScreen(u, v));
      ctx.beginPath();
      edge.forEach(([x, y], i) => (i ? ctx.lineTo(x * W, y * H) : ctx.moveTo(x * W, y * H)));
      ctx.closePath();
      ctx.fillStyle = "rgba(18,32,58,.25)"; ctx.fill();
      ctx.setLineDash([H * 0.02, H * 0.015]); ctx.lineWidth = 3; ctx.strokeStyle = "rgba(255,255,255,.6)"; ctx.stroke();
      ctx.setLineDash([]);
      for (const s of stars) {
        const grow = Math.min(1, (t - s.born) / 0.35);
        const k = grow * (1 + 0.08 * Math.sin(t * 5 + s.spin));
        // Sized by the floor's scale at the star (smaller further back), and squashed to half
        // height so it reads as lying on the floor even on a wide, shallow play area.
        const [x, y] = map.toScreen(s.u, s.v), [x2] = map.toScreen(s.u + cfg.radius, s.v);
        const rx = Math.abs(x2 - x) * W * k;
        const pts = starPoints(0, 0, 1, 5, 0.45, -Math.PI / 2 + Math.sin(t * 1.5 + s.spin) * 0.3)
          .map(([a, b]) => [(x * W + a * rx) / W, (y * H + b * rx * 0.5) / H]);
        ctx.beginPath();
        pts.forEach(([x, y], i) => (i ? ctx.lineTo(x * W, y * H) : ctx.moveTo(x * W, y * H)));
        ctx.closePath();
        ctx.shadowColor = s.color; ctx.shadowBlur = H * 0.03;
        ctx.fillStyle = s.color; ctx.fill();
        ctx.shadowBlur = 0; ctx.lineWidth = H * 0.006; ctx.strokeStyle = "#fff"; ctx.stroke();
      }
      ctx.restore();
    },
    drawOver(ctx, W, H, t) { drawBursts(ctx, W, H, bursts, t); },
  };
}
