// A random costume for everyone in view, each one different while there are enough (party start and R).
// Pure and DOM-free: unit-tested in frontend/tests/random-costumes.test.mjs.
//
// Costumes stick to the person's ID, so someone who leaves and comes back keeps theirs (re-ID).

/**
 * @param {object} o
 * @param {string[]} o.names        costumes to draw from
 * @param {() => number} [o.random] for tests
 */
export function createRandomDresser({ names, random = Math.random }) {
  let on = false;

  /** Costumes for people in view who have none: Map(id -> name).
   *  @param {number[]} ids  people in view
   *  @param {Map<number, string>} worn  what each known person wears now
   *  @param {Set<string>|null} [loaded]  costumes that can be drawn; null = still loading. Waiting for
   *    all of them matters: with only the first one loaded, everybody would get that one. */
  function assign(ids, worn, loaded = new Set(names)) {
    const out = new Map();
    if (!on || !loaded) return out;
    const pool = names.filter((n) => loaded.has(n)); // one that failed to load is left out
    if (!pool.length) return out;
    const uses = new Map(pool.map((n) => [n, 0]));
    for (const id of ids) if (uses.has(worn.get(id))) uses.set(worn.get(id), uses.get(worn.get(id)) + 1);
    for (const id of ids) {
      if (worn.has(id)) continue;
      const least = Math.min(...uses.values());
      const free = pool.filter((n) => uses.get(n) === least);
      const name = free[Math.floor(random() * free.length)];
      uses.set(name, least + 1);
      out.set(id, name);
    }
    return out;
  }

  return { assign, start() { on = true; }, stop() { on = false; }, get on() { return on; } };
}
