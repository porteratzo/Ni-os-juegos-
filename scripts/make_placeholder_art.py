"""Generates the original placeholder costume art. Replace the PNGs any time; the code does not care.

Run from anywhere: python scripts/make_placeholder_art.py
Needs Pillow. Each costume is a folder in frontend/effects/ with a manifest.json (written by hand).
"""
from math import cos, pi, sin
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

EFFECTS = Path(__file__).resolve().parents[1] / "frontend" / "effects"


def font(size):
    try:
        return ImageFont.truetype("DejaVuSans-Bold.ttf", size)
    except OSError:
        return ImageFont.load_default()


def canvas(w, h):
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    return im, ImageDraw.Draw(im)


def star(d, cx, cy, r, fill, outline=None):
    pts = []
    for i in range(10):
        a = -pi / 2 + i * pi / 5
        rr = r if i % 2 == 0 else r * 0.45
        pts.append((cx + rr * cos(a), cy + rr * sin(a)))
    d.polygon(pts, fill=fill, outline=outline)


def save(name, files, thumb_from):
    out = EFFECTS / name
    out.mkdir(parents=True, exist_ok=True)
    for fname, im in files.items():
        im.save(out / fname)
    thumb_from.thumbnail((120, 120))
    thumb_from.save(out / "thumb.png")
    print("wrote", out)


def red_cap():
    im, d = canvas(400, 260)
    d.pieslice((40, 20, 360, 340), 180, 360, fill=(214, 40, 40, 255), outline=(120, 10, 10, 255), width=6)  # dome
    d.rounded_rectangle((20, 170, 380, 235), 30, fill=(190, 30, 30, 255), outline=(120, 10, 10, 255), width=6)  # brim
    d.ellipse((150, 60, 250, 150), fill=(255, 255, 255, 255), outline=(120, 10, 10, 255), width=4)  # badge
    d.text((200, 106), "N", fill=(214, 40, 40, 255), font=font(72), anchor="mm")
    save("mario-cap", {"cap.png": im}, im.copy())


def cape(color, dark, trim=None):
    """Cape seen from the front: only the side flaps that stick out past the body, plus a collar.

    We cannot draw *behind* a kid without a person mask (segmentation arrives in M4), so the middle,
    where the body is, stays transparent. Shoulders sit at x = 25% and 75% of the image width.
    """
    w, h = 600, 700
    im, d = canvas(w, h)
    wave = [(x, h - 30 + 22 * sin(x / w * 6 * pi)) for x in range(w, -1, -20)]
    d.polygon([(140, 20), (460, 20)] + wave, fill=color, outline=dark)
    # Cut out the body: a trapezoid from just inside the shoulders down past the hips.
    d.polygon([(170, 30), (430, 30), (405, h), (195, h)], fill=(0, 0, 0, 0))
    # Fold lines on the flaps.
    for x0, x1 in ((120, 60), (155, 130), (480, 540), (445, 470)):
        d.line([(x0 + (300 - x0) * 0.1, 60), (x1, h - 60)], fill=dark, width=4)
    # Collar across the shoulders, with a round clasp in the middle.
    d.rounded_rectangle((120, 0, 480, 46), 23, fill=trim or dark, outline=dark, width=4)
    d.ellipse((270, 0, 330, 60), fill=(255, 210, 60, 255), outline=(150, 100, 0, 255), width=4)
    return im


def superhero():
    c = cape((200, 30, 40, 255), (110, 10, 20, 255))
    m, d = canvas(500, 200)
    blue, dark = (30, 70, 200, 255), (10, 30, 100, 255)
    d.rounded_rectangle((10, 40, 490, 170), 65, fill=blue, outline=dark, width=6)
    d.polygon([(10, 80), (0, 20), (70, 45)], fill=blue)  # little wing tips
    d.polygon([(490, 80), (500, 20), (430, 45)], fill=blue)
    for cx in (155, 345):  # eye holes; eyes are ~0.38 of the mask width apart
        d.ellipse((cx - 62, 62, cx + 62, 148), fill=(0, 0, 0, 0), outline=dark, width=6)
    thumb, _ = canvas(500, 500)
    thumb.alpha_composite(c.resize((500, 583)), (0, 0))
    thumb.alpha_composite(m, (0, 120))
    save("superheroe", {"cape.png": c, "mask.png": m}, thumb.crop((0, 0, 500, 500)))


