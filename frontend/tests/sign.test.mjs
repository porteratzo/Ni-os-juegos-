import test from "node:test";
import assert from "node:assert/strict";
import { signText, signVisible } from "../display/show/sign.js";

test("the sign text comes from party.json", () => {
  const party = { title: "¡Feliz cumpleaños", names: ["Antonio", "Alex"] };
  assert.equal(signText(party), "¡Feliz cumpleaños Antonio y Alex!");
  assert.equal(signText({ ...party, sign: "¡Felicidades Antonio!" }), "¡Felicidades Antonio!");
});

test("always in a photo; otherwise only when switched on, and not over the birthday title or a game", () => {
  assert.equal(signVisible({ on: false, mode: "result", photoMoment: true }), true);
  assert.equal(signVisible({ on: false, mode: "live", photoMoment: false }), false);
  assert.equal(signVisible({ on: true, mode: "live", photoMoment: false }), true);
  for (const mode of ["birthday", "game"]) assert.equal(signVisible({ on: true, mode, photoMoment: false }), false);
});
