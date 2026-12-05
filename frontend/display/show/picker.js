// Floor costume picker (M5, ARCHITECTURE.md D11): costumes as tiles on the floor, each kid gets
// the tile under their feet when the countdown ends. Pure logic; drawing is in drawPicker.
import { footPoint, tileAt, tileCorners } from "./floor.js";

export const COLS = 3, ROWS = 2, PAGE = COLS * ROWS;

/** Costume names on page `page` (6 per page, D11). */
export function pageNames(names, page) {
  const pages = Math.max(1, Math.ceil(names.length / PAGE));
  const p = ((page % pages) + pages) % pages;
  return { page: p, pages, names: names.slice(p * PAGE, p * PAGE + PAGE) };
}

/** Which tile each kid stands on now: Map(person id -> tile index). Kids off the floor are left out. */
export function standing(people, map) {
  const out = new Map();
  for (const p of people) {
    const f = footPoint(p);
    if (!f) continue;
    const [u, v] = map.toFloor(f[0], f[1]);
    const i = tileAt(u, v, COLS, ROWS);
    if (i >= 0) out.set(p.id, i);
  }
  return out;
}

/** Final pick: Map(person id -> costume name) for kids on a tile that has a costume. Kids on no
 *  tile, or on an empty tile, are not in the map and keep what they wear (ARCHITECTURE.md §11). */
export function pick(people, map, names) {
  const out = new Map();
  for (const [id, i] of standing(people, map)) if (i < names.length) out.set(id, names[i]);
  return out;
}

/** Tiles drawn on the floor, a highlight on tiles with a kid on them. W/H in pixels. */
export function drawPicker(ctx, W, H, map, names, thumbs, occupied, t) {
  ctx.save();
  for (let i = 0; i < PAGE; i++) {
    const pts = tileCorners(map, i, COLS, ROWS).map(([x, y]) => [x * W, y * H]);
    const on = [...occupied.values()].includes(i);
    ctx.beginPath();
    pts.forEach(([x, y], j) => (j ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.closePath();
    ctx.fillStyle = i < names.length ? (on ? "rgba(255,210,63,.55)" : "rgba(18,32,58,.45)") : "rgba(18,32,58,.15)";
    ctx.fill();
    ctx.lineWidth = on ? 8 + 3 * Math.sin(t * 10) : 4;
    ctx.strokeStyle = on ? "#ffd23f" : "rgba(255,255,255,.8)";
    ctx.stroke();
    const img = thumbs.get(names[i]);
    if (!img) continue;
    // Thumbnail centred in the tile, sized to the tile's on-screen width (a flat, readable icon).
    const cx = pts.reduce((s, p) => s + p[0], 0) / 4, cy = pts.reduce((s, p) => s + p[1], 0) / 4;
    const w = Math.min(Math.abs(pts[1][0] - pts[0][0]), Math.abs(pts[2][0] - pts[3][0])) * 0.7;
    const h = Math.min(w * (img.height / img.width), Math.abs(pts[3][1] - pts[0][1]) * 0.85);
    const ww = h * (img.width / img.height);
    ctx.drawImage(img, cx - ww / 2, cy - h / 2, ww, h);
  }
  ctx.restore();
}
