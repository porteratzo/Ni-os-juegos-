// Party show state machine (ARCHITECTURE.md 5.5): live -> costume pick -> live,
// live -> birthday (countdown, animation, photo) -> photo result -> live.
//
// No DOM here: time, people and side effects come in as arguments, so the flow is unit-tested in
// Node (frontend/tests/show.test.mjs). main.js wires it to the canvas, the keyboard and fetch.
//
// Keys: the Q6 proposal in display/keymap.js, on with ?keys=q6 until Q6 is decided. Also:
// window.kidsar.show.pick() / .birthday() / .cancel() in the console, or ?demo=pick / ?demo=birthday.
import { countdownState, drawCountdown } from "./countdown.js";
import { birthdayText, drawBirthday, makeBirthday } from "./birthday.js";
import { floorMap, screenQuad } from "./floor.js";
import { drawPicker, pageNames, pick, standing } from "./picker.js";

export const PICK_SECONDS = 5;
const RESULT_SECONDS = { ready: 20, saved: 4, failed: 4 };

/**
 * @param {object} o
 * @param {object} o.party            party.json
 * @param {string[]} o.names          costume names, in order
 * @param {(names: string[]) => Map<string, any>} [o.thumbs]  thumbnails by name (images)
 * @param {(choice: Map<number, string>) => void} o.onAssign  costume per kid id after a pick
 * @param {() => Promise<object>} o.snapshot  takes the photo; resolves to {id, status, url}
 * @param {(id: string) => Promise<object>} [o.waitForLink]   resolves to the final photo status
 * @param {(go: boolean) => void} [o.beep]
 * @param {() => boolean} [o.framed]   is a picture frame on? It then carries the names in the birthday photo
 */
