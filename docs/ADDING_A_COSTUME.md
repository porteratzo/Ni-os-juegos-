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

Attachments draw in order, so put the cape first.

| anchor | point | size unit | image placement (default `align`) |
| --- | --- | --- | --- |
| `head` | nose (else an eye) | head width (ear to ear) | bottom edge on the point (`bottom`) |
| `face` | between the eyes | head width | centered on the point (`center`) |
| `shoulders` | between the shoulders | shoulder width | top edge on the point (`top`) |

Fields: `width` (in size units; old `width_per_head` still works), optional `height_per_torso` (stretch
height to shoulders-to-hips length; falls back to the image's aspect when the hips are out of view),
`offset_x` / `offset_y` (in size units; `head` doubles `offset_y`, kept for the original cap),
`rotate_with` (`shoulders` or `eyes`), `align` (`top`, `center`, `bottom`).

If a needed keypoint is missing for a kid, that attachment is skipped for that kid, never an error.

**Capes:** without a person mask we cannot draw *behind* a kid (segmentation comes in M4), so cape art
is only the side flaps that stick out past the body plus a collar; the middle is transparent.
Shoulders are at 25% and 75% of the image width when `width` is 2.0.

Placeholder art comes from `python scripts/make_placeholder_art.py`. Replace any PNG with your own art
of the same layout; no code changes needed.
