import { decodeMessage } from "/static/shared/protocol.js";
import { loadArtPack, loadEffect, loadEffectIndex, withPack } from "/static/shared/effects.js";
import { createCostumePicker } from "/static/display/costumes.js";
import { SKELETON, MIN_CONF } from "/static/shared/keypoints.js";
import { createShow } from "/static/display/show/show.js";
import { beep } from "/static/display/show/countdown.js";
import { takePhoto, waitForLink } from "/static/display/show/photo.js";
import { FRAMES, FRAME_LABELS, createFrameChoice, frameName, frameText, frameVisible, loadFrame, packFrames } from "/static/display/show/frame.js";
import { cardAllowed, createCardTrigger, drawCardRing } from "/static/display/cards.js";
import { createRandomDresser } from "/static/display/random-costumes.js";
import { COSTUME_HELP, WHEN, createShowKeys, helpLines, keysEnabled, nextGame } from "/static/display/keymap.js";
import { floorMap, screenQuad } from "/static/display/show/floor.js";
import { createGames, GAMES } from "/static/display/games/games.js";
import { createPresence } from "/static/shared/presence.js";

const params = new URLSearchParams(location.search);
const MIRROR = params.get("mirror") !== "0";
const DEBUG = params.has("debug");

const canvas = document.getElementById("c");
const ctx = canvas.getContext("2d");
const statusEl = document.getElementById("status");
const hud = document.getElementById("hud");
if (DEBUG) hud.style.display = "block";

let effect = null; // the active costume; null = none
const perKid = new Map(); // kid id -> their own costume, random or picked on the floor (overrides `effect`)
let dresser = null; // random costumes for people who have none (random-costumes.js)
let cardTrigger = null; // command cards (cards.js)
let frames = null; // which birthday picture frame is on, if any (show/frame.js)
const frameArt = new Map(); // name -> loaded frame
const frameNow = () => frames && frameArt.get(frames.current);
let show = null; // party show (countdown, floor picker, birthday, photo)
// Games (M9). J starts the next game, Esc stops it (D24); also ?demo=<game> or the console.
const games = createGames({ beep });
const presence = createPresence(); // who gets a costume this frame (presence.js)
const startGame = games.start;
games.start = (n) => { if (show) show.cancel(); startGame(n); }; // a game ends a show moment, and vice versa (draw)
window.kidsar = { games };
if (GAMES[params.get("demo")]) games.start(params.get("demo"));
let qrImage = null;
let latest = null; // newest decoded {bitmap, header}; rendering always uses the newest only
let lastRender = 0;
let fpsCount = 0, fpsT = performance.now(), fps = 0;
let lastMsgAt = 0;

// Costumes: keyboard switching (1-9, arrows, space, PageUp/PageDown, 0 = none, R = random).
const banner = document.getElementById("banner");
const effectCache = new Map();
const loadCached = (name) => {
  if (!effectCache.has(name)) {
    const p = loadEffect(name);
    p.catch(() => effectCache.delete(name));
    effectCache.set(name, p);
  }
  return effectCache.get(name);
};
const loadedNow = new Map(); // name -> effect, filled as loads finish (the draw loop cannot await)
let allLoaded = null; // Set of loaded names once every load has finished or failed

