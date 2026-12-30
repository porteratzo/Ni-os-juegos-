// Run: node --test frontend/tests/
import test from "node:test";
import assert from "node:assert/strict";
import { createShow, PICK_SECONDS } from "../display/show/show.js";
import { birthdayText, makeBirthday, titleScale } from "../display/show/birthday.js";
import { countdownState } from "../display/show/countdown.js";
import { pageNames } from "../display/show/picker.js";
import { waitForLink } from "../display/show/photo.js";

const party = { title: "¡Feliz cumpleaños", names: ["Antonio", "Alex"], countdown_s: 3, animation_s: 6, photo_at_s: 5 };
const names = ["a", "b", "c", "d", "e", "f", "g"];

function kid(id, x, y) {
  const kp = Array.from({ length: 17 }, () => ({ x: 0, y: 0, c: 0 }));
  kp[15] = { x: x - 0.02, y, c: 0.9 };
  kp[16] = { x: x + 0.02, y, c: 0.9 };
  return { id, keypoints: kp };
}

// The uncalibrated floor is the bottom 35% of the screen: tiles in rows y 0.65-0.82 and 0.82-0.99.
const header = { floor: null };

function makeShow(extra = {}) {
  const log = { assigned: [], beeps: [], shots: 0 };
  const show = createShow({
    party, names,
    onAssign: (m) => log.assigned.push(m),
    snapshot: async () => { log.shots++; return { id: "x", status: "saved", url: null }; },
    beep: (go) => log.beeps.push(go),
    ...extra,
  });
  return { show, log };
}

test("birthday text joins the names in Spanish", () => {
  assert.deepEqual(birthdayText(party), { line1: "¡Feliz cumpleaños", line2: "Antonio y Alex!" });
  assert.equal(birthdayText({ names: ["Ana", "Bea", "Cris"] }).line2, "Ana, Bea y Cris!");
});

test("countdown counts 3, 2, 1 then done", () => {
  assert.equal(countdownState(3, 10, 10).number, 3);
  assert.equal(countdownState(3, 10, 11.5).number, 2);
  assert.equal(countdownState(3, 10, 12.99).number, 1);
  assert.ok(countdownState(3, 10, 13).done);
});

test("animation is deterministic and the title settles at full size", () => {
  assert.deepEqual(makeBirthday(6, 3), makeBirthday(6, 3));
  assert.equal(titleScale(0), 0);
  assert.ok(Math.abs(titleScale(0.8) - 1) < 1e-9);
  assert.ok(titleScale(0.6) > 1, "overshoots while popping in");
});

test("costume pages hold 6 and wrap", () => {
  assert.deepEqual(pageNames(names, 0).names, ["a", "b", "c", "d", "e", "f"]);
  assert.deepEqual(pageNames(names, 1).names, ["g"]);
  assert.equal(pageNames(names, 2).page, 0);
  assert.equal(pageNames(names, 0).pages, 2);
});

test("floor pick: each kid gets the tile under their feet when the countdown ends", () => {
  const { show, log } = makeShow();
  show.pick();
  const people = [kid(1, 0.15, 0.75), kid(2, 0.85, 0.95), kid(3, 0.5, 0.3)]; // tile 0, tile 5, off the floor
  show.update(100, people, header, true);
  assert.equal(show.mode, "pick");
  for (let i = 1; i < PICK_SECONDS * 10; i++) show.update(100 + i / 10, people, header, true);
  show.update(100 + PICK_SECONDS - 0.01, people, header, true);
  assert.equal(log.assigned.length, 0);
  show.update(100 + PICK_SECONDS, people, header, true);
  assert.equal(show.mode, "live");
  assert.deepEqual([...log.assigned[0]], [[1, "a"], [2, "f"]]);
  assert.equal(log.beeps.filter((g) => !g).length, PICK_SECONDS, "a beep per second");
  assert.equal(log.beeps.at(-1), true, "a go beep at the end");
});

test("an empty tile gives nothing (kid keeps their costume)", () => {
  const { show, log } = makeShow();
  show.pick(1); // page 2 has one costume, so tiles 1-5 are empty
  const people = [kid(1, 0.15, 0.75), kid(2, 0.5, 0.75)];
  show.update(0, people, header, true);
  show.update(PICK_SECONDS, people, header, true);
  assert.deepEqual([...log.assigned[0]], [[1, "g"]]);
});

