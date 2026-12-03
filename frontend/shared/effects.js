import { placeAttachment, alignOffsetY, validateManifest } from "./attachments.js";

const ROOT = "/static/effects/";

/** The costume list, in keyboard order (frontend/effects/index.json). */
export async function loadEffectIndex() {
  return (await (await fetch(ROOT + "index.json")).json()).effects;
}

/** Loads an effect folder. A manifest-only effect needs no code; an optional effect.js can override draw(). */
export async function loadEffect(name) {
  const base = `${ROOT}${name}/`;
  const manifest = await (await fetch(base + "manifest.json")).json();
  const errs = validateManifest(manifest);
  if (errs.length) throw new Error(`effect ${name}: ${errs.join("; ")}`);
  const images = {};
  for (const a of manifest.attachments || []) {
    if (images[a.image]) continue;
    const img = new Image();
    img.src = base + a.image;
    await img.decode();
    images[a.image] = img;
  }
  let thumbnail = null;
  if (manifest.thumbnail) {
    thumbnail = new Image();
    thumbnail.src = base + manifest.thumbnail;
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
          const pos = placeAttachment(p, a, W, H);
          if (!pos) continue; // missing keypoint: degrade gracefully
          const img = images[a.image];
          const h = pos.height ?? pos.width * (img.height / img.width);
          ctx.save();
          ctx.translate(pos.x, pos.y);
          ctx.rotate(pos.angle);
          ctx.drawImage(img, -pos.width / 2, alignOffsetY(pos.align, h), pos.width, h);
          ctx.restore();
        }
      }
      if (custom && custom.draw) custom.draw(ctx, people, W, H, t);
    },
    dispose() {
      if (custom && custom.dispose) custom.dispose();
    },
  };
}