def wizard():
    im, d = canvas(400, 520)
    purple, dark = (90, 40, 170, 255), (45, 15, 90, 255)
    d.polygon([(200, 0), (330, 430), (70, 430)], fill=purple, outline=dark, width=6)  # cone
    d.polygon([(200, 0), (245, 40), (215, 30)], fill=dark)  # bent tip shading
    d.ellipse((0, 400, 400, 510), fill=purple, outline=dark, width=6)  # brim
    d.rectangle((80, 390, 320, 430), fill=(255, 210, 60, 255))  # band
    for cx, cy, r in ((200, 180, 34), (160, 300, 22), (255, 320, 18), (215, 90, 14)):
        star(d, cx, cy, r, (255, 225, 80, 255))
    cp = cape((60, 30, 130, 255), (30, 10, 70, 255), trim=(255, 210, 60, 255))
    save("mago", {"hat.png": im, "cape.png": cp}, im.copy())


def royal():
    im, d = canvas(400, 260)
    gold, dark = (250, 200, 40, 255), (150, 100, 0, 255)
    pts = [(20, 240), (20, 70), (90, 150), (140, 20), (200, 130), (260, 20), (310, 150), (380, 70), (380, 240)]
    d.polygon(pts, fill=gold, outline=dark, width=6)
    d.rectangle((20, 190, 380, 240), fill=(230, 170, 20, 255), outline=dark, width=6)
    for cx, col in ((110, (220, 30, 60, 255)), (200, (40, 140, 230, 255)), (290, (30, 180, 90, 255))):
        d.ellipse((cx - 20, 195, cx + 20, 235), fill=col, outline=dark, width=3)
    for x, y in ((20, 70), (140, 20), (260, 20), (380, 70)):
        d.ellipse((x - 14, y - 14, x + 14, y + 14), fill=(255, 255, 255, 255), outline=dark, width=3)
    cp = cape((180, 20, 50, 255), (100, 0, 25, 255), trim=(250, 250, 250, 255))
    save("realeza", {"crown.png": im, "cape.png": cp}, im.copy())


def kitten():
    ears, d = canvas(400, 200)
    fur, dark, pink = (250, 160, 60, 255), (140, 70, 10, 255), (255, 170, 190, 255)
    for x0 in (20, 240):
        d.polygon([(x0, 195), (x0 + 30, 5), (x0 + 140, 195)], fill=fur, outline=dark, width=6)
        d.polygon([(x0 + 30, 175), (x0 + 42, 50), (x0 + 110, 175)], fill=pink)
    nose, d = canvas(400, 160)
    d.polygon([(170, 40), (230, 40), (200, 80)], fill=pink, outline=dark, width=4)
    for side in (-1, 1):
        for dy in (-25, 0, 25):
            d.line([(200 + side * 60, 70), (200 + side * 195, 70 + dy * 2)], fill=(40, 30, 30, 255), width=5)
    d.arc((150, 60, 205, 120), 0, 150, fill=dark, width=5)  # smile
    d.arc((195, 60, 250, 120), 30, 180, fill=dark, width=5)
    thumb, _ = canvas(400, 400)
    thumb.alpha_composite(ears, (0, 40))
    thumb.alpha_composite(nose, (0, 220))
    save("gatito", {"ears.png": ears, "nose.png": nose}, thumb)


if __name__ == "__main__":
    red_cap()
    superhero()
    wizard()
    royal()
    kitten()