test("birthday: countdown, one photo at photo_at_s, result, back to live", async () => {
  const { show, log } = makeShow();
  show.birthday();
  const shoot = [];
  for (let t = 0; t <= 9.0; t += 0.1) {
    const s = show.update(+t.toFixed(1), [], header, true);
    if (s) { shoot.push(+t.toFixed(1)); await show.capture(+t.toFixed(1)); }
  }
  assert.deepEqual(shoot, [8.0]); // 3 s countdown + 5 s into the animation
  assert.equal(log.shots, 1);
  assert.equal(show.mode, "result");
  assert.equal(show.photo.status, "saved");
  show.update(9 + 4 - 0.01, [], header, true);
  assert.equal(show.mode, "result");
  show.update(9 + 4, [], header, true);
  assert.equal(show.mode, "live");
});

test("a failed photo still ends the show", async () => {
  const { show } = makeShow({ snapshot: async () => { throw new Error("disk full"); } });
  show.birthday();
  for (let t = 0; t <= 9; t += 0.5) if (show.update(t, [], header, true)) await show.capture(t);
  assert.equal(show.photo.status, "failed");
  show.update(30, [], header, true);
  assert.equal(show.mode, "live");
});

test("cancel goes back to live", () => {
  const { show } = makeShow();
  show.birthday();
  show.update(0, [], header, true);
  show.cancel();
  assert.equal(show.mode, "live");
});

test("waitForLink polls while uploading", async () => {
  const replies = [{ status: "uploading" }, { status: "uploading" }, { status: "ready", url: "u" }];
  const fetchFn = async () => ({ json: async () => replies.shift() });
  const st = await waitForLink("id", { fetchFn, sleep: async () => {} });
  assert.equal(st.url, "u");
});

test("title shrinks away before the photo (the frame has the names) and balloons stay on the sides", async () => {
  const { titlePlacement } = await import("../display/show/birthday.js");
  const before = titlePlacement(3, 5), at = titlePlacement(5, 5);
  assert.ok(Math.abs(before.y - 0.2) < 1e-9);
  assert.ok(before.k > 0.9 && at.k < 1e-9);
  const off = titlePlacement(5, 5, false); // no frame: the names stay, as a small banner at the top
  assert.ok(off.y < 0.08 && off.k > 0.4 && off.k < 0.6);
  for (const b of makeBirthday(6, 7, 5).balloons) assert.ok(b.x < 0.22 || b.x > 0.78, `balloon at ${b.x}`);
});

test("photo key: 3-2-1, one photo, result, back to live (D23)", async () => {
  const { show, log } = makeShow();
  show.snap();
  const shoot = [];
  for (let i = 0; i <= 80; i++) {
    const t = i / 10;
    if (show.update(t, [], header, true)) { shoot.push(t); await show.capture(t); }
  }
  assert.deepEqual(shoot, [3]);
  assert.equal(log.shots, 1);
  assert.equal(show.photo.status, "saved");
  assert.equal(show.mode, "live"); // "saved" result shows 4 s after the photo at 3 s
});

test("a card's photo counts down 5 s, and the photo frame counts as a photo moment (frame, D33)", async () => {
  const { show, log } = makeShow();
  const at = (t) => show.update(t, [], {}, true);
  show.snap(5);
  at(0);
  assert.equal(show.photoMoment, true);
  assert.equal(at(4.9), false);
  assert.equal(at(5.01), true); // the frame to photograph
  assert.equal(show.photoMoment, true);
  await show.capture(5.01);
  assert.equal(log.shots, 1);
  at(5.05);
  assert.equal(show.photoMoment, false);
  assert.equal(show.mode, "result");
  at(9.2);
  assert.equal(show.mode, "live");
});

test("the end of the birthday animation is a photo moment, so the birthday photo has the frame too", () => {
  const { show } = makeShow();
  const at = (t) => { show.update(t, [], {}, true); return show.photoMoment; };
  show.birthday();
  at(0);
  assert.equal(at(3.5), false); // title animation
  assert.equal(at(7.9), true); // 3 s countdown + photo at 5 s
  assert.equal(at(8.01), true); // the photo itself
});
