import test from "node:test";
import assert from "node:assert/strict";
import { existsSync, readFileSync } from "node:fs";
import { FRAMES, FRAME_LABELS, createFrameChoice, frameName, frameText, frameVisible, packFrames, ribbonAt } from "../display/show/frame.js";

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
  assert.equal(frameName("off"), null);
  for (const f of FRAMES) assert.ok(FRAME_LABELS[f], f);
});

test("N goes through the three frames and off; L turns the last one off and on again", () => {
  const c = createFrameChoice("puppies");
  assert.deepEqual([c.next(), c.next(), c.next(), c.next()], ["heroes", "cake", null, "puppies"]);
  c.next();
  assert.deepEqual([c.toggle(), c.toggle()], [null, "heroes"]);
  assert.equal(createFrameChoice(null).toggle(), "puppies");
});

test("imported frames join the N cycle after the built-in ones, with their own picture (D35)", () => {
  const [f] = packFrames({ frames: [{ id: "selva", name: "Selva" }] });
  assert.equal(f.url, "/private-art/_pack/frames/selva.png");
  const names = [...FRAMES, f.id], c = createFrameChoice("cake", names);
  assert.deepEqual([c.next(), c.next()], ["selva", null]);
  assert.equal(frameName("selva", names), "selva");
});

test("a card puts its frame on, and showing it again takes it off", () => {
  const c = createFrameChoice("puppies");
  assert.equal(c.card("cake"), "cake");
  assert.equal(c.card("heroes"), "heroes");
  assert.equal(c.card("heroes"), null);
  assert.equal(c.toggle(), "heroes");
});

test("when off, there is no frame in photos either; when on, never over the floor pick or a game", () => {
  for (const mode of ["live", "result", "photo", "birthday"]) {
    assert.equal(frameVisible({ on: true, mode, photoMoment: true }), true);
    assert.equal(frameVisible({ on: false, mode, photoMoment: true }), false);
  }
  assert.equal(frameVisible({ on: false, mode: "live", photoMoment: false }), false);
  assert.equal(frameVisible({ on: true, mode: "live", photoMoment: false }), true);
  for (const mode of ["pick", "birthday", "game"]) assert.equal(frameVisible({ on: true, mode, photoMoment: false }), false, mode);
});

test("the names follow the ribbon: highest in the middle, tilting down to both sides", () => {
  assert.equal(ribbonAt(0.5).slope, 0);
  assert.ok(ribbonAt(0.3).y > ribbonAt(0.5).y && ribbonAt(0.3).slope < 0 && ribbonAt(0.7).slope > 0);
});
