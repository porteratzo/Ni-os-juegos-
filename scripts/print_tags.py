#!/usr/bin/env python3
"""Write a printable PDF of the floor calibration tags (ARCHITECTURE.md D14).

    python scripts/print_tags.py                 # -> floor_tags.pdf, one 15 cm tag per A4 page
    python scripts/print_tags.py --size-cm 12 --out tags.pdf

Print at 100% scale ("actual size", not "fit to page") on matte paper; glossy paper reflects
lights and the camera misses the tag. Keep the white border around each tag. Lay the 4 tags at
the corners of the play area, in any order, then run the calibration (README, "Floor calibration").
Needs OpenCV (backend extras `pose` or `video`) and Pillow.
"""

from __future__ import annotations

import argparse

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

DPI = 150
A4_CM = (21.0, 29.7)
FLOOR_IDS = (0, 1, 2, 3)


def cm(v: float) -> int:
    return int(round(v / 2.54 * DPI))


def tag_page(tag_id: int, size_cm: float, label: str) -> Image.Image:
    page = Image.new("L", (cm(A4_CM[0]), cm(A4_CM[1])), 255)
    d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    side = cm(size_cm)
    marker = cv2.aruco.generateImageMarker(d, tag_id, side, borderBits=1)
    x, y = (page.width - side) // 2, (page.height - side) // 2
    page.paste(Image.fromarray(np.asarray(marker)), (x, y))
    draw = ImageDraw.Draw(page)
    try:
        font = ImageFont.truetype("DejaVuSans-Bold.ttf", cm(1.0))
    except OSError:
        font = ImageFont.load_default()
    draw.text((page.width // 2, y - cm(1.5)), label, fill=0, font=font, anchor="ms")
    draw.text((page.width // 2, y + side + cm(1.5)), f"{size_cm:g} cm · imprimir al 100%", fill=0,
              font=font, anchor="ma")
    return page


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default="floor_tags.pdf")
    ap.add_argument("--size-cm", type=float, default=15.0, help="tag side, black square included")
    a = ap.parse_args()
    if a.size_cm > A4_CM[0] - 3:
        ap.error("tag does not fit on A4 with a margin")
    pages = [tag_page(i, a.size_cm, f"Suelo {i}") for i in FLOOR_IDS]
    pages[0].save(a.out, save_all=True, append_images=pages[1:], resolution=DPI)
    print(f"wrote {a.out}: {len(pages)} pages, tags {list(FLOOR_IDS)}, {a.size_cm:g} cm")


if __name__ == "__main__":
    main()
