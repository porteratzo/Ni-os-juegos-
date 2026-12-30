// The birthday picture frame (D33): a themed border around the whole screen with an open middle, and the
// names on its ribbon. It is drawn in front of the video, so it needs no people cut-out.
// Art: frontend/display/frames/*.svg (scripts/make_party_art.py). The one shown at start and the text:
// party.json. All three can be switched while the game runs, by key or by card (D34).
import { birthdayText } from "./birthday.js";

export const FRAMES = ["puppies", "heroes", "cake"];

/** One line for the ribbon: party.json "frame_text" if given, else the birthday title and names. */
export function frameText(party) {
  if (party.frame_text) return party.frame_text;
  const { line1, line2 } = birthdayText(party);
  return `${line1} ${line2}`;
}

/** Imported frames (D35) as {id, name, url}. */
export const packFrames = (pack) => pack.frames.map((f) => ({ ...f, url: `/private-art/_pack/frames/${f.id}.png` }));

/** What the TV says when the background changes. */
export const FRAME_LABELS = { puppies: "Marco: perritos", heroes: "Marco: superhéroes", cake: "Marco: pastel" };

/** The frame to start with: the wanted one, null for "off", or the first one if the name is unknown. */
export function frameName(wanted, names = FRAMES) {
  if (wanted === "off") return null;
  if (names.includes(wanted)) return wanted;
  if (wanted) console.warn(`unknown frame "${wanted}", using ${FRAMES[0]}; try ${names.join(", ")}`);
  return FRAMES[0];
}

/** The background in use: a frame name, or null for none (D34). The full scenes join this list later (D30). */
export function createFrameChoice(start, names = FRAMES) {
  const cycle = [null, ...names];
  let current = start, last = start || FRAMES[0];
  const set = (name) => { current = name; if (name) last = name; return name; };
  return {
    get current() { return current; },
    /** Key N: off, then each frame in turn, then off again. */
    next() { return set(cycle[(cycle.indexOf(current) + 1) % cycle.length]); },
    /** Key L: off, or back to the last frame used. */
    toggle() { return set(current ? null : last); },
    /** A card: that frame, or off if it is already on. */
    card(name) { return set(current === name ? null : name); },
  };
}

/** Is the chosen frame on screen? In every photo and in the live view, but not where it would cover the
 *  floor tiles of the costume pick or a game. */
export function frameVisible({ on, mode, photoMoment }) {
  return on && (photoMoment || mode === "live" || mode === "result");
}

/** Middle of the ribbon, as fractions of the screen: y and slope at x (same curve as ribbon() in
 *  scripts/make_party_art.py). */
export function ribbonAt(x) {
  const u = (x - 0.5) / 0.306;
  return { y: 0.0685 + 0.0195 * u * u, slope: (2 * 0.0195 * u) / 0.306 };
}

/** An imported frame has a straight ribbon, x 380-1540 and y 35-145 of 1920x1080 (backend art_pack.py). */
export const straightRibbon = () => ({ y: 90 / 1080, slope: 0 });

function drawNames(ctx, W, H, text, ribbon) {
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
    const { y, slope } = ribbon(x / W);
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

/** Loads the art once (`url`: an imported frame); draw() then copies a ready-made picture, so it costs almost nothing per frame. */
export async function loadFrame(name, text, url = null) {
  const img = new Image();
  img.src = url || `/static/display/frames/${name}.svg`;
  await img.decode();
  let ready = null;
  return {
    name,
    draw(ctx, W, H) {
      if (!ready || ready.width !== W || ready.height !== H) {
        ready = Object.assign(document.createElement("canvas"), { width: W, height: H });
        const c = ready.getContext("2d");
        c.drawImage(img, 0, 0, W, H);
        drawNames(c, W, H, text, url ? straightRibbon : ribbonAt);
      }
      ctx.drawImage(ready, 0, 0);
    },
  };
}
