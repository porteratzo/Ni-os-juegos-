#!/usr/bin/env python3
"""Draw the 4 full backgrounds (ARCHITECTURE.md D30) as SVG files in frontend/display/backgrounds/.

    python scripts/make_backgrounds.py

Original scenes made of plain shapes; nothing is copied from a show, film or game. The lower ~40% of
each picture is open ground, because that is where the kids stand. Pure Python, no dependencies.
"""

from __future__ import annotations

import math
import random
from pathlib import Path

W, H = 1920, 1080
OUT = Path(__file__).resolve().parents[1] / "frontend" / "display" / "backgrounds"


def el(tag, body="", **kw):
    a = " ".join(f'{k.rstrip("_").replace("_", "-")}="{round(v, 1) if isinstance(v, float) else v}"' for k, v in kw.items())
    return f"<{tag} {a}>{body}</{tag}>" if body else f"<{tag} {a}/>"


def rect(x, y, w, h, fill, r=0, **k): return el("rect", x=x, y=y, width=w, height=h, rx=r, fill=fill, **k)
def circ(x, y, r, fill, **k): return el("circle", cx=x, cy=y, r=r, fill=fill, **k)
def oval(x, y, rx, ry, fill, **k): return el("ellipse", cx=x, cy=y, rx=rx, ry=ry, fill=fill, **k)
def path(d, fill="none", **k): return el("path", d=d, fill=fill, **k)
def poly(pts, fill, **k): return el("polygon", points=" ".join(f"{x:.1f},{y:.1f}" for x, y in pts), fill=fill, **k)
def group(items, **k): return el("g", "".join(items), **k)


def gradient(name, *stops, radial=False):
    s = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops)
    return (f'<radialGradient id="{name}">{s}</radialGradient>' if radial
            else f'<linearGradient id="{name}" x1="0" y1="0" x2="0" y2="1">{s}</linearGradient>')


def cloud(x, y, s, fill="#fff", op=.95):
    return group([oval(0, 0, 120, 34, fill), circ(-48, -20, 40, fill), circ(8, -38, 54, fill), circ(62, -16, 36, fill)],
                 transform=f"translate({x} {y}) scale({s})", opacity=op)


def bunting(x0, y0, x1, y1, sag, n, colors):
    out = [path(f"M{x0} {y0} Q{(x0 + x1) / 2} {(y0 + y1) / 2 + 2 * sag} {x1} {y1}", stroke="#fff", stroke_width=5)]

    def at(t):
        mx, my = (x0 + x1) / 2, (y0 + y1) / 2 + 2 * sag
        return ((1 - t) ** 2 * x0 + 2 * t * (1 - t) * mx + t * t * x1, (1 - t) ** 2 * y0 + 2 * t * (1 - t) * my + t * t * y1)
    for i in range(n):
        a, b = at((i + .12) / n), at((i + .88) / n)
        out.append(poly([a, b, ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + 52)], colors[i % len(colors)]))
    return "".join(out)


