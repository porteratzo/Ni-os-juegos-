// Keeps a costume's own lower pieces (body, cape, boots) out of the openings in its head piece.
//
// Pieces draw in manifest order, body first and hood last. When somebody leans forward their head sits
// in front of their chest, so the body piece ended up under the hood's face hole and hid the face. The
// openings are read from the image itself, so every costume (and imported pack) gets this for free.

const GRID = 96;          // openings are traced on a small copy of the image, this many cells wide
const CLEAR = 40;         // alpha (0-255) below this counts as see-through
const MIN_CELLS = 12;     // ignore specks (a gap between two curls)

/** Closed openings of an image: see-through areas that do not reach its border.
 *  alpha = one 0-255 value per cell, row by row. Returns outlines as lists of [x, y] fractions of the
 *  image size, one cell larger than the opening so that their edge hides under the rim. */
export function findOpenings(alpha, w, h) {
  const seen = new Uint8Array(w * h), out = [];
  for (let start = 0; start < w * h; start++) {
    if (seen[start] || alpha[start] >= CLEAR) continue;
    const rows = new Map(), stack = [start];
    let open = false, cells = 0;
    seen[start] = 1;
    while (stack.length) {
      const i = stack.pop(), x = i % w, y = (i - x) / w;
      cells++;
      const r = rows.get(y);
      if (r) { r[0] = Math.min(r[0], x); r[1] = Math.max(r[1], x); } else rows.set(y, [x, x]);
      if (x === 0 || y === 0 || x === w - 1 || y === h - 1) open = true; // the outside, not a hole
      for (const j of [x > 0 && i - 1, x < w - 1 && i + 1, y > 0 && i - w, y < h - 1 && i + w]) {
        if (j === false || seen[j] || alpha[j] >= CLEAR) continue;
        seen[j] = 1;
        stack.push(j);
      }
    }
    if (open || cells < MIN_CELLS) continue;
    const ys = [...rows.keys()].sort((a, b) => a - b), top = ys[0], bottom = ys[ys.length - 1];
    const left = ys.map((y) => [rows.get(y)[0] - 1, y + 0.5]), right = ys.map((y) => [rows.get(y)[1] + 2, y + 0.5]);
    const cap = (y, r) => [[r[0], y], [r[1] + 1, y]];
    out.push([...cap(top - 1, rows.get(top)), ...right, ...cap(bottom + 2, rows.get(bottom)).reverse(), ...left.reverse()]
      .map(([x, y]) => [x / w, y / h]));
  }
  return out;
}

/** Openings of a loaded image (browser only). */
export function imageOpenings(img) {
  const w = GRID, h = Math.max(1, Math.round((GRID * img.height) / img.width));
  const c = document.createElement("canvas");
  c.width = w; c.height = h;
  const ctx = c.getContext("2d", { willReadFrequently: true });
  ctx.drawImage(img, 0, 0, w, h);
  const px = ctx.getImageData(0, 0, w, h).data;
  return findOpenings(Uint8Array.from({ length: w * h }, (_, i) => px[i * 4 + 3]), w, h);
}

/** An opening's outline on screen, for a piece placed with its top edge at `top` (alignOffsetY). */
export function placeOpening(outline, pos, h, top) {
  const cos = Math.cos(pos.angle), sin = Math.sin(pos.angle);
  return outline.map(([fx, fy]) => {
    const x = (fx - 0.5) * pos.width * (pos.flip ? -1 : 1), y = top + fy * h;
    return [pos.x + x * cos - y * sin, pos.y + x * sin + y * cos];
  });
}

/** From here on (until ctx.restore()), draw everywhere except inside these outlines. */
export function clipOutside(ctx, outlines, W, H) {
  for (const pts of outlines) { // one clip each: overlapping outlines must not cancel out
    ctx.beginPath();
    ctx.rect(0, 0, W, H);
    pts.forEach(([x, y], i) => (i ? ctx.lineTo(x, y) : ctx.moveTo(x, y)));
    ctx.closePath();
    ctx.clip("evenodd");
  }
}
