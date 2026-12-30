import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { FRAMES, frameName, frameText, frameVisible, ribbonAt } from "../display/show/frame.js";

const party = JSON.parse(readFileSync(new URL("../display/show/party.json", import.meta.url)));

test("the ribbon names both kids, from party.json", () => {
  assert.equal(frameText(party), "¡Feliz cumpleaños Antonio y Alex!");
  assert.equal(frameText({ ...party, frame_text: "¡Gracias por venir!" }), "¡Gracias por venir!");
});

test("every frame has its art, and party.json picks one of them", () => {
  for (const f of FRAMES) assert.ok(existsSync(new URL(`../display/frames/${f}.svg`, import.meta.url)), f);
  assert.ok(FRAMES.includes(party.frame));
  assert.equal(frameName("heroes"), "heroes");
  assert.equal(frameName(undefined), FRAMES[0]);
});

test("always in a photo; otherwise when on, but never over the floor pick or a game", () => {
  for (const mode of ["live", "result", "photo", "birthday"]) assert.equal(frameVisible({ on: false, mode, photoMoment: true }), true);
  assert.equal(frameVisible({ on: false, mode: "live", photoMoment: false }), false);
  assert.equal(frameVisible({ on: true, mode: "live", photoMoment: false }), true);
  for (const mode of ["pick", "birthday", "game"]) assert.equal(frameVisible({ on: true, mode, photoMoment: false }), false, mode);
});

test("the names follow the ribbon: highest in the middle, tilting down to both sides", () => {
  assert.equal(ribbonAt(0.5).slope, 0);
  assert.ok(ribbonAt(0.3).y > ribbonAt(0.5).y && ribbonAt(0.3).slope < 0 && ribbonAt(0.7).slope > 0);
});