def garden():
    rng = random.Random(3)
    p = [rect(0, 0, W, H, "url(#sky)"), circ(1590, 170, 190, "#fff3b8", opacity=.45), circ(1590, 170, 105, "#ffd95a")]
    p += [cloud(330, 150, 1.0), cloud(1130, 120, .8), cloud(820, 260, .55, op=.8)]
    p += [path("M0 560 Q330 400 760 540 T1500 500 T1920 540 V800 H0Z", "#a5dcae"), path("M0 640 Q480 520 1000 620 T1920 590 V900 H0Z", "#7fcf8f")]
    for x in range(-10, W, 74):  # picket fence
        p.append(path(f"M{x} 700 V575 L{x + 25} 545 L{x + 50} 575 V700Z", "#fffaf0"))
    p += [rect(0, 600, W, 16, "#f1e6d2"), rect(0, 655, W, 16, "#f1e6d2"), rect(0, 690, W, 390, "url(#grass)")]
    # big tree with a rope swing
    p += [path("M215 760 Q262 560 236 330 L336 330 Q322 560 382 760Z", "#9a6a45"), path("M300 420 Q430 380 560 392", stroke="#9a6a45", stroke_width=30, stroke_linecap="round")]
    for x, y, r, c in ((120, 250, 150, "#3f9d63"), (430, 230, 160, "#3f9d63"), (280, 130, 180, "#4fb574"), (560, 310, 95, "#4fb574"), (40, 340, 100, "#4fb574"), (230, 280, 120, "#5cc483")):
        p.append(circ(x, y, r, c))
    p += [circ(x, y, 13, "#ff8a5c") for x, y in ((90, 200), (200, 95), (340, 200), (470, 170), (420, 310), (150, 330), (560, 290))]
    p += [path("M500 392 V640 M590 392 V640", stroke="#e8d3a8", stroke_width=6), rect(478, 638, 134, 18, "#e0564f", 8)]
    p.append(bunting(620, 250, 1920, 230, 85, 15, ["#ff6b81", "#ffd23f", "#4cc9f0", "#9b7bff", "#ff9f5a"]))
    # party tables
    for x, y, s, c in ((1150, 700, 1, "#ff8fa8"), (1545, 735, 1.05, "#6cc6f2")):
        g = [rect(20, 60, 14, 105, "#b98256"), rect(286, 60, 14, 105, "#b98256"), rect(0, 44, 320, 22, c, 8)]
        g += [path("M0 60 " + "".join(f"q20 44 40 0 " for _ in range(8)) + "Z", c)]
        g += [rect(108, -14, 104, 58, "#fff1d6", 10), path("M108 4 q13 26 26 0 t26 0 t26 0 t26 0 V-8 q0 -10 -10 -10 H118 q-10 0 -10 10Z", "#b28dff")]
        for i in range(3):
            g += [rect(130 + i * 28, -46, 7, 30, "#4cc9f0"), oval(133.5 + i * 28, -54, 6, 10, "#ffb347")]
        g += [path("M34 44 l-8 -34 h34 l-8 34Z", "#ffd23f"), path("M262 44 l-8 -34 h34 l-8 34Z", "#ff9f5a")]
        p.append(group(g, transform=f"translate({x} {y}) scale({s})"))
    for x, y, c in ((1010, 380, "#ff6b81"), (1070, 330, "#ffd23f"), (1125, 395, "#4cc9f0")):
        p += [path(f"M{x} {y + 55} Q{x + 20} 600 1068 742", stroke="#fff", stroke_width=3), oval(x, y, 43, 53, c), oval(x - 14, y - 18, 9, 14, "#fff", opacity=.5)]
    p.append(path("M1040 742 h56 l-9 34 h-38Z", "#9b7bff"))
    for _ in range(75):
        y = rng.uniform(800, 1070); x = rng.uniform(0, W); r = 4 + (y - 780) / 45
        c = rng.choice(["#fff", "#ffe066", "#ff9ebb", "#c3a6ff"])
        p += [circ(x + r * 1.1 * math.cos(a), y + r * 1.1 * math.sin(a), r * .8, c) for a in (0, 1.57, 3.14, 4.71)] + [circ(x, y, r * .7, "#ffb347")]
    return p, [gradient("sky", (0, "#69c3f2"), (.6, "#d9f3fb")), gradient("grass", (0, "#8ddb7b"), (1, "#5cbb66"))]


