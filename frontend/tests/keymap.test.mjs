import test from "node:test";
import assert from "node:assert/strict";
import { KEYMAP, WHEN, costumeClashes, createShowKeys, helpLines, keyIndex, keysEnabled, nextGame } from "../display/keymap.js";

test("every key has one action, and every action says when it applies", () => {
  const idx = keyIndex();
  assert.equal(idx.get("c"), "pick");
  assert.equal(idx.get("Escape"), "cancel");
  for (const a of Object.keys(KEYMAP)) assert.ok(WHEN[a], `WHEN.${a} missing`);
  assert.throws(() => keyIndex({ a: ["x"], b: ["X"] }), /both a and b/);
});

test("proposed keys only clash with costume keys during the floor pick", () => {
  for (const c of costumeClashes()) assert.deepEqual(c.modes, ["pick"], JSON.stringify(c));
});

function harness(mode = "live") {
  const ran = [];
  const state = { mode };
  const actions = Object.fromEntries(["pick", "nextPage", "birthday", "photo", "games", "calibrate", "cancel", "help"].map((a) => [a, () => ran.push(a)]));
  const keys = createShowKeys({ actions, mode: () => state.mode });
  return { keys, ran, state };
}

test("keys start the show from live, either letter case", () => {
  const { keys, ran } = harness();
  assert.equal(keys.handleKey("C"), "pick");
  assert.equal(keys.handleKey("b"), "birthday");
  assert.equal(keys.handleKey("f"), "calibrate");
  assert.deepEqual(ran, ["pick", "birthday", "calibrate"]);
});

test("Space flips the page during the pick and is left to the costume picker otherwise", () => {
  const { keys, ran, state } = harness("live");
  assert.equal(keys.handleKey(" "), null);
  state.mode = "pick";
  assert.equal(keys.handleKey(" "), "nextPage");
  assert.equal(keys.handleKey("PageDown"), "nextPage");
  assert.deepEqual(ran, ["nextPage", "nextPage"]);
});

test("no restart mid-show; Esc cancels; costume keys and unwired actions fall through", () => {
  const { keys, ran } = harness("birthday");
  assert.equal(keys.handleKey("b"), null);
  assert.equal(keys.handleKey("c"), null);
  assert.equal(keys.handleKey("Escape"), "cancel");
  assert.equal(keys.handleKey("1"), null);
  assert.equal(keys.handleKey("p"), null); // no photo key mid-birthday
  assert.deepEqual(ran, ["cancel"]);
});

test("P takes a photo from live; J cycles games and Esc stops one (D23, D24)", () => {
  const { keys, ran, state } = harness("live");
  assert.equal(keys.handleKey("P"), "photo");
  assert.equal(keys.handleKey("j"), "games");
  state.mode = "game";
  assert.equal(keys.handleKey("j"), "games");
  assert.equal(keys.handleKey("c"), null); // no costume pick mid-game
  assert.equal(keys.handleKey("Escape"), "cancel");
  assert.deepEqual(ran, ["photo", "games", "games", "cancel"]);
  assert.equal(nextGame(["balloons", "poses", "stars"], null), "balloons");
  assert.equal(nextGame(["balloons", "poses", "stars"], "stars"), "balloons");
  assert.equal(nextGame(["balloons", "poses", "stars"], "balloons"), "poses");
});

test("help lists only wired actions, with readable key names", () => {
  const lines = helpLines(KEYMAP, ["pick", "nextPage", "cancel"]);
  assert.deepEqual(lines, ["C  Elegir disfraz en el suelo", "Espacio / PageDown  Cambiar página (durante la elección)", "Esc  Volver"]);
});

test("on by default; ?keys=off or localStorage turns them off", () => {
  const store = (v) => ({ getItem: () => v });
  assert.equal(keysEnabled(new URLSearchParams(""), store(null)), true); // on by default (D19)
  assert.equal(keysEnabled(new URLSearchParams("keys=off"), store(null)), false);
  assert.equal(keysEnabled(new URLSearchParams(""), store("off")), false);
  assert.equal(keysEnabled(new URLSearchParams("keys=on"), store("off")), true);
});

test("one key per game, the picture frame and the next background (D32); help works in every mode", () => {
  const idx = keyIndex();
  for (const [k, a] of Object.entries({ g: "balloons", o: "poses", e: "stars", l: "frame", n: "background" })) assert.equal(idx.get(k), a);
  assert.deepEqual([...WHEN.help].sort(), ["birthday", "game", "live", "photo", "pick", "result"]);
  assert.deepEqual(helpLines(KEYMAP, ["photo", "birthday"], ["photo"]), ["B  ¡Cumpleaños! (cuenta atrás + foto)", "P  Foto (cuenta atrás 3-2-1)  ▣"]);
});
