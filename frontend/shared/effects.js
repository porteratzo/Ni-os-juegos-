import { placeAttachment, alignOffsetY, validateManifest, limbSides } from "./attachments.js";

const ROOT = "/static/effects/";

/** The costume list, in keyboard order (frontend/effects/index.json). */
export async function loadEffectIndex() {
  return (await (await fetch(ROOT + "index.json")).json()).effects;
}

/** Costumes, frames and backgrounds imported with scripts/import_art.py (D35); empty lists if none. */
export async function loadArtPack() {
  const none = { costumes: [], frames: [], backgrounds: [] };
  return fetch("/api/art-pack").then((r) => (r.ok ? r.json() : none)).then((j) => ({ ...none, ...j })).catch(() => none);
}

/** Costume order with the imported ones right after the party costumes, so they get the next floor
 *  pages and the number keys of the party costumes do not move. */
export function withPack(names, party, pack) {
  const extra = pack.costumes.map((c) => c.id).filter((id) => !names.includes(id));
  const at = Math.max(...party.map((n) => names.indexOf(n))) + 1;
  return [...names.slice(0, at), ...extra, ...names.slice(at)];
}

let privateArt = null; // costume -> file names with a private replacement (assets/private, D12)
async function privateFiles(name) {
  if (!privateArt) {
    privateArt = fetch("/api/private-art").then((r) => (r.ok ? r.json() : { art: {} })).then((j) => j.art || {})
      .catch(() => ({}));
  }
  return (await privateArt)[name] || [];
}

/** URL for one costume file: the private replacement if there is one, else the committed file. */
export function artUrl(name, file, privateList) {
  return privateList.includes(file) ? `/private-art/${name}/${file}` : `${ROOT}${name}/${file}`;
}

/** Where to read a costume's manifest: a private manifest.json (assets/private/<name>/) wins, so the
 *  party-only art can add pieces (hands, feet, a new head) the public costume does not have. */
export function manifestUrl(name, privateList) {
  return artUrl(name, "manifest.json", privateList);
}

/** Loads an effect folder. A manifest-only effect needs no code; an optional effect.js can override draw(). */
export async function loadEffect(name) {
  const base = `${ROOT}${name}/`;
  const priv = await privateFiles(name);
  const manifest = await (await fetch(manifestUrl(name, priv))).json();
  const errs = validateManifest(manifest);
  if (errs.length) throw new Error(`effect ${name}: ${errs.join("; ")}`);
  const images = {};
  for (const a of manifest.attachments || []) {
    for (const file of [a.image, a.back_image]) {
      if (!file || images[file]) continue;
      const img = new Image();
      img.src = artUrl(name, file, priv);
      await img.decode();
      images[file] = img;
    }
  }
  let thumbnail = null;
  if (manifest.thumbnail) {
    thumbnail = new Image();
    thumbnail.src = artUrl(name, manifest.thumbnail, priv);
    await thumbnail.decode().catch(() => (thumbnail = null));
  }
  let custom = null;
  if (manifest.script) custom = await import(base + manifest.script); // optional, declared in the manifest
  if (custom && custom.init) await custom.init({ base, manifest });

  return {
    name,
    manifest,
    thumbnail,
    // Attachments draw in manifest order, so list the cape before the mask and hat.
    draw(ctx, people, W, H, t) {
      for (const p of people) {
        for (const a of manifest.attachments || []) {
          for (const side of limbSides(a)) {
            const pos = placeAttachment(p, a, W, H, side);
            if (!pos) continue; // missing keypoint: degrade gracefully
            // Facing away (decided with hysteresis in presence.js): the back-of-head art, if any.
            const img = images[p.away && a.back_image ? a.back_image : a.image];
            const h = pos.height ?? pos.width * (img.height / img.width);
            ctx.save();
            ctx.globalAlpha = p.alpha ?? 1; // fades from presence.js
            ctx.translate(pos.x, pos.y);
            ctx.rotate(pos.angle);
            if (pos.flip) ctx.scale(-1, 1);
            ctx.drawImage(img, -pos.width / 2, alignOffsetY(pos.align, h), pos.width, h);
            ctx.restore();
          }
        }
      }
      if (custom && custom.draw) custom.draw(ctx, people, W, H, t);
    },
    dispose() {
      if (custom && custom.dispose) custom.dispose();
    },
  };
}