def beach():
    rng = random.Random(8)
    p = [rect(0, 0, W, 520, "url(#sky)"), circ(420, 190, 170, "#fff", opacity=.3), circ(420, 190, 95, "#fff2a8")]
    p += [cloud(900, 140, 1), cloud(1500, 230, .8), cloud(140, 330, .55, op=.8)]
    p += [path("M1180 470 Q1330 330 1500 420 Q1620 350 1790 470Z", "#6bbf9c"), path("M1240 470 Q1350 390 1480 470Z", "#86d0ae")]
    p += [rect(0, 465, W, 260, "url(#sea)")]
    for i, y in enumerate((510, 555, 605)):
        p += [path(f"M{x} {y} q28 -15 56 0 t56 0", stroke="#c9f4f6", stroke_width=6, stroke_linecap="round", opacity=.7) for x in range(-40 + i * 90, W, 300)]
    p.append(group([path("M-95 0 H105 L70 48 H-62Z", "#e76f51"), rect(-4, -170, 8, 172, "#8b5e3c"), path("M10 -165 Q110 -90 100 -18 H10Z", "#fff7e6"), path("M-10 -140 Q-80 -80 -75 -18 H-10Z", "#ffd166")], transform="translate(760 500)"))
    p += [path("M0 690 Q240 640 520 676 T1080 664 T1560 680 T1920 650 V1080 H0Z", "#f7fdff"), path("M0 712 Q240 662 520 698 T1080 686 T1560 702 T1920 672 V1080 H0Z", "url(#sand)")]
    # palm, leaning in from the right
    p += [path("M1790 900 Q1720 620 1810 330 L1850 338 Q1780 620 1862 900Z", "#b0774a")]
    p += [path(f"M{1760 - abs(k % 2) * 3} {860 - k * 60} q45 16 82 -4", stroke="#8f5d38", stroke_width=6) for k in range(8)]
    for a, l in ((-165, 330), (-140, 300), (-100, 260), (-55, 260), (-20, 280), (165, 300), (18, 230)):
        r = math.radians(a); x, y = 1830 + l * math.cos(r), 335 + l * math.sin(r) + 90; mx, my = 1830 + l * .55 * math.cos(r), 335 + l * .55 * math.sin(r) - 50
        p.append(path(f"M1830 335 Q{mx:.0f} {my:.0f} {x:.0f} {y:.0f} Q{mx:.0f} {my + 85:.0f} 1830 335Z", "#3fae7a" if a % 2 else "#57c48c"))
    p += [circ(1812, 352, 19, "#7a4a2b"), circ(1848, 356, 19, "#8b5a35")]
    # sandcastles
    def castle(x, y, s):
        c, d = "#e9b872", "#d49d55"
        g = [rect(-150, -100, 300, 110, c)] + [rect(-150 + i * 50, -124, 28, 28, c) for i in range(6)]
        for tx, h in ((-185, 185), (115, 185), (-45, 250)):
            g += [rect(tx, -h, 80, h + 10, c)] + [rect(tx - 6 + i * 34, -h - 24, 24, 26, c) for i in range(3)] + [rect(tx, -h + 34, 80, 8, d), path(f"M{tx + 28} {-h + 100} v-26 a12 12 0 0 1 24 0 v26Z", d)]
        g += [path("M-28 10 v-46 a28 28 0 0 1 56 0 v46Z", d), rect(-7, -350, 6, 80, "#fff"), poly([(-1, -350), (62, -328), (-1, -306)], "#ff6b81"), oval(0, 14, 235, 22, "#e3b468")]
        g += [circ(-105, -50, 11, "#fff"), circ(105, -55, 11, "#ffb5a7"), circ(-70, -30, 8, "#ffb5a7")]
        return group(g, transform=f"translate({x} {y}) scale({s})")
    p += [castle(330, 850, 1), castle(1330, 800, .62)]
    p.append(group([path("M-42 -70 H42 L30 20 H-30Z", "#4cc9f0"), rect(-46, -82, 92, 18, "#2aa7cf", 6), path("M-38 -80 Q0 -150 38 -80", stroke="#fff", stroke_width=6), rect(70, -100, 12, 90, "#ffd23f", 5), path("M56 -20 h40 v26 q-20 34 -40 0Z", "#ff6b81")], transform="translate(620 880)"))
    p.append(group([rect(-5, -260, 10, 290, "#fff")] + [path(f"M0 -345 Q{-190 + i * 76} -320 {-190 + i * 76} -215 h76 Q{-114 + i * 76} -320 0 -345Z", c) for i, c in enumerate(("#ff6b81", "#fff7e6", "#ff6b81", "#fff7e6", "#ff6b81"))], transform="translate(1560 850) rotate(8)"))
    p.append(poly([(1430, 880), (1700, 880), (1750, 930), (1400, 930)], "#7bdff2")); p.append(poly([(1520, 880), (1570, 880), (1575, 930), (1510, 930)], "#fff"))
    for _ in range(120):
        p.append(circ(rng.uniform(0, W), rng.uniform(760, 1075), rng.uniform(2, 5), "#dba963", opacity=.7))
    for _ in range(9):
        x, y = rng.uniform(60, W - 60), rng.uniform(960, 1060); c = rng.choice(["#ffb5a7", "#fff", "#ffd6e0"])
        p.append(path(f"M{x:.0f} {y:.0f} l-20 -20 a21 21 0 0 1 40 0Z", c))
    return p, [gradient("sky", (0, "#4fb9ee"), (1, "#d3f3fa")), gradient("sea", (0, "#1f9ec9"), (1, "#66d3d6")), gradient("sand", (0, "#fbe0a6"), (1, "#f0c27c"))]


