// Shared bits for the games (M9): sparkle bursts, placeholder shapes and sounds.
//
// Placeholder art only: everything is drawn with canvas shapes, so no image files (and no
// character art, D12) are needed. Real art can replace drawBalloon/drawStar later.

export const COLORS = ["#ff4d6d", "#ffd23f", "#3bceac", "#4cc9f0", "#9b5de5", "#f15bb5", "#00bbf9"];

/** A burst of sparks at (x, y) (normalized screen), started at time t (seconds). */
export function makeBurst(x, y, t, color, r, n = 18) {
  const sparks = Array.from({ length: n }, (_, i) => {
    const a = (i / n) * Math.PI * 2 + r() * 0.4;
    return { a, v: 0.25 + r() * 0.35, size: 0.008 + r() * 0.008 };
  });
  return { x, y, t, color, sparks, life: 0.7 };
}

/** Drops bursts that have finished. */
export function liveBursts(bursts, t) {
  return bursts.filter((b) => t - b.t < b.life);
}

export function drawBursts(ctx, W, H, bursts, t) {
  ctx.save();
  for (const b of bursts) {
    const p = (t - b.t) / b.life;
    if (p < 0 || p >= 1) continue;
    ctx.globalAlpha = 1 - p;
    ctx.fillStyle = b.color;
    for (const s of b.sparks) {
      const d = s.v * p * (1 - 0.4 * p); // slows down
      const x = (b.x + Math.cos(s.a) * d * H / W) * W, y = (b.y + Math.sin(s.a) * d + 0.15 * p * p) * H;
      starPath(ctx, x, y, s.size * H * (1 - 0.5 * p), 5);
      ctx.fill();
    }
  }
  ctx.restore();
}

/** A 5-point star path centred at (x, y) in pixels. */
export function starPath(ctx, x, y, r, points = 5, inner = 0.45, rot = -Math.PI / 2) {
  ctx.beginPath();
  for (let i = 0; i < points * 2; i++) {
    const a = rot + (i * Math.PI) / points, rr = i % 2 ? r * inner : r;
    const px = x + Math.cos(a) * rr, py = y + Math.sin(a) * rr;
    i ? ctx.lineTo(px, py) : ctx.moveTo(px, py);
  }
  ctx.closePath();
}

/** Star outline in any coordinates: list of [x, y] (used to warp a star onto the floor). */
export function starPoints(cx, cy, r, points = 5, inner = 0.45, rot = -Math.PI / 2) {
  return Array.from({ length: points * 2 }, (_, i) => {
    const a = rot + (i * Math.PI) / points, rr = i % 2 ? r * inner : r;
    return [cx + Math.cos(a) * rr, cy + Math.sin(a) * rr];
  });
}

/** A balloon with a highlight and a string. (x, y) centre and r radius in pixels. */
export function drawBalloon(ctx, x, y, r, color, wobble = 0) {
  ctx.save();
  ctx.strokeStyle = "rgba(255,255,255,.8)";
  ctx.lineWidth = Math.max(1, r * 0.04);
  ctx.beginPath();
  ctx.moveTo(x, y + r * 1.15);
  ctx.quadraticCurveTo(x + r * 0.3 * Math.sin(wobble), y + r * 1.6, x, y + r * 2.1);
  ctx.stroke();
  ctx.fillStyle = color;
  ctx.beginPath();
  ctx.ellipse(x, y, r * 0.88, r, 0, 0, Math.PI * 2);
  ctx.fill();
  ctx.beginPath(); // knot
  ctx.moveTo(x - r * 0.12, y + r * 1.15); ctx.lineTo(x + r * 0.12, y + r * 1.15); ctx.lineTo(x, y + r * 0.98);
  ctx.fill();
  ctx.fillStyle = "rgba(255,255,255,.45)";
  ctx.beginPath();
  ctx.ellipse(x - r * 0.32, y - r * 0.38, r * 0.18, r * 0.3, -0.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();
}

/** Big outlined text, the same style as the countdown numbers. */
export function bigText(ctx, text, x, y, size, color = "#ffd23f") {
  ctx.save();
  ctx.font = `900 ${size}px system-ui, sans-serif`;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.lineJoin = "round";
  ctx.lineWidth = size * 0.14;
  ctx.strokeStyle = "#12203a";
  ctx.strokeText(text, x, y);
  ctx.fillStyle = color;
  ctx.fillText(text, x, y);
  ctx.restore();
}

let audio = null;
function tone(freqs, len, type = "sine", vol = 0.2) {
  try {
    audio = audio || new AudioContext();
    const t = audio.currentTime;
    const g = audio.createGain();
    g.gain.setValueAtTime(vol, t);
    g.gain.exponentialRampToValueAtTime(0.001, t + len);
    g.connect(audio.destination);
    freqs.forEach((f, i) => {
      const o = audio.createOscillator();
      o.type = type;
      o.frequency.setValueAtTime(f, t + i * 0.07);
      o.connect(g);
      o.start(t + i * 0.07);
      o.stop(t + len);
    });
  } catch (e) { /* no audio device: the game still works */ }
}

/** Game sounds (WebAudio, no files). Silent where audio is unavailable (tests, no speakers). */
export const sfx = {
  pop: () => tone([520, 260], 0.18, "triangle"),
  chime: () => tone([660, 880, 1320], 0.5, "sine", 0.15),
  fanfare: () => tone([523, 659, 784, 1047], 0.9, "triangle", 0.2),
};
