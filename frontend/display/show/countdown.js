// Shared countdown (party show, ARCHITECTURE.md 5.5): big numbers and a beep per second.
// Logic is pure (unit-tested); drawCountdown/beep need a browser.

/** A countdown of `seconds` that started at `start` (seconds). */
export function countdownState(seconds, start, now) {
  const elapsed = Math.max(0, now - start);
  const done = elapsed >= seconds;
  const number = done ? 0 : Math.ceil(seconds - elapsed); // 5, 4, ... 1, then done
  const frac = done ? 1 : elapsed - Math.floor(elapsed); // 0 -> 1 within each second
  return { number, frac, done, elapsed };
}

/** Big pulsing number in the middle of the screen. */
export function drawCountdown(ctx, W, H, st, { y = 0.42, color = "#ffd23f" } = {}) {
  if (st.done) return;
  const size = H * (0.42 - 0.12 * st.frac);
  ctx.save();
  ctx.globalAlpha = 1 - 0.5 * st.frac;
  ctx.font = `900 ${size}px system-ui, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.lineWidth = size * 0.08;
  ctx.strokeStyle = "#12203a";
  ctx.strokeText(String(st.number), W / 2, H * y);
  ctx.fillStyle = color;
  ctx.fillText(String(st.number), W / 2, H * y);
  ctx.restore();
}

let audio = null;
/** Short beep; the last one (go = true) is higher and longer. Silent if audio is unavailable. */
export function beep(go = false) {
  try {
    audio = audio || new AudioContext();
    const o = audio.createOscillator(), g = audio.createGain();
    o.frequency.value = go ? 1320 : 880;
    const t = audio.currentTime, len = go ? 0.45 : 0.15;
    g.gain.setValueAtTime(0.25, t);
    g.gain.exponentialRampToValueAtTime(0.001, t + len);
    o.connect(g).connect(audio.destination);
    o.start(t);
    o.stop(t + len);
  } catch (e) { /* no audio device: the countdown still works */ }
}
