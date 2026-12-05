// Game: "¡Revienta los globos!" (M9). Balloons float up from the bottom; touching one with a hand
// pops it. Cooperative: one shared score, nobody loses, missed balloons just float away.
//
// Pure logic (unit-tested in frontend/tests/games.test.mjs); draw() needs a canvas.
// Coordinates: normalized screen (0..1, already mirrored like the TV). Distances are measured in
// "screen heights" so a balloon is round on a 16:9 TV: dx is scaled by the aspect ratio.
import { K, MIN_CONF } from "../../shared/keypoints.js";
import { rng } from "../show/birthday.js";
import { COLORS, drawBalloon, drawBursts, liveBursts, makeBurst } from "./fx.js";

export const BALLOONS = {
  every_s: 0.55,     // a new balloon this often
  max: 10,           // at most this many on screen
  radius: [0.055, 0.075], // in screen heights; big targets for small arms
  speed: [0.10, 0.17],    // screen heights per second
  reach: 0.04,       // extra hit margin around the balloon, screen heights
};

/** Hand points (wrists) of everybody, in screen coordinates. */
export function hands(people) {
  const out = [];
  for (const p of people) {
    for (const i of [K.LEFT_WRIST, K.RIGHT_WRIST]) {
      const k = p.keypoints[i];
      if (k && k.c >= MIN_CONF) out.push({ x: k.x, y: k.y, id: p.id });
    }
  }
  return out;
}

/** True when hand h touches balloon b. */
export function touches(h, b, aspect, reach = BALLOONS.reach) {
  const dx = (h.x - b.x) * aspect, dy = h.y - b.y;
  return dx * dx + dy * dy <= (b.r + reach) ** 2;
}

export function createBalloons({ seed = 1, cfg = BALLOONS } = {}) {
  const r = rng(seed);
  let balloons = [], bursts = [], nextSpawn = 0, nextId = 1, score = 0, last = null;
  const range = ([a, b]) => a + r() * (b - a);

  function spawn(t) {
    balloons.push({
      id: nextId++, x: 0.08 + r() * 0.84, y: 1.12, r: range(cfg.radius), vy: range(cfg.speed),
      color: COLORS[Math.floor(r() * COLORS.length)], sway: r() * Math.PI * 2, born: t,
    });
  }

  return {
    title: "¡Revienta los globos!",
    hint: "Toca los globos con las manos",
    unit: ["globo", "globos"],
    get score() { return score; },
    get balloons() { return balloons; },

    /** Advance to time t. Returns the events of this step: [{type: "pop", x, y, by}]. */
    update(t, people, { aspect = 16 / 9 } = {}) {
      const dt = last === null ? 0 : Math.min(0.1, t - last); // a stalled tab must not teleport balloons
      last = t;
      if (t >= nextSpawn && balloons.length < cfg.max) { spawn(t); nextSpawn = t + cfg.every_s; }
      for (const b of balloons) {
        b.y -= b.vy * dt;
        b.x += Math.sin(t * 1.3 + b.sway) * 0.012 * dt;
      }
      const events = [];
      const hs = hands(people);
      balloons = balloons.filter((b) => {
        if (b.y < -0.2) return false; // floated away, no penalty
        const h = hs.find((h) => touches(h, b, aspect));
        if (!h) return true;
        score++;
        bursts.push(makeBurst(b.x, b.y, t, b.color, r));
        events.push({ type: "pop", x: b.x, y: b.y, by: h.id });
        return false;
      });
      bursts = liveBursts(bursts, t);
      return events;
    },

    drawUnder() {},
    drawOver(ctx, W, H, t) {
      for (const b of balloons) drawBalloon(ctx, b.x * W, b.y * H, b.r * H, b.color, t * 2 + b.sway);
      drawBursts(ctx, W, H, bursts, t);
    },
  };
}
