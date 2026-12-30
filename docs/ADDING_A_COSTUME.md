# Adding a costume

A costume is a folder in `frontend/effects/<name>/` with a `manifest.json`, its PNGs and a `thumb.png`.
Add the folder name to `frontend/effects/index.json`; its position there is its number key (1-9).
`node --test frontend/tests/*.test.mjs` checks that every listed costume has a valid manifest and its files.

```json
{
  "name": "Superhéroe",
  "thumbnail": "thumb.png",
  "attachments": [
    { "image": "cape.png", "anchor": "shoulders", "width": 2.0, "height_per_torso": 1.7, "rotate_with": "shoulders" },
    { "image": "mask.png", "anchor": "face", "width": 1.35, "rotate_with": "eyes" }
  ]
}
```

Attachments draw in order, so put the cape first. Body pieces listed before a head piece are left out of
its see-through holes automatically, so the face stays clear when a kid leans forward.

| anchor | point | size unit | image placement (default `align`) |
| --- | --- | --- | --- |
| `head` | nose (else an eye) | head width | bottom edge on the point (`bottom`) |
| `face` | head centre (mean of nose, eyes, ears) | head width | centered on the point (`center`) |
| `shoulders` | between the shoulders | shoulder width | top edge on the point (`top`) |
| `hand` | wrist (each side) | head width | bottom edge on the wrist (`bottom`); turns with the forearm |
| `foot` | ankle (each side) | head width | top edge on the ankle (`top`); turns with the shin |

Fields: `width` (in size units; old `width_per_head` still works), optional `height_per_torso` (stretch
height to shoulders-to-hips length; falls back to the image's aspect when the hips are out of view),
`offset_x` / `offset_y` (in size units; `head` doubles `offset_y`, kept for the original cap),
`rotate_with` (`shoulders` or `eyes`), `align` (`top`, `center`, `bottom`).

`pivot_y` (0 to 1) puts the keypoint at that fraction of the image height from the top, instead of `align`.

**Hands and feet** are listed once and drawn on both sides (`side`: `both`, `left` or `right`). Draw the
art for the limb on the **screen-left** of the body: fingers up (wrist near the bottom) for a hand, with
the thumb on the image's right; ankle near the top for a foot. The other side is mirrored automatically,
also when the TV view is mirrored. They turn with the forearm or shin (`rotate_with: "none"` stops that;
`rotate_scale: 0.4` turns boots less than the shin). Offsets turn with the limb.

**Head width** is half the body scale (shoulder width, or half the torso length if that is bigger, so it
holds when a kid turns sideways). The ear and eye points are too close together and too often missing to
size from without pulsing. Only when no shoulders are visible does it fall back to ear-to-ear (else 2x eye-to-eye).
Tilts that follow the eyes or shoulders fade out as those two points close up (a turned head or body), so a
side-on kid's pieces don't flip between two angles.

**Back of the head:** add `"back_image": "head_back.png"` to the `face` (or `head`) piece. When a kid
faces away (nose and eyes drop below 0.2 confidence while an ear is still seen) that image is drawn
instead; it switches back once the face is clearly seen again (above 0.4), so it doesn't flicker.

**Who gets a costume** (`frontend/shared/presence.js`): a kid needs both shoulders and at least 6
keypoints for 3 frames in a row (about 0.1 s) before the costume appears, then it fades in. When a kid
leaves or drops out of tracking, the last pose is held for 0.25 s and then fades out over 0.25 s. This
stops the flicker at the frame edge from half-seen people. Games still use every detected person.

If a needed keypoint is missing for a kid, that attachment is skipped for that kid, never an error.

**Capes:** without a person mask we cannot draw *behind* a kid (segmentation comes in M4), so cape art
is only the side flaps that stick out past the body plus a collar; the middle is transparent.
Shoulders are at 25% and 75% of the image width when `width` is 2.0.

Placeholder art comes from `python scripts/make_placeholder_art.py`. Replace any PNG with your own art
of the same layout; no code changes needed.

## Character art that must not be published (D12, D21)

The 12 party slots (`celeste` … `jaguar`, neutral names, D27) ship with simple original art: costume pieces in a party
palette, not the characters themselves, because this repo is public. To use your own images at the
party, put PNGs with the **same file names** in `assets/private/<slot>/` on the NUC (for example
`assets/private/celeste/ears.png`, `nose.png`, `thumb.png`). That folder is git-ignored. Each file you
put there replaces the committed one; files you leave out keep the committed art. Restart nothing:
reload the TV page. A `manifest.json` there replaces the slot's layout too, so private art can add pieces
the public costume does not have (hands, feet, an open-face hood). If a replacement has a different shape, adjust `width` / `offset_y` in the slot's
`manifest.json` (regenerating with `scripts/make_character_slots.py` rewrites those manifests).