def city():
    rng = random.Random(21)
    p = [rect(0, 0, W, H, "url(#sky)")]
    p += [circ(rng.uniform(0, W), rng.uniform(0, 430), rng.uniform(1.5, 4), "#fff", opacity=round(rng.uniform(.4, 1), 2)) for _ in range(130)]
    p += [circ(1480, 190, 170, "#ffe9b8", opacity=.18), circ(1480, 190, 105, "#ffedc2"), circ(1445, 165, 18, "#f3d79c"), circ(1510, 225, 26, "#f3d79c"), circ(1520, 145, 12, "#f3d79c")]
    p += [cloud(420, 250, .9, "#6a5fb5", .5), cloud(1130, 330, .8, "#6a5fb5", .5), cloud(1760, 340, .7, "#6a5fb5", .5)]

    def row(base, colors, lo, hi, wmin, wmax, lit, cell):
        x, out = -20, []
        while x < W:
            w, h, c = rng.randint(wmin, wmax), rng.randint(lo, hi), rng.choice(colors); y = base - h; roof = rng.randrange(5)
            out.append(rect(x, y, w, h + 5, c, 6))
            if roof == 0: out.append(path(f"M{x} {y + 3} Q{x + w / 2} {y - w * .7} {x + w} {y + 3}Z", c))
            if roof == 1: out += [rect(x + w / 2 - 3, y - 60, 6, 62, c), circ(x + w / 2, y - 62, 8, "#ff6b81")]
            if roof == 2: out.append(poly([(x, y + 3), (x + w, y + 3), (x + w, y - 48)], c))
            if roof == 3: out += [rect(x + w * .25, y - 24, w * .5, 28, c)]
            n = max(2, int((w - 16) // cell)); gap = (w - n * cell * .55) / (n + 1)
            for i in range(n):
                for yy in range(int(y + 22), int(base - 15), int(cell * 1.25)):
                    if rng.random() < lit:
                        out.append(rect(x + gap + i * (cell * .55 + gap), yy, cell * .55, cell * .7, rng.choice(["#ffe08a", "#ffd166", "#ffc2d9", "#a8e6ff"]), 3))
            x += w + rng.randint(-4, 14)
        return out
    p += row(760, ["#3d3a86", "#443f92"], 200, 390, 90, 150, .3, 26)
    p += row(780, ["#2c2a6b", "#332e78", "#2a3473"], 130, 330, 120, 210, .5, 36)
    # rooftop: low wall, tiles, string lights, plants, water tank
    p += [rect(0, 700, W, 74, "#8a5a83", 0), rect(0, 684, W, 26, "#b57ba6", 8)]
    p += [rect(x + (30 if r else 0), 716 + r * 28, 52, 20, "#9a6893", 4) for r in range(2) for x in range(-30, W, 64)]
    p += [rect(0, 774, W, 306, "url(#roof)")]
    p += [path(f"M{960 + k * 130} 774 L{960 + k * 330} 1080", stroke="#5a4787", stroke_width=5) for k in range(-9, 10)]
    p += [path(f"M0 {y} H{W}", stroke="#5a4787", stroke_width=5) for y in (815, 875, 960)]
    p += [rect(120, 330, 14, 400, "#5b3f6b"), rect(1790, 330, 14, 400, "#5b3f6b"), path("M127 340 Q960 640 1797 340", stroke="#2a2352", stroke_width=6)]
    for i in range(1, 16):
        t = i / 16; x = (1 - t) ** 2 * 127 + 2 * t * (1 - t) * 960 + t * t * 1797; y = (1 - t) ** 2 * 340 + 2 * t * (1 - t) * 640 + t * t * 340; c = ["#ffd23f", "#ff8fa8", "#7be0ff", "#a5f0b5"][i % 4]
        p += [circ(x, y + 22, 34, c, opacity=.22), rect(x - 6, y, 12, 12, "#2a2352"), oval(x, y + 25, 13, 17, c)]
    p.append(group([path("M-70 0 L-85 130 M70 0 L85 130 M0 0 V130", stroke="#4b3358", stroke_width=14), rect(-95, -170, 190, 180, "#c98a5e", 10), poly([(-108, -165), (108, -165), (0, -250)], "#e06c75"), rect(-95, -120, 190, 10, "#a66d45"), rect(-95, -45, 190, 10, "#a66d45")], transform="translate(330 690)"))
    for x in (1560, 1680):
        p.append(group([circ(0, -70, 48, "#3fae7a"), circ(-34, -45, 34, "#57c48c"), circ(34, -45, 34, "#57c48c"), path("M-42 -30 H42 L32 45 H-32Z", "#ff9f5a")], transform=f"translate({x} 790)"))
    return p, [gradient("sky", (0, "#1b1650"), (.55, "#5a3f9e"), (.72, "#e07fa8")), gradient("roof", (0, "#7a62ab"), (1, "#9279c4"))]


def space():
    rng = random.Random(5)
    p = [rect(0, 0, W, H, "url(#sky)"), oval(700, 260, 800, 190, "#6d3fb0", opacity=.25, transform="rotate(-12 700 260)")]
    p += [circ(rng.uniform(0, W), rng.uniform(0, 620), rng.uniform(1.5, 4.5), rng.choice(["#fff", "#ffe9b8", "#bfe6ff"]), opacity=round(rng.uniform(.5, 1), 2)) for _ in range(170)]
    p += ['<g transform="translate(-330 0)">', oval(1500, 230, 265, 58, "none", stroke="#ffd6a0", stroke_width=22, transform="rotate(-16 1500 230)"), circ(1500, 230, 150, "url(#planet)")]
    p += [path("M1360 200 Q1500 250 1645 190 M1352 260 Q1500 315 1640 262", stroke="#ffcf9e", stroke_width=14, opacity=.6), path("M1245 303 Q1500 330 1755 157", stroke="#ffd6a0", stroke_width=22), "</g>"]
    p += [circ(330, 190, 78, "#63d2c6"), oval(305, 165, 26, 16, "#4ab8ad"), oval(355, 215, 32, 18, "#4ab8ad"), circ(820, 130, 36, "#ff9ebb"), circ(810, 122, 9, "#f27d9f")]
    p += [path("M980 90 L1130 40", stroke="#fff", stroke_width=5, opacity=.6, stroke_linecap="round"), circ(976, 92, 9, "#fff")]
    p += [path("M0 640 L180 540 L330 610 L520 500 L720 620 L960 545 L1180 625 L1400 530 L1640 620 L1920 520 V800 H0Z", "#6a4fa3"), path("M0 700 Q300 640 700 690 T1400 670 T1920 690 V1080 H0Z", "url(#ground)")]

    def dome(x, y, r, c):
        g = [path(f"M{-r} 0 A{r} {r} 0 0 1 {r} 0Z", c), path(f"M{-r * .82} -14 A{r * .82} {r * .82} 0 0 1 {-r * .1} {-r * .8} Q{-r * .5} {-r * .5} {-r * .55} -14Z", "#fff", opacity=.25), rect(-r - 14, -10, 2 * r + 28, 30, "#e8ecf8", 10)]
        g += [circ(r * k, -r * .34, r * .14, "#ffe08a", stroke="#e8ecf8", stroke_width=8) for k in (-.5, 0, .5)]
        return group(g, transform=f"translate({x} {y})")
    p += [rect(420, 640, 420, 52, "#c9d1ea", 20)] + [rect(x, 640, 12, 52, "#aab4d6") for x in range(470, 800, 60)]
    p += [dome(330, 700, 165, "#59b7e8"), dome(900, 700, 125, "#f58ab0")]
    p += [rect(1086, 480, 12, 220, "#e8ecf8"), path("M1030 470 Q1092 545 1154 470Z", "#e8ecf8"), path("M1092 480 V425", stroke="#e8ecf8", stroke_width=6), circ(1092, 420, 11, "#ff6b81")]
    # parked rocket: fat teardrop with three legs
    p.append(group([path("M-60 -60 L-120 30 M60 -60 L120 30 M0 -50 V30", stroke="#c9d1ea", stroke_width=16, stroke_linecap="round"), path("M-85 -60 Q-120 -230 0 -390 Q120 -230 85 -60Z", "#fff7e6"), path("M-50 -305 Q-26 -352 0 -390 Q26 -352 50 -305Z", "#ffb347"), path("M-90 -105 H90 L85 -60 H-85Z", "#7bd88f"), circ(0, -215, 38, "#59b7e8", stroke="#7bd88f", stroke_width=12), rect(-36, -60, 72, 24, "#8e97ba", 6)], transform="translate(1500 730)"))
    p += [group([rect(-95, -45, 190, 46, "#ffb347", 14), rect(-40, -95, 90, 54, "#bfe6ff", 14), circ(-62, 8, 28, "#3d3466"), circ(0, 8, 28, "#3d3466"), circ(62, 8, 28, "#3d3466"), path("M80 -45 V-110", stroke="#e8ecf8", stroke_width=6), circ(80, -112, 9, "#ff6b81")], transform="translate(1800 790)")]
    for x, y, r in ((180, 860, 95), (760, 820, 65), (1250, 900, 110), (1700, 990, 85), (560, 1000, 90), (980, 1030, 60)):
        p += [oval(x, y, r, r * .27, "#9a7fd1"), oval(x, y + r * .06, r * .84, r * .19, "#7f63ba")]
    for x, y, c in ((60, 780, "#63d2c6"), (1130, 780, "#ff9ebb"), (1390, 800, "#63d2c6")):
        p += [poly([(x - 28, y), (x - 38, y - 60), (x - 14, y - 85), (x + 2, y)], c), poly([(x - 4, y), (x + 8, y - 55), (x + 30, y - 40), (x + 28, y)], c, opacity=.75)]
    return p, [gradient("sky", (0, "#12103a"), (1, "#4a2f86")), gradient("ground", (0, "#a98be0"), (1, "#8467c2")), gradient("planet", (0, "#ffb37a"), (1, "#e8748f"))]


SCENES = {"garden": garden, "beach": beach, "city": city, "space": space}


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for name, make in SCENES.items():
        body, defs = make()
        f = OUT / f"{name}.svg"
        f.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
                     f"<defs>{''.join(defs)}</defs>\n" + "\n".join(body) + "\n</svg>\n")
        print(f"{f.name}: {f.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