export function createShow({ party, names, thumbs = () => new Map(), onAssign, snapshot, waitForLink, beep = () => {}, framed = () => true }) {
  let mode = "live";
  let start = 0, page = 0, lastNumber = -1;
  let plan = null, photoTaken = false, photo = null, resultUntil = 0, flashAt = -1, photoMode = null;
  let occupied = new Map();
  let photoCd = 3; // countdown of the current photo
  const text = birthdayText(party);
  const cd = party.countdown_s ?? 3, anim = party.animation_s ?? 6, photoAt = party.photo_at_s ?? anim - 1;
  let shooting = false; // this frame is the photo (snap() only)
  let now = 0;
  let pending = null; // set by startX(), turned into a start time on the next update()

  function tickBeep(st) {
    if (st.done || st.number === lastNumber) return;
    lastNumber = st.number;
    beep(false);
  }

  const api = {
    get mode() { return mode; },
    get active() { return mode !== "live"; },
    get starting() { return pending !== null; },
    get photo() { return photo; },
    pick(p = page) { pending = { mode: "pick", page: p }; },
    birthday() { pending = { mode: "birthday" }; },
    /** True while a photo is being framed or taken: the whole countdown of snap(), and the end of the
     *  birthday animation, once its title has made room (birthday.js titlePlacement). */
    get photoMoment() { return mode === "photo" || shooting || (mode === "birthday" && now - start - cd >= photoAt - 0.5); },
    /** Photo any time (D23): countdown, then a photo of the live picture, then the result. A card asks
     *  for a longer countdown, so whoever holds it can join the picture. */
    snap(seconds = cd) { pending = { mode: "photo", seconds }; },
    nextPage() { page = pageNames(names, page + 1).page; },
    cancel() { mode = "live"; pending = null; },

    /** Advance to time t (seconds). people are in screen coordinates. Returns true when the frame
     *  that is about to be drawn should be photographed (call snapshot after drawing it). */
    update(t, people, header, mirror) {
      shooting = false;
      now = t;
      if (pending) {
        mode = pending.mode; start = t; lastNumber = -1;
        if (mode === "pick") page = pageNames(names, pending.page).page;
        if (mode === "birthday") { plan = makeBirthday(anim, 7, photoAt); photoTaken = false; photo = null; flashAt = -1; }
        if (mode === "photo") { photoCd = pending.seconds; photoTaken = false; photo = null; flashAt = -1; }
        if (mode === "photo" || mode === "birthday") photoMode = mode;
        pending = null;
      }
      const map = floorMap(screenQuad(header && header.floor, mirror));
      if (mode === "pick") {
        occupied = standing(people, map);
        const st = countdownState(PICK_SECONDS, start, t);
        tickBeep(st);
        if (st.done) {
          beep(true);
          onAssign(pick(people, map, pageNames(names, page).names));
          mode = "live";
        }
        return false;
      }
      if (mode === "birthday") {
        const st = countdownState(cd, start, t);
        if (!st.done) { tickBeep(st); return false; }
        const a = t - start - cd;
        if (lastNumber !== 0) { lastNumber = 0; beep(true); }
        if (!photoTaken && a >= photoAt) {
          photoTaken = true;
          flashAt = t;
          return true;
        }
        if (a >= anim) {
          mode = "result";
          if (!photo) resultUntil = Infinity; // until capture() knows how the photo went
        }
        return false;
      }
      if (mode === "photo") {
        const st = countdownState(photoCd, start, t);
        if (!st.done) { tickBeep(st); return false; }
        if (!photoTaken) {
          photoTaken = true;
          shooting = true;
          flashAt = t;
          beep(true);
          mode = "result";
          if (!photo) resultUntil = Infinity;
          return true;
        }
        return false;
      }
      if (mode === "result" && t >= resultUntil) mode = "live";
      return false;
    },

    /** Call after drawing the frame update() asked to photograph. */
    async capture(t) {
      try {
        photo = await snapshot();
        if (photo.status === "uploading" && waitForLink) photo = await waitForLink(photo.id);
      } catch (e) {
        photo = { status: "failed", error: String(e) };
      }
      const keep = RESULT_SECONDS[photo.status] ?? 4;
      // Birthday: shown from the end of the animation. Photo key: from when the photo was taken.
      resultUntil = Math.max(t, photoMode === "photo" ? start + photoCd : start + cd + anim) + keep;
      return photo;
    },

    /** Under the costumes: the floor tiles. */
    drawUnder(ctx, W, H, t, header, mirror) {
      if (mode !== "pick") return;
      const map = floorMap(screenQuad(header && header.floor, mirror));
      const shown = pageNames(names, page).names;
      drawPicker(ctx, W, H, map, shown, thumbs(shown), occupied, t); // thumbs looked up per frame: they may still be loading
    },

    /** Over the costumes: countdown, animation. (The photo result is drawn by drawResult so it
     *  never ends up in the photo itself.) */
    drawOver(ctx, W, H, t) {
      if (mode === "pick") drawCountdown(ctx, W, H, countdownState(PICK_SECONDS, start, t), { y: 0.3 });
      if (mode === "photo") drawCountdown(ctx, W, H, countdownState(photoCd, start, t));
      if (mode === "birthday") {
        const st = countdownState(cd, start, t);
        if (!st.done) drawCountdown(ctx, W, H, st);
        else drawBirthday(ctx, W, H, plan, t - start - cd, text, framed());
      }
    },

    /** Flash after the photo, and the photo result (QR or "saved"). */
    drawResult(ctx, W, H, t, qrImage) {
      if (flashAt >= 0 && t - flashAt < 0.4) {
        ctx.save(); ctx.globalAlpha = 1 - (t - flashAt) / 0.4; ctx.fillStyle = "#fff"; ctx.fillRect(0, 0, W, H); ctx.restore();
      }
      if (mode !== "result" || !photo) return;
      ctx.save();
      ctx.fillStyle = "rgba(18,32,58,.82)";
      const bw = W * 0.5, bh = H * (qrImage ? 0.62 : 0.2), bx = (W - bw) / 2, by = (H - bh) / 2;
      ctx.fillRect(bx, by, bw, bh);
      ctx.fillStyle = "#fff"; ctx.textAlign = "center"; ctx.textBaseline = "middle";
      ctx.font = `800 ${H * 0.05}px system-ui, sans-serif`;
      if (qrImage) {
        const q = bh * 0.7;
        ctx.drawImage(qrImage, W / 2 - q / 2, by + bh * 0.06, q, q);
        ctx.fillText("Escanea para descargar tu foto", W / 2, by + bh * 0.88);
      } else {
        ctx.fillText(photo.status === "failed" ? "No se pudo guardar la foto" : "¡Foto guardada!", W / 2, H / 2);
      }
      ctx.restore();
    },
  };
  return api;
}
