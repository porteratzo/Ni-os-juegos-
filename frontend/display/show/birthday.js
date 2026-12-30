// Birthday animation (M6): "¡Feliz cumpleaños Antonio y Alex!" bouncing in over the live video,
// with confetti, balloons and fireworks. Text comes from party.json, not code.
//
// Particles are generated from a seeded random function, so the animation is the same every time
// and tests can check it without a browser.

const COLORS = ["#ff4d6d", "#ffd23f", "#3bceac", "#4cc9f0", "#9b5de5", "#f15bb5", "#00bbf9"];

export function birthdayText(cfg) {
  const names = cfg.names || [];
  const who = names.length > 1 ? `${names.slice(0, -1).join(", ")} y ${names[names.length - 1]}` : names[0] || "";
  return { line1: cfg.title || "¡Feliz cumpleaños", line2: who ? `${who}!` : "!" };
}

/** Small deterministic PRNG (mulberry32). */
export function rng(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/** Builds the particle plan for one animation of `duration` seconds. */
/** `photoAt`: when the photo is taken; the title moves up out of the faces' way just before. */
export function makeBirthday(duration = 6, seed = 7, photoAt = duration - 1) {
  const r = rng(seed);
  const pick = () => COLORS[Math.floor(r() * COLORS.length)];
  const confetti = Array.from({ length: 160 }, () => ({
    x: r(), delay: r() * 0.8, speed: 0.18 + r() * 0.25, sway: r() * Math.PI * 2,
    size: 0.006 + r() * 0.008, spin: (r() - 0.5) * 12, color: pick(),
  }));
  // Balloons rise along the sides only, so they never cover a kid's face in the photo.
  const balloons = Array.from({ length: 8 }, (_, i) => ({
    x: (i < 4 ? 0.03 + i * 0.05 : 0.82 + (i - 4) * 0.05) + (r() - 0.5) * 0.02, delay: 0.3 + r() * 1.5, speed: 0.16 + r() * 0.08,
    size: 0.045 + r() * 0.02, color: pick(), sway: r() * Math.PI * 2,
  }));
  const fireworks = Array.from({ length: 6 }, () => ({
    x: 0.12 + r() * 0.76, y: 0.12 + r() * 0.3, at: 0.6 + r() * (duration - 1.8),
    color: pick(), sparks: 28,
  }));
  return { duration, photoAt, confetti, balloons, fireworks };
}

/** Title placement: big in the middle-top, then (0.8 s before the photo) it shrinks away, because the
 *  picture frame carries the names in the photo (frame.js). With no frame (`framed` false) it becomes a
 *  small banner at the top instead. Returns {y, k} (y as screen fraction). */
export function titlePlacement(t, photoAt, framed = true) {
  const k = titleScale(t);
  const p = Math.min(1, Math.max(0, (t - (photoAt - 0.8)) / 0.6));
  const e = p * p * (3 - 2 * p); // smoothstep
  return { y: 0.2 + (0.075 - 0.2) * e, k: k * (1 - (framed ? 1 : 0.5) * e) };
}

/** Title scale over time: pops in (overshoot) during the first 0.8 s, then gently pulses. */
export function titleScale(t) {
  if (t <= 0) return 0;
  if (t < 0.8) {
    const p = t / 0.8, c1 = 1.70158, c3 = c1 + 1; // easeOutBack
    return 1 + c3 * (p - 1) ** 3 + c1 * (p - 1) ** 2;
  }
  return 1 + 0.04 * Math.sin((t - 0.8) * 4);
}

/** Draw frame `t` seconds into the animation. */
export function drawBirthday(ctx, W, H, plan, t, text, framed = true) {
  ctx.save();
  // Fireworks behind everything else.
  for (const f of plan.fireworks) {
    const a = t - f.at;
    if (a < 0 || a > 1.2) continue;
    const radius = Math.min(W, H) * 0.16 * Math.sqrt(a / 1.2);
    ctx.globalAlpha = 1 - a / 1.2;
    ctx.fillStyle = f.color;
    for (let i = 0; i < f.sparks; i++) {
      const ang = (i / f.sparks) * Math.PI * 2;
      const x = f.x * W + Math.cos(ang) * radius, y = f.y * H + Math.sin(ang) * radius + a * a * H * 0.05;
      ctx.beginPath(); ctx.arc(x, y, Math.max(2, H * 0.005), 0, Math.PI * 2); ctx.fill();
    }
  }
  ctx.globalAlpha = 1;
  // Balloons rise from below the screen.
  for (const b of plan.balloons) {
    const a = t - b.delay;
    if (a < 0) continue;
    const y = 1.1 - a * b.speed, x = b.x + Math.sin(a * 1.5 + b.sway) * 0.015;
    const rx = b.size * H, ry = rx * 1.25;
    ctx.strokeStyle = "rgba(255,255,255,.7)"; ctx.lineWidth = 2;
    ctx.beginPath(); ctx.moveTo(x * W, y * H + ry); ctx.lineTo(x * W, y * H + ry * 3); ctx.stroke();
    ctx.fillStyle = b.color;
    ctx.beginPath(); ctx.ellipse(x * W, y * H, rx, ry, 0, 0, Math.PI * 2); ctx.fill();
    ctx.fillStyle = "rgba(255,255,255,.45)";
    ctx.beginPath(); ctx.ellipse(x * W - rx * 0.35, y * H - ry * 0.35, rx * 0.22, ry * 0.3, -0.5, 0, Math.PI * 2); ctx.fill();
  }
  // Confetti falls from the top.
  for (const c of plan.confetti) {
    const a = t - c.delay;
    if (a < 0) continue;
    const y = -0.05 + a * c.speed, x = c.x + Math.sin(a * 2 + c.sway) * 0.02;
    if (y > 1.05) continue;
    const s = c.size * W;
    ctx.save();
    ctx.translate(x * W, y * H); ctx.rotate(a * c.spin);
    ctx.fillStyle = c.color; ctx.fillRect(-s / 2, -s / 4, s, s / 2);
    ctx.restore();
  }
  // Title.
  const { y: ty, k } = titlePlacement(t, plan.photoAt, framed);
  if (k > 0) {
    ctx.translate(W / 2, H * ty);
    ctx.scale(k, k);
    ctx.textAlign = "center"; ctx.textBaseline = "middle";
    const lines = [[text.line1, H * 0.11, 0], [text.line2, H * 0.13, H * 0.14]];
    for (const [s, size, dy] of lines) {
      ctx.font = `900 ${size}px system-ui, sans-serif`;
      ctx.lineJoin = "round";
      ctx.lineWidth = size * 0.16; ctx.strokeStyle = "#12203a"; ctx.strokeText(s, 0, dy);
      const g = ctx.createLinearGradient(-W * 0.3, 0, W * 0.3, 0);
      g.addColorStop(0, "#ffd23f"); g.addColorStop(0.5, "#ff4d6d"); g.addColorStop(1, "#4cc9f0");
      ctx.fillStyle = g; ctx.fillText(s, 0, dy);
    }
  }
  ctx.restore();
}
