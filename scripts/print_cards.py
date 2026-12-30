#!/usr/bin/env python3
"""Write a printable PDF of the command cards (ARCHITECTURE.md D28), one A4 page per card.

    python scripts/print_cards.py                 # -> command_cards.pdf, 17 cm tags

Print at 100% scale on matte paper (glossy paper reflects lights) and glue each page on cardboard.
Keep the white border around the tag, and hold the card without covering the black square.
Needs OpenCV (backend extras `pose` or `video`) and Pillow.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import cv2
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from kidsar.tags.cards import CARDS  # noqa: E402

DPI = 150
A4_CM = (21.0, 29.7)
INK = "#12203a"
LABELS = {"pick": "DISFRACES", "photo": "FOTO", "cancel": "PARAR",
          "balloons": "GLOBOS", "poses": "POSES", "stars": "ESTRELLAS", 
          "puppies": "MARCO PERRITOS", "heroes": "MARCO HÉROES", "cake": "MARCO PASTEL"}


def cm(v: float) -> int:
    return int(round(v / 2.54 * DPI))


def star(cx: float, cy: float, r: float) -> list[tuple[float, float]]:
    return [(cx + (r if i % 2 == 0 else r * 0.45) * math.sin(i * math.pi / 5),
             cy - (r if i % 2 == 0 else r * 0.45) * math.cos(i * math.pi / 5)) for i in range(10)]


def frame_icon(d: ImageDraw.ImageDraw, name: str, k: float) -> None:
    """A wavy picture frame in the colours of that frame, with a puppy, a mask or a cake inside."""
    colours = {"puppies": ("#5fcfa8", "#ff8c42"), "heroes": ("#8b5cf6", "#ffc93c"), "cake": ("#ff9ec4", "#fff3dc")}[name]

    def p(*v):
        return [x * k for x in v]

    for i in range(24):
        t = i * math.pi / 12
        x, y = 50 + 41 * max(-1, min(1, 1.3 * math.cos(t))), 50 + 37 * max(-1, min(1, 1.3 * math.sin(t)))
        d.ellipse(p(x - 8, y - 8, x + 8, y + 8), fill=colours[i % 2], outline=INK, width=int(1.5 * k))
    d.rounded_rectangle(p(11, 15, 89, 85), 12 * k, fill="white", outline=INK, width=int(3 * k))
    w = int(2.5 * k)
    if name == "puppies":
        d.ellipse(p(30, 27, 70, 73), fill="#c98a4b", outline=INK, width=w)
        d.ellipse(p(22, 32, 37, 66), fill="#7a4a24", outline=INK, width=w)
        d.ellipse(p(63, 32, 78, 66), fill="#7a4a24", outline=INK, width=w)
        d.ellipse(p(38, 50, 62, 72), fill="#fff3dc")
        d.ellipse(p(41, 41, 46, 48), fill=INK)
        d.ellipse(p(54, 41, 59, 48), fill=INK)
        d.ellipse(p(45, 51, 55, 59), fill=INK)
        d.arc(p(43, 55, 57, 67), 20, 160, fill=INK, width=w)
    elif name == "heroes":
        for x in (20, 48):  # goggle mask
            d.ellipse(p(x, 34, x + 32, 66), fill="#1fa79a", outline=INK, width=w)
        d.rectangle(p(42, 40, 58, 60), fill="#1fa79a")
        for x in (29, 57):
            d.ellipse(p(x, 42, x + 14, 58), fill="white", outline=INK, width=w)
            d.ellipse(p(x + 5, 47, x + 10, 54), fill=INK)
    else:
        for x in (39, 50, 61):
            d.rectangle(p(x - 2, 32, x + 2, 46), fill="#4cc9f0", outline=INK, width=int(k))
            d.ellipse(p(x - 3, 23, x + 3, 32), fill="#ffb703")
        d.rectangle(p(28, 46, 72, 74), fill="#ff9ec4", outline=INK, width=w)
        d.rectangle(p(28, 46, 72, 54), fill="white", outline=INK, width=w)


def draw_icon(name: str, size: int) -> Image.Image:
    """Simple shapes on a 100x100 grid, drawn at `size` pixels."""
    im = Image.new("RGB", (size, size), "white")
    d, k = ImageDraw.Draw(im), size / 100

    def p(*v):
        return [x * k for x in v]

    def line(*v, w=7, fill=INK):
        d.line(p(*v), fill=fill, width=int(w * k), joint="curve")

    if name == "pick":  # party mask on a stick
        line(84, 48, 84, 96, w=5)
        d.ellipse(p(6, 24, 54, 70), fill="#9b5de5")
        d.ellipse(p(46, 24, 94, 70), fill="#9b5de5")
        d.ellipse(p(19, 38, 41, 56), fill="white")
        d.ellipse(p(59, 38, 81, 56), fill="white")
    elif name == "photo":
        d.rounded_rectangle(p(34, 16, 66, 36), 5 * k, fill=INK)
        d.rounded_rectangle(p(6, 28, 94, 84), 10 * k, fill=INK)
        d.ellipse(p(29, 35, 71, 77), fill="white")
        d.ellipse(p(36, 42, 64, 70), fill="#4cc9f0")
    elif name == "cancel":
        d.regular_polygon((50 * k, 50 * k, 46 * k), 8, rotation=22.5, fill="#e02f44")
        d.rectangle(p(32, 32, 68, 68), fill="white")
    elif name == "balloons":
        for x, y, c in ((28, 34, "#ff4d6d"), (72, 34, "#3bceac"), (50, 26, "#ffd23f")):
            line(x, y + 24, 50, 96, w=2)
            d.ellipse(p(x - 19, y - 23, x + 19, y + 25), fill=c)
    elif name == "poses":  # arms up
        d.ellipse(p(39, 8, 61, 30), fill=INK)
        line(50, 30, 50, 64)
        line(18, 14, 34, 42, 66, 42, 82, 14)
        line(30, 95, 50, 63, 70, 95)
    elif name == "stars":
        d.polygon([(x * k, y * k) for x, y in star(50, 53, 48)], fill="#ffb703")
    elif name in ("puppies", "heroes", "cake"):  # the picture frame itself, small, with its theme inside
        frame_icon(d, name, k)
    else:
        raise ValueError(f"no picture for card {name!r}")
    return im


def card_page(tag_id: int, name: str, size_cm: float) -> Image.Image:
    page = Image.new("RGB", (cm(A4_CM[0]), cm(A4_CM[1])), "white")
    dictionary = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    side = cm(size_cm)
    top = page.height - side - (page.width - side) // 2  # same white margin left, right and below
    page.paste(Image.fromarray(cv2.aruco.generateImageMarker(dictionary, tag_id, side, borderBits=1)),
               ((page.width - side) // 2, top))
    icon = cm(6.0)
    page.paste(draw_icon(name, icon), ((page.width - icon) // 2, cm(0.8)))
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", cm(1.7))
    except OSError:
        font = ImageFont.load_default(cm(1.7))
    ImageDraw.Draw(page).text((page.width // 2, cm(8.0)), LABELS[name], fill=INK, font=font, anchor="mm")
    return page


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="command_cards.pdf")
    ap.add_argument("--size-cm", type=float, default=17.0, help="tag side, black square included")
    a = ap.parse_args()
    if not 5 <= a.size_cm <= 17:
        ap.error("--size-cm must be between 5 and 17 (bigger does not fit on A4 with its white border)")
    pages = [card_page(i, name, a.size_cm) for i, name in CARDS.items()]
    pages[0].save(a.out, save_all=True, append_images=pages[1:], resolution=DPI)
    print(f"wrote {a.out}: {len(pages)} cards ({', '.join(CARDS.values())}), {a.size_cm:g} cm tags")


if __name__ == "__main__":
    main()
