"""Original costume art for the 12 party character slots (D20, D21).

    python scripts/make_character_slots.py

The repo is public, so this draws simple ORIGINAL costume pieces in each slot's colours (puppy
ears and nose; hero mask and cape). It does not draw the characters themselves. To use
recognisable character images at the party, put PNGs with the same file names in the git-ignored
assets/private/<slot>/ folder: they replace these files on the NUC only (D12, docs/ADDING_A_COSTUME.md).
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_placeholder_art import EFFECTS, canvas, cape, save  # noqa: E402

# Colours are an original party palette, deliberately NOT any character's colour scheme.
# Slot names and labels are neutral (D27); the private art for a slot goes in assets/private/<slot>/
# slot folder, label on the TV, fur / dark outline / inner-ear colour
PUPPIES = [
    ("celeste", "Celeste", (240, 140, 180), (130, 50, 90), (255, 210, 225)),
    ("coral", "Coral", (150, 110, 210), (70, 40, 120), (215, 195, 245)),
    ("nube", "Nube", (110, 190, 120), (40, 100, 50), (200, 240, 205)),
    ("canela", "Canela", (240, 210, 90), (140, 110, 20), (255, 240, 190)),
    ("lila", "Lila", (90, 190, 190), (30, 100, 100), (195, 240, 240)),
    ("pecas", "Pecas", (170, 120, 90), (90, 55, 35), (230, 200, 180)),
]
# slot folder, label, mask colour, cape colour, emblem colour, emblem shape
HEROES = [
    ("saltarin", "Saltarín", (120, 60, 170), (240, 140, 40), (255, 240, 120), "circle"),
    ("robotin", "Robotín", (30, 150, 150), (240, 200, 60), (255, 255, 255), "diamond"),
    ("capitan-sol", "Capitán Sol", (230, 110, 40), (60, 140, 90), (255, 240, 200), "dots"),
    ("gigante-roca", "Gigante Roca", (220, 70, 140), (60, 90, 170), (255, 220, 240), "circle"),
    ("guerrero-trueno", "Guerrero Trueno", (60, 120, 200), (150, 200, 60), (255, 255, 200), "dots"),
    ("jaguar", "Jaguar", (240, 190, 50), (200, 60, 90), (255, 255, 255), "diamond"),
]


def rgba(c, a=255):
    return (*c, a)


def puppy(slot, label, fur, dark, inner):
    ears, d = canvas(420, 220)
    for x0, flip in ((20, 1), (250, -1)):  # rounded, slightly floppy ears
        tip = (x0 + (40 if flip > 0 else 110), 8)
        pts = [(x0, 215), tip, (x0 + 150, 215)]
        d.polygon(pts, fill=rgba(fur), outline=rgba(dark), width=6)
        d.polygon([(x0 + 30, 195), (tip[0] + 8 * flip, 55), (x0 + 120, 195)], fill=rgba(inner))
    nose, d = canvas(300, 150)
    d.ellipse((105, 25, 195, 85), fill=(40, 30, 35, 255))
    d.ellipse((125, 33, 150, 50), fill=(255, 255, 255, 120))
    d.arc((90, 60, 150, 120), 10, 160, fill=rgba(dark), width=6)
    d.arc((150, 60, 210, 120), 20, 170, fill=rgba(dark), width=6)
    thumb, _ = canvas(420, 420)
    thumb.alpha_composite(ears, (0, 60))
    thumb.alpha_composite(nose, (60, 250))
    save(slot, {"ears.png": ears, "nose.png": nose}, thumb)
    return {"name": label, "thumbnail": "thumb.png", "attachments": [
        {"image": "ears.png", "anchor": "head", "width": 2.0, "offset_y": -0.3, "rotate_with": "eyes"},
        {"image": "nose.png", "anchor": "face", "width": 1.2, "offset_y": 0.5, "rotate_with": "eyes"},
    ]}


def emblem(d, shape, cx, cy, r, color, dark):
    if shape == "circle":
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=rgba(color), outline=rgba(dark), width=5)
    elif shape == "diamond":
        d.polygon([(cx, cy - r), (cx + r * 0.7, cy), (cx, cy + r), (cx - r * 0.7, cy)], fill=rgba(color), outline=rgba(dark))
    elif shape == "dots":
        for dx in (-r * 0.6, 0, r * 0.6):
            d.ellipse((cx + dx - r * 0.22, cy - r * 0.22, cx + dx + r * 0.22, cy + r * 0.22), fill=rgba(color), outline=rgba(dark))


def hero(slot, label, mask_c, cape_c, emb_c, shape):
    dark_m = tuple(int(v * 0.45) for v in mask_c)
    dark_c = tuple(int(v * 0.5) for v in cape_c)
    cp = cape(rgba(cape_c), rgba(dark_c), trim=rgba(mask_c))
    m, d = canvas(500, 230)
    d.rounded_rectangle((10, 50, 490, 180), 65, fill=rgba(mask_c), outline=rgba(dark_m), width=6)
    for cx in (155, 345):  # eye holes ~0.38 of the width apart, like the other masks
        d.ellipse((cx - 60, 72, cx + 60, 156), fill=(0, 0, 0, 0), outline=rgba(dark_m), width=6)
    emblem(d, shape, 250, 40, 36, emb_c, dark_m)  # small badge on the forehead
    thumb, _ = canvas(500, 500)
    thumb.alpha_composite(cp.resize((500, 583)), (0, 0))
    thumb.alpha_composite(m, (0, 110))
    save(slot, {"cape.png": cp, "mask.png": m}, thumb.crop((0, 0, 500, 500)))
    return {"name": label, "thumbnail": "thumb.png", "attachments": [
        {"image": "cape.png", "anchor": "shoulders", "width": 2.0, "height_per_torso": 1.7,
         "offset_y": -0.08, "rotate_with": "shoulders"},
        {"image": "mask.png", "anchor": "face", "width": 1.35, "offset_y": -0.1, "rotate_with": "eyes"},
    ]}


def main():
    slots = []
    for args in PUPPIES:
        slots.append((args[0], puppy(*args)))
    for args in HEROES:
        slots.append((args[0], hero(*args)))
    for slot, manifest in slots:
        (EFFECTS / slot / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    index = EFFECTS / "index.json"
    old = [n for n in json.loads(index.read_text())["effects"] if n not in dict(slots)]
    # Floor page 1 = the pups, page 2 = the heroes (D11, D20, D27); the earlier costumes follow.
    index.write_text(json.dumps({"effects": [s for s, _ in slots] + old}, indent=2) + "\n")
    print("index:", [s for s, _ in slots] + old)


if __name__ == "__main__":
    main()
