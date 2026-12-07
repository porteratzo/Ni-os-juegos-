// Who gets a costume this frame, and how opaque. Pure and DOM-free: unit-tested in frontend/tests/presence.test.mjs.
//
// Without this, a kid half out of the frame (or barely seen by the model) made the costume blink on
// and off: the model found them in one frame and not the next. Rules, per tracker ID:
//   - a person counts only with both shoulders and at least `minKeypoints` points seen;
//   - they get a costume after `appearFrames` frames in a row (about 0.1 s), fading in;
//   - when they vanish, the costume stays on their last pose for `graceS`, then fades out over `fadeS`.
// It also decides, with hysteresis, whether a kid is facing away (`away`), so the head piece does not
// flicker between its front and back art.
import { K, MIN_CONF } from "./keypoints.js";

const ok = (p) => p && p.c >= MIN_CONF;

export function qualifies(person, minKeypoints) {
  const kp = person.keypoints;
  return ok(kp[K.LEFT_SHOULDER]) && ok(kp[K.RIGHT_SHOULDER]) && kp.filter(ok).length >= minKeypoints;
}

/** Face confidence: the best of nose and eyes. Low with an ear in view = the back of the head. */
function faceScore(kp) {
  return Math.max(kp[K.NOSE].c, kp[K.LEFT_EYE].c, kp[K.RIGHT_EYE].c);
}

export function createPresence({ appearFrames = 3, graceS = 0.25, fadeS = 0.25, fadeInS = 0.15,
                                 minKeypoints = 6, awayBelow = 0.2, frontAbove = 0.4 } = {}) {
  const state = new Map(); // id -> { streak, shownAt, lastSeen, last, away }

  function update(people, t) {
    const seen = new Set();
    for (const p of people) {
      if (!qualifies(p, minKeypoints)) continue;
      seen.add(p.id);
      const s = state.get(p.id) || { streak: 0, shownAt: null, away: false };
      const kp = p.keypoints, face = faceScore(kp), ear = ok(kp[K.LEFT_EAR]) || ok(kp[K.RIGHT_EAR]);
      if (!s.away && face < awayBelow && ear) s.away = true;
      else if (s.away && face > frontAbove) s.away = false;
      s.streak += 1;
      s.lastSeen = t;
      s.last = { ...p, away: s.away };
      if (s.shownAt === null && s.streak >= appearFrames) s.shownAt = t;
      state.set(p.id, s);
    }
    const out = [];
    for (const [id, s] of state) {
      if (!seen.has(id)) s.streak = 0;
      if (s.shownAt === null) {
        if (!seen.has(id)) state.delete(id);
        continue;
      }
      const gone = t - s.lastSeen;
      if (gone > graceS + fadeS) { state.delete(id); continue; }
      const fadeOut = gone <= graceS ? 1 : 1 - (gone - graceS) / fadeS;
      const fadeIn = fadeInS > 0 ? Math.min(1, (t - s.shownAt) / fadeInS) : 1;
      out.push({ ...s.last, alpha: Math.max(0, Math.min(fadeIn, fadeOut)) });
    }
    return out;
  }

  return { update };
}