Promise.all([loadEffectIndex(), fetch("/static/display/show/party.json").then((r) => r.json()), loadArtPack()])
  .then(([index, party, pack]) => {
    // Art imported with scripts/import_art.py (D35) joins the costumes and the frames.
    const names = withPack(index, party.random_costumes, pack);
    Promise.allSettled(names.map((n) => loadCached(n).then((e) => loadedNow.set(n, e)))).then(() => (allLoaded = new Set(loadedNow.keys())));
    show = createShow({
      party,
      names,
      thumbs: (page) => new Map(page.map((n) => [n, loadedNow.get(n)?.thumbnail]).filter(([, t]) => t)),
      onAssign: (choice) => {
        for (const [id, name] of choice) {
          const e = loadedNow.get(name);
          if (e) perKid.set(id, e);
        }
        lastRender = 0;
      },
      snapshot: () => takePhoto(canvas),
      waitForLink,
      beep,
      framed: () => Boolean(frameNow()),
    });
    const allFrames = [...FRAMES.map((id) => ({ id })), ...packFrames(pack)];
    const frameIds = allFrames.map((f) => f.id);
    frames = createFrameChoice(frameName(params.get("frame") || party.frame, frameIds), frameIds);
    for (const { id, url } of allFrames) loadFrame(id, frameText(party), url).then((f) => { frameArt.set(id, f); lastRender = 0; })
      .catch((e) => console.error(`picture frame ${id} failed to load`, e));
    const frameLabels = { ...FRAME_LABELS, ...Object.fromEntries(pack.frames.map((f) => [f.id, `Marco: ${f.name}`])) };
    const frameChanged = (name) => { lastRender = 0; showText(frameLabels[name] || "Sin marco", 1500); };
    dresser = createRandomDresser({ names: [...party.random_costumes, ...pack.costumes.map((c) => c.id)].filter((n) => names.includes(n)) });
    // Show keys (D19, keymap.js); ?keys=off turns them off.
    let lastGame = null;
    const showActions = {
      pick: () => show.pick(),
      nextPage: () => show.nextPage(),
      birthday: () => show.birthday(),
      photo: () => show.snap(),
      games: () => { lastGame = nextGame(games.list, games.active ? games.name : lastGame); games.start(lastGame); },
      balloons: () => games.start(lastGame = "balloons"),
      poses: () => games.start(lastGame = "poses"),
      stars: () => games.start(lastGame = "stars"),
      frame: () => frameChanged(frames.toggle()),
      background: () => frameChanged(frames.next()),
      cancel: () => { if (games.active) games.stop(); else show.cancel(); },
      calibrate: calibrateFloor,
      help: () => toggleHelp([...helpLines(undefined, Object.keys(showActions), CARD_ACTIONS), ...COSTUME_HELP,
        "", "▣  también con tarjeta: enséñala 1 segundo"]),
    };
    const mode = () => (games.active ? "game" : show.mode);
    // Command cards (D28, D31). The costume card flips the floor page each time it starts a pick, because
    // during the countdown only the stop card works.
    let cardPicks = 0;
    const cardActions = {
      ...showActions,
      pick: () => { if (cardPicks++) show.nextPage(); show.pick(); },
      photo: () => show.snap(party.card_photo_countdown_s),
      ...Object.fromEntries(FRAMES.map((n) => [n, () => frameChanged(frames.card(n))])), // one card per frame
    };
    cardTrigger = createCardTrigger({
      allowed: (name) => Boolean(cardActions[name]) && cardAllowed(name, mode(), WHEN),
      onFire: (name) => { beep(true); cardActions[name](); },
    });
    const showKeys = keysEnabled(params, localStorage) ? createShowKeys({ actions: showActions, mode }) : null;
    window.kidsar.show = show; // window.kidsar already holds { games }
    const demo = params.get("demo");
    if (demo === "pick") show.pick();
    if (demo === "birthday") show.birthday();
    if (demo === "photo") show.snap();

    const picker = createCostumePicker({
      names,
      load: loadCached,
      initial: params.get("effect"), // no ?effect= : everyone starts with a random costume
      onRandom: () => { effect = null; perKid.clear(); dresser.start(); lastRender = 0; },
      onChange: (e) => {
        effect = e;
        dresser.stop();
        perKid.clear(); // a keyboard pick dresses everyone the same again
        lastRender = 0; // redraw the current frame with the new costume
        showBanner(e);
      },
    });
    window.addEventListener("keydown", (ev) => {
      if (ev.repeat || ev.ctrlKey || ev.altKey || ev.metaKey) return;
      const action = showKeys && showKeys.handleKey(ev.key);
      if (action) {
        ev.preventDefault();
        return;
      }
      if (picker.handleKey(ev.key)) ev.preventDefault();
    });
  })
  .catch((e) => console.error("costume list failed to load", e));

async function calibrateFloor() {
  showText("Calibrando el suelo…");
  try {
    const r = await (await fetch("/api/floor/calibrate", { method: "POST" })).json();
    showText(r.ok ? "Suelo calibrado ✔" : `No se pudo calibrar: ${r.error}`, 4000);
  } catch (e) {
    showText("No se pudo calibrar (sin conexión con el servidor)", 4000);
  }
}

const helpEl = document.getElementById("help");
/** Every command that has a printed card (backend/kidsar/tags/cards.py). */
const CARD_ACTIONS = ["pick", "photo", "cancel", "balloons", "poses", "stars", "background"];
/** Stays until H is pressed again. It is page text, not canvas, so it never lands in a photo. */
function toggleHelp(lines) {
  helpEl.textContent = lines.join("\n");
  helpEl.classList.toggle("show");
}

function showText(text, ms = 2000) {
  banner.replaceChildren(Object.assign(document.createElement("span"), { textContent: text }));
  banner.classList.add("show");
  clearTimeout(bannerTimer);
  bannerTimer = setTimeout(() => banner.classList.remove("show"), ms);
}

let bannerTimer = 0;
function showBanner(e) {
  banner.replaceChildren();
  if (e && e.thumbnail) banner.append(e.thumbnail.cloneNode());
  const label = document.createElement("span");
  label.textContent = e ? e.manifest.name : "Sin disfraz";
  banner.append(label);
  banner.classList.add("show");
  clearTimeout(bannerTimer);
  bannerTimer = setTimeout(() => banner.classList.remove("show"), 2000);
}

