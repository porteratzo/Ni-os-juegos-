// When a command card in view becomes a command (Q16 -> D31): hold it for 1 second while a ring fills,
// then it must leave the picture before it works again. During a countdown or a game only the stop card
// works. Reading the cards is the vision service's job (backend/kidsar/tags/cards.py, header.cards).
//
// createCardTrigger is pure (frontend/tests/cards.test.mjs); drawCardRing needs a canvas.

export const CARD_CFG = { holdS: 1, gapS: 0.5 };

/** Show modes in which a card works. Stricter than the keys: only "cancel" during countdowns and games. */
export function cardAllowed(name, mode, when) {
  if (name !== "cancel" && mode !== "live" && mode !== "result") return false;
  return (when[name] || []).includes(mode);
}

/**
 * @param {object} o
 * @param {(name: string) => void} o.onFire
 * @param {(name: string) => boolean} o.allowed   may this card start its command right now?
 */
export function createCardTrigger({ onFire, allowed, cfg = CARD_CFG }) {
  let held = null; // { tag, since }
  let lastT = null;
  const spent = new Map(); // tag -> last time seen; must leave the picture for gapS before it works again
  const size = (c) => Math.abs(c.corners[0][0] - c.corners[2][0]) + Math.abs(c.corners[0][1] - c.corners[2][1]);

  return {
    /** Advance to time t (seconds) with the cards in view. Returns what to draw:
     *  null, or {card, progress 0..1, blocked}. */
    update(t, cards = []) {
      if (lastT !== null && t - lastT > cfg.gapS) held = null; // the video stalled: start the hold again
      lastT = t;
      for (const [tag, seen] of spent) if (t - seen > cfg.gapS) spent.delete(tag);
      for (const c of cards) if (spent.has(c.tag)) spent.set(c.tag, t);
      // One card at a time: the one being held, else the one closest to the camera.
      const usable = cards.filter((c) => !spent.has(c.tag));
      const card = usable.find((c) => held && c.tag === held.tag) || usable.sort((a, b) => size(b) - size(a))[0];
      if (!card) { held = null; return null; }
      const blocked = !allowed(card.name);
      if (!held || held.tag !== card.tag || held.blocked !== blocked) held = { tag: card.tag, since: t, blocked };
      const progress = Math.min(1, (t - held.since) / cfg.holdS);
      if (progress >= 1) {
        // A blocked card is spent too: one left in view must not start by itself when a game ends.
        spent.set(card.tag, t);
        held = null;
        if (!blocked) onFire(card.name);
      }
      return { card, progress, blocked };
    },
  };
}

/** Ring around the card (grey "Ahora no" when the card cannot be used now). */
export function drawCardRing(ctx, W, H, state, mirror) {
  if (!state) return;
  const pts = state.card.corners.map(([x, y]) => [(mirror ? 1 - x : x) * W, y * H]);
  const cx = pts.reduce((s, p) => s + p[0], 0) / 4, cy = pts.reduce((s, p) => s + p[1], 0) / 4;
  const r = Math.max(H * 0.07, 1.25 * Math.max(...pts.map(([x, y]) => Math.hypot(x - cx, y - cy))));
  ctx.save();
  ctx.lineWidth = H * 0.022; ctx.lineCap = "round";
  ctx.strokeStyle = "rgba(18,32,58,.75)";
  ctx.beginPath(); ctx.arc(cx, cy, r, 0, Math.PI * 2); ctx.stroke();
  if (state.blocked) {
    ctx.font = `800 ${H * 0.045}px system-ui, sans-serif`;
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.lineWidth = H * 0.01; ctx.strokeStyle = "#12203a"; ctx.fillStyle = "#fff";
    ctx.strokeText("Ahora no", cx, cy); ctx.fillText("Ahora no", cx, cy);
  } else {
    ctx.strokeStyle = "#ffd23f";
    ctx.beginPath(); ctx.arc(cx, cy, r, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * state.progress); ctx.stroke();
  }
  ctx.restore();
}
