// Keyboard costume picker. No DOM here, so it is unit-testable in Node (frontend/tests/costumes.test.mjs).
//
// Keys: 1-9 pick a costume by position, 0 = no costume, ArrowRight / Space / PageDown = next,
// ArrowLeft / PageUp = previous, R = random. PageUp/PageDown are what cheap presenter clickers send,
// so a clicker works as a party remote.

/**
 * @param {object} o
 * @param {string[]} o.names       costume folder names, in keyboard order
 * @param {(name: string) => Promise<object>} o.load   loads one costume (cached here)
 * @param {(effect: object|null) => void} o.onChange   called with the newly active costume
 * @param {string|null} [o.initial] name to start with; unknown or missing = the first costume
 * @param {() => void} [o.onRandom]  given: R, and starting with no `initial`, call this instead of
 *                                  picking one costume for everybody (random-costumes.js)
 * @param {() => number} [o.random] for tests
 */
export function createCostumePicker({ names, load, onChange, initial = null, onRandom = null, random = Math.random }) {
  const cache = new Map(); // name -> Promise<effect>
  let index = -1; // -1 = no costume
  let request = 0; // newest selection wins if loads finish out of order

  const get = (name) => {
    if (!cache.has(name)) {
      const p = load(name);
      p.catch(() => cache.delete(name)); // allow a retry on the next key press
      cache.set(name, p);
    }
    return cache.get(name);
  };

  async function select(i) {
    const mine = ++request;
    index = i;
    if (i < 0) { onChange(null); return null; }
    try {
      const effect = await get(names[i]);
      if (mine === request) onChange(effect);
      return effect;
    } catch (e) {
      console.error(`costume ${names[i]} failed to load`, e);
      return null;
    }
  }

  const step = (d) => {
    if (!names.length) return null;
    const from = index < 0 ? (d > 0 ? -1 : 0) : index;
    return select((from + d + names.length) % names.length);
  };

  function handleKey(key) {
    if (/^[1-9]$/.test(key)) {
      const i = Number(key) - 1;
      if (i < names.length) select(i);
      return true;
    }
    switch (key) {
      case "0": select(-1); return true;
      case "ArrowRight": case " ": case "PageDown": step(1); return true;
      case "ArrowLeft": case "PageUp": step(-1); return true;
      case "r": case "R": {
        if (onRandom) { request++; index = -1; onRandom(); return true; }
        if (names.length < 2) return true;
        let i = Math.floor(random() * (names.length - 1));
        if (i >= index && index >= 0) i++; // never "randomly" pick the same costume
        select(i);
        return true;
      }
      default: return false;
    }
  }

  const start = names.indexOf(initial);
  let ready = Promise.resolve(null);
  if (start < 0 && onRandom) onRandom();
  else if (names.length) ready = select(start >= 0 ? start : 0);
  // Warm the cache so switching is instant during the party.
  ready.then(() => names.forEach((n) => get(n).catch(() => {})));

  return { handleKey, select, ready, get index() { return index; }, get name() { return names[index] ?? null; } };
}