function connect() {
  const ws = new WebSocket(`ws://${location.host}/ws/stream`);
  ws.binaryType = "arraybuffer";
  ws.onmessage = async (ev) => {
    const { header, jpeg } = decodeMessage(ev.data);
    lastMsgAt = performance.now();
    if (header.camera_offline) { latest = { offline: true, header }; return; }
    const bitmap = await createImageBitmap(new Blob([jpeg], { type: "image/jpeg" }));
    if (latest && latest.bitmap) latest.bitmap.close();
    latest = { bitmap, header, receivedAt: performance.now() };
  };
  ws.onclose = () => { latest = null; setTimeout(connect, 1000); };
  ws.onerror = () => ws.close();
}
connect();

function draw(now) {
  requestAnimationFrame(draw);
  const offline = !latest || latest.offline || now - lastMsgAt > 1500;
  statusEl.style.display = offline ? "flex" : "none";
  const animating = (show && show.active) || games.active;
  if (offline || (latest.header === lastRender && !animating)) return;
  lastRender = latest.header;
  const { bitmap, header } = latest;
  const W = canvas.width = header.width, H = canvas.height = header.height;

  ctx.save();
  if (MIRROR) { ctx.translate(W, 0); ctx.scale(-1, 1); }
  ctx.drawImage(bitmap, 0, 0, W, H);
  ctx.restore();

  // Mirror keypoints by flipping x so effects (and any text) stay un-reversed.
  const people = header.people.map((p) => ({
    ...p,
    keypoints: p.keypoints.map((k) => ({ ...k, x: MIRROR ? 1 - k.x : k.x })),
  }));
  const t = now / 1000;
  // One thing at a time: a party show moment (pick, birthday) takes over from a game.
  if (show && (show.active || show.starting) && games.active) games.stop();
  const shoot = show ? show.update(t, people, header, MIRROR) : false;
  if (show) show.drawUnder(ctx, W, H, t, header, MIRROR);
  const map = floorMap(screenQuad(header.floor, MIRROR));
  games.update(t, people, { aspect: W / H, map });
  games.drawUnder(ctx, W, H, t, map);
  // Costumes: each kid's floor pick, else the keyboard costume.
  // Costumes only on people seen well enough, with a short fade in and out (no edge flicker).
  const dressed = presence.update(people, t);
  if (dresser && dresser.on) {
    const worn = new Map([...perKid].map(([id, e]) => [id, e.name]));
    for (const [id, name] of dresser.assign(dressed.map((p) => p.id), worn, allLoaded)) perKid.set(id, loadedNow.get(name));
  }
  const groups = new Map();
  for (const p of dressed) {
    const e = perKid.get(p.id) || effect;
    if (!e) continue;
    if (!groups.has(e)) groups.set(e, []);
    groups.get(e).push(p);
  }
  for (const [e, ps] of groups) e.draw(ctx, ps, W, H, t);
  if (show && frameVisible({ on: Boolean(frameNow()), mode: games.active ? "game" : show.mode, photoMoment: show.photoMoment })) frameNow().draw(ctx, W, H);
  if (show) show.drawOver(ctx, W, H, t);
  games.drawOver(ctx, W, H, t);
  if (shoot) {
    // The photo is exactly this frame: video + costumes + animation (D10).
    show.capture(t).then((ph) => {
      qrImage = null;
      if (ph && ph.url) {
        const img = new Image();
        img.onload = () => (qrImage = img);
        img.src = `/api/photo/${ph.id}/qr.svg`;
      }
    });
  }
  // After the photo was taken above, so the ring is never in it.
  if (cardTrigger) drawCardRing(ctx, W, H, cardTrigger.update(t, header.cards), MIRROR);
  if (show) show.drawResult(ctx, W, H, t, show.mode === "result" ? qrImage : null);

  if (DEBUG) {
    ctx.lineWidth = 3; ctx.strokeStyle = "#0f0";
    for (const p of people) for (const [a, b] of SKELETON) {
      const A = p.keypoints[a], B = p.keypoints[b];
      if (A.c < MIN_CONF || B.c < MIN_CONF) continue;
      ctx.beginPath(); ctx.moveTo(A.x * W, A.y * H); ctx.lineTo(B.x * W, B.y * H); ctx.stroke();
    }
    fpsCount++;
    if (now - fpsT > 1000) { fps = fpsCount * 1000 / (now - fpsT); fpsCount = 0; fpsT = now; }
    const age = Date.now() - header.t_capture_ms;
    hud.textContent = `fps ${fps.toFixed(0)}  age ${age} ms  people ${people.length}\n` +
      Object.entries(header.timing_ms).map(([k, v]) => `${k} ${v}`).join("  ");
  }
}
requestAnimationFrame(draw);
