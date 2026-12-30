// The rectangular birthday sign (Q14 -> D29). This is the version along the top edge, in front of the
// video; hanging it behind the kids needs the people cut-out. Text comes from party.json (`sign`).
import { birthdayText } from "./birthday.js";

/** One line for the sign: party.json "sign" if given, else the birthday title and names. */
export function signText(party) {
  if (party.sign) return party.sign;
  const { line1, line2 } = birthdayText(party);
  return `${line1} ${line2}`;
}

/** Is the sign on screen? On when switched on, and always in a photo taken with the photo command. The
 *  birthday animation and the games put their own text there, so it steps aside for them. */
export function signVisible({ on, mode, photoMoment }) {
  if (photoMoment) return true;
  return on && (mode === "live" || mode === "result" || mode === "pick");
}

const FLAGS = ["#ff4d6d", "#ffd23f", "#3bceac", "#4cc9f0", "#9b5de5"];

export function drawSign(ctx, W, H, text) {
  const w = W * 0.64, h = H * 0.13, x = (W - w) / 2, y = H * 0.02;
  ctx.save();
  ctx.fillStyle = "#fff8e7"; ctx.strokeStyle = "#12203a"; ctx.lineWidth = H * 0.007;
  ctx.beginPath(); ctx.roundRect(x, y, w, h, H * 0.018); ctx.fill(); ctx.stroke();
  // A row of little flags inside the lower edge.
  const n = 24, fw = (w - H * 0.04) / n;
  for (let i = 0; i < n; i++) {
    const fx = x + H * 0.02 + i * fw, fy = y + h - H * 0.032;
    ctx.fillStyle = FLAGS[i % FLAGS.length];
    ctx.beginPath(); ctx.moveTo(fx, fy); ctx.lineTo(fx + fw, fy); ctx.lineTo(fx + fw / 2, fy + H * 0.024); ctx.closePath(); ctx.fill();
  }
  ctx.textAlign = "center"; ctx.textBaseline = "middle";
  let size = H * 0.068;
  const font = () => { ctx.font = `900 ${size}px system-ui, sans-serif`; };
  font();
  const tw = ctx.measureText(text).width, max = w * 0.93;
  if (tw > max) { size *= max / tw; font(); } // a longer text shrinks to fit
  ctx.fillStyle = "#12203a";
  ctx.fillText(text, W / 2, y + h * 0.42);
  ctx.restore();
}
