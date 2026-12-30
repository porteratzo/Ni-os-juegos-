// The birthday picture frame (D33): a themed border around the whole screen with an open middle, and the
// names on its ribbon. It is drawn in front of the video, so it needs no people cut-out.
// Art: frontend/display/frames/*.svg (scripts/make_party_art.py). Which one and the text: party.json.
import { birthdayText } from "./birthday.js";

export const FRAMES = ["puppies", "heroes", "cake"];

/** One line for the ribbon: party.json "frame_text" if given, else the birthday title and names. */
export function frameText(party) {
  if (party.frame_text) return party.frame_text;
  const { line1, line2 } = birthdayText(party);
  return `${line1} ${line2}`;
}

/** The frame to use: the wanted one, or the first one if the name is unknown. */
export function frameName(wanted) {
  if (FRAMES.includes(wanted)) return wanted;
  if (wanted) console.warn(`unknown frame "${wanted}", using ${FRAMES[0]}; try ${FRAMES.join(", ")}`);
  return FRAMES[0];
}

/** Is the frame on screen? Always in a photo; otherwise when switched on, except where it would cover
 *  the floor tiles of the costume pick or a game. */
export function frameVisible({ on, mode, photoMoment }) {
  return photoMoment || (on && (mode === "live" || mode === "result"));
}

/** Middle of the ribbon, as fractions of the screen: y and slope at x (same curve as ribbon() in
 *  scripts/make_party_art.py). */
export function ribbonAt(x) {
  const u = (x - 0.5) / 0.306;
  return { y: 0.0685 + 0.0195 * u * u, slope: (2 * 0.0195 * u) / 0.306 };
}

function drawNames(ctx, W, H, text) {
  ctx.textAlign = "center"; ctx.textBaseline = "middle"; ctx.lineJoin = "round";
  let size = H * 0.068;
  const font = () => { ctx.font = `900 ${size}px system-ui, sans-serif`; };
  font();
  const max = W * 0.55, w = ctx.measureText(text).width;
  if (w > max) { size *= max / w; font(); } // a longer text shrinks to fit
  const total = ctx.measureText(text).width;
  const glyphs = [...text].map((ch, i, all) => {
    const before = ctx.measureText(all.slice(0, i).join("")).width; // keeps the font's own spacing
    const x = W / 2 - total / 2 + before + ctx.measureText(ch).width / 2;
    const { y, slope } = ribbonAt(x / W);
    return { ch, x, y: y * H, a: Math.atan((slope * H) / W) };
  });
  ctx.lineWidth = size * 0.2;
  for (const paint of ["strokeText", "fillText"]) { // all outlines first, so none covers a letter
    for (const { ch, x, y, a } of glyphs) {
      ctx.save(); ctx.translate(x, y); ctx.rotate(a);
      ctx.strokeStyle = "#fff"; ctx.fillStyle = "#2b1c3d"; ctx[paint](ch, 0, 0);
      ctx.restore();
    }
  }
}

/** Loads the art once; draw() then copies a ready-made picture, so it costs almost nothing per frame. */
export async function loadFrame(name, text) {
  const img = new Image();
  img.src = `/static/display/frames/${name}.svg`;
  await img.decode();
  let ready = null;
  return {
    name,
    draw(ctx, W, H) {
      if (!ready || ready.width !== W || ready.height !== H) {
        ready = Object.assign(document.createElement("canvas"), { width: W, height: H });
        const c = ready.getContext("2d");
        c.drawImage(img, 0, 0, W, H);
        drawNames(c, W, H, text);
      }
      ctx.drawImage(ready, 0, 0);
    },
  };
}
