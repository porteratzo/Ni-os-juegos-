// Keys for the party show, as approved by omar (Q6 -> D19, docs/ARCHITECTURE.md §4). On by default;
// ?keys=off in the TV URL (or localStorage "kidsar.keys" = "off") turns them off.
//
// To change a key, edit KEYMAP below; nothing else needs to change. Letters match in either case.
// Costume keys (costumes.js: 1-9, 0, arrows, Space, PageUp/PageDown, R) still work; the show keys
// are checked first, so Space/PageDown flip the floor page only while the floor pick is running.
// No DOM here: unit-tested in Node (frontend/tests/keymap.test.mjs).

export const KEYMAP = {
  pick: ["c"],                  // C(ostume): floor costume pick, 5 s countdown
  nextPage: [" ", "PageDown"],  // during the pick: flip the floor page (pups <-> heroes)
  birthday: ["b"],              // B(irthday): countdown, animation, photo, QR
  photo: ["p"],                 // P(hoto) any time: 3-2-1, photo, QR (D23)
  games: ["j"],                 // J(uego): next game, balloons -> poses -> stars (D24)
  balloons: ["g"],              // G(lobos): one key per game (D32)
  poses: ["o"],                 // (p)O(ses)
  stars: ["e"],                 // E(strellas)
  frame: ["l"],                 // birthday picture frame on / off (D33, D34)
  background: ["n"],            // N(ext) background: off, then each picture frame (D34); the full scenes join later (D30)
  calibrate: ["f"],             // F(loor): calibrate with the 4 floor tags (D14)
  cancel: ["Escape"],           // back to the live picture
  help: ["h", "?"],             // show every command on the TV until pressed again
};

/** Show modes (show.js) in which each action does something. Anything else falls through to the
 *  costume keys, so e.g. Space keeps meaning "next costume" outside the floor pick. */
export const WHEN = {
  pick: ["live", "result"],
  nextPage: ["pick"],
  birthday: ["live", "result"],
  photo: ["live"],
  calibrate: ["live"],
  games: ["live", "result", "game"],
  balloons: ["live", "result", "game"],
  poses: ["live", "result", "game"],
  stars: ["live", "result", "game"],
  frame: ["live", "result"],
  background: ["live", "result"],
  puppies: ["live", "result"],  // the three picture frames have a card each, no key of their own
  heroes: ["live", "result"],
  cake: ["live", "result"],
  cancel: ["pick", "birthday", "photo", "result", "game"],
  help: ["live", "pick", "birthday", "photo", "result", "game"],
};

/** What the help overlay says for each action (Spanish, for the grown-up at the keyboard). */
export const LABELS = {
  pick: "Elegir disfraz en el suelo",
  nextPage: "Cambiar página (durante la elección)",
  birthday: "¡Cumpleaños! (cuenta atrás + foto)",
  photo: "Foto (cuenta atrás 3-2-1)",
  games: "Juegos (siguiente juego)",
  balloons: "Juego: globos",
  poses: "Juego: poses",
  stars: "Juego: estrellas",
  frame: "Marco de cumpleaños sí / no",
  background: "Fondo siguiente: perritos, superhéroes, pastel, nada",
  calibrate: "Calibrar el suelo",
  cancel: "Volver",
  help: "Mostrar / quitar esta lista",
};

/** Costume keys, for the help list (handled in costumes.js). */
export const COSTUME_HELP = [
  "R  Disfraz al azar para cada uno",
  "1-9  El mismo disfraz para todos",
  "← / →  Disfraz anterior / siguiente para todos",
  "0  Sin disfraz",
];

const COSTUME_KEYS = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "ArrowLeft", "ArrowRight",
  " ", "PageUp", "PageDown", "r"];

const norm = (k) => (k.length === 1 ? k.toLowerCase() : k);

/** key -> action name. Throws if one key is given two actions (an easy mistake when editing). */
export function keyIndex(keymap = KEYMAP) {
  const out = new Map();
  for (const [action, keys] of Object.entries(keymap)) {
    for (const k of keys) {
      const n = norm(k);
      if (out.has(n)) throw new Error(`key ${JSON.stringify(k)} is bound to both ${out.get(n)} and ${action}`);
      out.set(n, action);
    }
  }
  return out;
}

/** Show keys that also mean something to the costume picker, with the modes where they clash. */
export function costumeClashes(keymap = KEYMAP, when = WHEN) {
  const out = [];
  for (const [key, action] of keyIndex(keymap)) {
    if (COSTUME_KEYS.includes(key)) out.push({ key, action, modes: when[action] || [] });
  }
  return out;
}

/** Lines for the on-screen help: "C  Elegir disfraz en el suelo". Only actions that are wired. Actions
 *  in `cards` also have a printed card and are marked with ▣. */
export function helpLines(keymap = KEYMAP, available = Object.keys(keymap), cards = []) {
  const name = (k) => ({ " ": "Espacio", Escape: "Esc" }[k] || (k.length === 1 ? k.toUpperCase() : k));
  return Object.entries(keymap)
    .filter(([a]) => available.includes(a))
    .map(([a, keys]) => `${keys.map(name).join(" / ")}  ${LABELS[a] || a}${cards.includes(a) ? "  ▣" : ""}`);
}

/**
 * @param {object} o
 * @param {Record<string, () => void>} o.actions  the wired actions (missing ones are ignored)
 * @param {() => string} o.mode                   current show mode (live | pick | birthday | result)
 * @returns {{handleKey: (key: string) => string|null}}  the action run, or null (let others have it)
 */
export function createShowKeys({ actions, mode, keymap = KEYMAP, when = WHEN }) {
  const index = keyIndex(keymap);
  return {
    handleKey(key) {
      const action = index.get(norm(key));
      if (!action || !actions[action]) return null;
      if (!(when[action] || []).includes(mode())) return null;
      actions[action]();
      return action;
    },
  };
}

/** Are the show keys on? Yes unless the URL says ?keys=off (or localStorage "kidsar.keys" = "off"). */
export function keysEnabled(params, storage) {
  const v = params.get("keys") ?? (storage && storage.getItem("kidsar.keys"));
  return v !== "off";
}

/** The game that J starts: the one after the current (or last played) game, in GAMES order. */
export function nextGame(list, current) {
  const i = list.indexOf(current);
  return list[(i + 1) % list.length];
}
