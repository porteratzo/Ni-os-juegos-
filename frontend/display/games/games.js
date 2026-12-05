// Games runner (M9, ARCHITECTURE.md §5.7): intro countdown, timed round, "¡Bravo!" result, back
// to live. One game at a time; the costumes stay on while playing.
//
// No DOM here (like show.js): time, people and the floor mapping come in as arguments, so the
// whole flow is unit-tested in Node (frontend/tests/games.test.mjs). main.js wires it up.
//
// Keys are not bound yet (Q6, Q11). Until then: ?demo=balloons | poses | stars in the URL, or
// kidsar.games.start("balloons") / .stop() in the browser console.
import { countdownState, drawCountdown } from "../show/countdown.js";
import { createBalloons } from "./balloons.js";
import { createPoses } from "./poses.js";
import { createStars } from "./stars.js";
import { bigText, sfx as defaultSfx } from "./fx.js";

export const GAMES = { balloons: createBalloons, poses: createPoses, stars: createStars };
export const GAME_CFG = { countdown_s: 3, duration_s: 60, result_s: 6 };

/**
 * @param {object} [o]
 * @param {object} [o.cfg]     timings (GAME_CFG)
 * @param {(go: boolean) => void} [o.beep]  countdown beep
 * @param {object} [o.sfx]     {pop, chime, fanfare}; silent stubs in tests
 * @param {() => number} [o.seed]
 */
export function createGames({ cfg = GAME_CFG, beep = () => {}, sfx = defaultSfx, seed = () => Date.now() } = {}) {
  let mode = "idle", name = null, game = null, start = 0, lastNumber = -1, resultUntil = 0, pending = null;
  let people = [];

  const api = {
    get mode() { return mode; },
    get active() { return mode !== "idle"; },
    get name() { return name; },
    get game() { return game; },
    get score() { return game ? game.score : 0; },
    list: Object.keys(GAMES),

    start(n) {
      if (!GAMES[n]) throw new Error(`unknown game "${n}"; try one of ${Object.keys(GAMES).join(", ")}`);
      pending = n;
    },
    stop() { mode = "idle"; pending = null; },

    /** Advance to time t (seconds). `people` in screen coordinates; ctx = {aspect, map}. */
    update(t, ps, ctx) {
      people = ps;
      if (pending) {
        name = pending; pending = null;
        game = GAMES[name]({ seed: seed() });
        mode = "intro"; start = t; lastNumber = -1;
      }
      if (mode === "intro") {
        const st = countdownState(cfg.countdown_s, start, t);
        if (!st.done) {
          if (st.number !== lastNumber) { lastNumber = st.number; beep(false); }
          return [];
        }
        beep(true);
        mode = "play"; start = t;
      }
      if (mode === "play") {
        if (t - start >= cfg.duration_s) {
          mode = "result"; resultUntil = t + cfg.result_s;
          sfx.fanfare();
          return [{ type: "end", score: game.score }];
        }
        const events = game.update(t, ps, ctx);
        for (const e of events) (e.type === "pop" ? sfx.pop : sfx.chime)();
        return events;
      }
      if (mode === "result" && t >= resultUntil) mode = "idle";
      return [];
    },

    /** Under the costumes (floor games). */
    drawUnder(c, W, H, t, map) {
      if (mode === "play" || mode === "intro") game.drawUnder(c, W, H, t, map);
    },

    /** Over the costumes: the game, the countdown, timer, score, the result. */
    drawOver(c, W, H, t) {
      if (mode === "idle") return;
      if (mode === "intro") {
        bigText(c, game.title, W / 2, H * 0.13, H * 0.09);
        bigText(c, game.hint, W / 2, H * 0.24, H * 0.045, "#fff");
        drawCountdown(c, W, H, countdownState(cfg.countdown_s, start, t), { y: 0.55 });
        return;
      }
      if (mode === "play") {
        game.drawOver(c, W, H, t, people);
        const left = Math.max(0, Math.ceil(cfg.duration_s - (t - start)));
        bigText(c, `★ ${game.score}`, W - H * 0.16, H * 0.08, H * 0.07);
        bigText(c, `${left}`, W - H * 0.16, H * 0.17, H * 0.05, left <= 5 ? "#ff4d6d" : "#fff");
        return;
      }
      // result
      c.save();
      c.fillStyle = "rgba(18,32,58,.7)";
      c.fillRect(0, H * 0.25, W, H * 0.45);
      c.restore();
      const [one, many] = game.unit;
      bigText(c, "¡Bravo!", W / 2, H * 0.37, H * 0.14);
      bigText(c, `${game.score} ${game.score === 1 ? one : many}`, W / 2, H * 0.55, H * 0.09, "#fff");
    },
  };
  return api;
}
