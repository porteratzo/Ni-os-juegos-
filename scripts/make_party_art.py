#!/usr/bin/env python3
"""Draw the party art as SVG files: 4 full backgrounds (D30) and the birthday picture frames (D33).

    python scripts/make_party_art.py     # -> frontend/display/backgrounds/*.svg, frontend/display/frames/*.svg

Everything here is an original design: characters, places and shapes are our own and are not taken from
any show, film or game. Backgrounds keep the lower ~40% as open ground, because the kids stand there.
Frames are transparent in the middle and leave an empty ribbon at the top; the game writes the names on it
(frontend/display/show/frame.js). Pure Python, no dependencies.
"""

from __future__ import annotations

import math
import random
from pathlib import Path

W, H = 1920, 1080
DISPLAY = Path(__file__).resolve().parents[1] / "frontend" / "display"
PARTY = ["#ff5d7a", "#ffc93c", "#2ec4b6", "#4aa8ff", "#a06cff", "#ff914d"]


# --- drawing helpers ---------------------------------------------------------------------------------

def el(tag, body="", **kw):
    a = " ".join(f'{k.rstrip("_").replace("_", "-")}="{round(v, 1) if isinstance(v, float) else v}"' for k, v in kw.items())
    return f"<{tag} {a}>{body}</{tag}>" if body else f"<{tag} {a}/>"


def rect(x, y, w, h, fill, r=0, **k): return el("rect", x=x, y=y, width=w, height=h, rx=r, fill=fill, **k)
def circ(x, y, r, fill, **k): return el("circle", cx=x, cy=y, r=r, fill=fill, **k)
def oval(x, y, rx, ry, fill, **k): return el("ellipse", cx=x, cy=y, rx=rx, ry=ry, fill=fill, **k)
def path(d, fill="none", **k): return el("path", d=d, fill=fill, **k)
def line(d, color, w, **k): return path(d, stroke=color, stroke_width=w, stroke_linecap="round", stroke_linejoin="round", **k)
def poly(pts, fill, **k): return el("polygon", points=" ".join(f"{x:.1f},{y:.1f}" for x, y in pts), fill=fill, **k)
def group(items, **k): return el("g", "".join(items), **k)
def at(x, y, items, s=1.0, rot=0.0, flip=False, **k):
    return group(items, transform=f"translate({x:.1f} {y:.1f}) rotate({rot:.1f}) scale({-s if flip else s:.3f} {s:.3f})", **k)


def shade(*items): return group(items, filter="url(#shade)")          # light top-left, shadow bottom-right
def ink(*items): return group(items, filter="url(#ink)")              # bold outline around the whole shape
def toon(*items): return ink(shade(*items))


def gradient(name, *stops, radial=False):
    s = "".join(f'<stop offset="{o}" stop-color="{c}"/>' for o, c in stops)
    return (f'<radialGradient id="{name}">{s}</radialGradient>' if radial
            else f'<linearGradient id="{name}" x1="0" y1="0" x2="0" y2="1">{s}</linearGradient>')


def filters(ink_color, width=5):
    box = 'x="-20%" y="-20%" width="140%" height="140%" color-interpolation-filters="sRGB"'
    return (f'<filter id="ink" {box}><feMorphology in="SourceAlpha" operator="dilate" radius="{width}" result="d"/>'
            f'<feGaussianBlur in="d" stdDeviation=".8" result="b"/><feFlood flood-color="{ink_color}"/><feComposite in2="b" operator="in" result="o"/>'
            '<feMerge><feMergeNode in="o"/><feMergeNode in="SourceGraphic"/></feMerge></filter>'
            f'<filter id="shade" {box}><feOffset in="SourceAlpha" dx="-9" dy="-11" result="a"/><feComposite in="SourceAlpha" in2="a" operator="out" result="s"/>'
            f'<feGaussianBlur in="s" stdDeviation="2.5" result="sb"/><feFlood flood-color="{ink_color}" flood-opacity=".32"/><feComposite in2="sb" operator="in" result="s1"/><feComposite in="s1" in2="SourceAlpha" operator="in" result="dark"/>'
            '<feOffset in="SourceAlpha" dx="7" dy="8" result="c"/><feComposite in="SourceAlpha" in2="c" operator="out" result="h"/><feGaussianBlur in="h" stdDeviation="2" result="hb"/><feFlood flood-color="#fff" flood-opacity=".5"/><feComposite in2="hb" operator="in" result="h1"/><feComposite in="h1" in2="SourceAlpha" operator="in" result="light"/>'
            '<feMerge><feMergeNode in="SourceGraphic"/><feMergeNode in="dark"/><feMergeNode in="light"/></feMerge></filter>'
            '<filter id="soft" x="-50%" y="-50%" width="200%" height="200%"><feGaussianBlur stdDeviation="16"/></filter>')


def dots(name, color, step=22, r=4, op=.18):
    return f'<pattern id="{name}" width="{step}" height="{step}" patternUnits="userSpaceOnUse" patternTransform="rotate(30)"><circle cx="{step / 2}" cy="{step / 2}" r="{r}" fill="{color}" opacity="{op}"/></pattern>'


def star(r, k=.5, n=5, rot=0.0):
    return [((r if i % 2 == 0 else r * k) * math.sin(math.pi * i / n + rot), -(r if i % 2 == 0 else r * k) * math.cos(math.pi * i / n + rot)) for i in range(2 * n)]


# --- shared props ------------------------------------------------------------------------------------

def cloud(x, y, s, fill="#ffffff"):
    return at(x, y, [toon(oval(0, 0, 130, 36, fill), circ(-55, -22, 44, fill), circ(8, -44, 62, fill), circ(70, -18, 40, fill))], s)


def balloon(x, y, c, s=1.0, tail=None):
    t = [line(f"M0 62 Q14 110 {tail[0] - x:.0f} {tail[1] - y:.0f}", "#fff", 4)] if tail else [line("M0 62 q16 34 -4 70 t6 60", "#fff", 4)]
    return at(x, y, t + [toon(oval(0, 0, 48, 60, c), poly([(-9, 70), (9, 70), (0, 54)], c)), oval(-17, -22, 9, 16, "#fff", opacity=.75, transform="rotate(20 -17 -22)")], s)


def bunting(x0, y0, x1, y1, sag, n, colors):
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2 + 2 * sag

    def p(t): return (1 - t) ** 2 * x0 + 2 * t * (1 - t) * cx + t * t * x1, (1 - t) ** 2 * y0 + 2 * t * (1 - t) * cy + t * t * y1
    flags = []
    for i in range(n):
        a, b = p((i + .1) / n), p((i + .9) / n); m = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2 + 60); c = colors[i % len(colors)]
        flags += [poly([a, b, m], c), circ((a[0] + b[0] + m[0]) / 3, (a[1] + b[1] + m[1]) / 3 - 3, 7, "#fff", opacity=.8)]
    return line(f"M{x0} {y0} Q{cx} {cy} {x1} {y1}", "#fffaf0", 7) + toon(*flags)


def cake(x, y, s, a, b):
    drip = "q11 30 24 0 q10 18 22 0 q12 34 26 0 q10 16 22 0 q12 28 26 0"
    g = [toon(rect(-92, -78, 184, 78, "#fff0d4", 14)), path(f"M-90 -66 {drip} q10 20 22 0 q10 24 38 0 V-66 q0 -14 -14 -14 H-78 q-12 0 -12 14Z", a),
         toon(rect(-60, -142, 120, 66, "#ffe3ec", 12)), path(f"M-59 -130 {drip} V-130 q0 -13 -13 -13 H-46 q-13 0 -13 13Z", b)]
    g += [circ(-70 + i * 28, -14, 8, PARTY[i % 6]) for i in range(6)]
    for i, c in enumerate(("#4aa8ff", "#ff5d7a", "#2ec4b6")):
        g += [toon(rect(-40 + i * 34, -182, 11, 42, c)), path(f"M{-34 + i * 34} -214 q15 20 0 30 q-15 -10 0 -30Z", "#ffb52e"), circ(-34 + i * 34, -193, 4, "#fff6c9")]
    return at(x, y, g, s)


def gift(x, y, s, c, r, rot=0.0):
    return at(x, y, [toon(rect(-52, -78, 104, 78, c, 8), rect(-60, -96, 120, 28, c, 8)), rect(-11, -96, 22, 96, r), line("M0 -98 C-60 -150 -66 -92 0 -98 C60 -150 66 -92 0 -98", r, 13)], s, rot)


def tufts(rng, n, y0, y1, colors):
    out = []
    for _ in range(n):
        y = rng.uniform(y0, y1); k = .5 + (y - y0) / (y1 - y0); x = rng.uniform(0, W)
        out.append(line(f"M{x:.0f} {y:.0f} q{-8 * k:.0f} {-14 * k:.0f} {-14 * k:.0f} {-18 * k:.0f} M{x:.0f} {y:.0f} v{-26 * k:.0f} M{x:.0f} {y:.0f} q{8 * k:.0f} {-14 * k:.0f} {14 * k:.0f} {-18 * k:.0f}", rng.choice(colors), round(4 * k, 1)))
    return out


def flower(x, y, r, c):
    return "".join(circ(x + r * math.cos(a * 1.257), y + r * math.sin(a * 1.257), r * .72, c) for a in range(5)) + circ(x, y, r * .62, "#ffb52e")


def rays(x, y, r0, r1, n, color, op):
    return group([poly([(x + r0 * math.cos(a), y + r0 * math.sin(a)), (x + r1 * math.cos(a - .07), y + r1 * math.sin(a - .07)), (x + r1 * math.cos(a + .07), y + r1 * math.sin(a + .07))], color)
                  for a in (i * 2 * math.pi / n for i in range(n))], opacity=op)


# --- backgrounds -------------------------------------------------------------------------------------

def garden():
    rng = random.Random(3)
    p = [rect(0, 0, W, H, "url(#sky)"), rays(1560, 190, 130, 2400, 18, "#fff", .16), circ(1560, 190, 190, "#fff3b0", opacity=.6, filter="url(#soft)"), toon(circ(1560, 190, 108, "#ffd23f"))]
    p += [cloud(880, 130, .95), cloud(1230, 260, .55), cloud(1830, 330, .6)]
    p += [shade(path("M-40 610 Q330 410 760 560 T1500 510 T1960 570 V820 H-40Z", "#a9dd8f"))]
    p += [toon(circ(x, y, r, c), circ(x + r, y + 12, r * .8, c)) for x, y, r, c in ((720, 560, 34, "#6cba6b"), (1010, 588, 28, "#59a85f"), (1360, 520, 36, "#6cba6b"), (1700, 535, 30, "#59a85f"))]
    p += [shade(path("M-40 670 Q480 540 1000 640 T1960 610 V900 H-40Z", "#7fcb72"))]
    p.append(ink(*[shade(path(f"M{x} 716 V592 L{x + 27} 556 L{x + 54} 592 V716Z", "#fff4dc")) + line(f"M{x + 18} 620 v26 M{x + 34} 660 v30", "#e2c79a", 4) for x in range(-20, W, 82)], rect(0, 612, W, 20, "#f2dcb4"), rect(0, 668, W, 20, "#f2dcb4")))
    p += [rect(0, 704, W, 376, "url(#grass)"), path("M0 704 " + "".join("q12 -22 24 0 " for _ in range(80)) + "V730 H0Z", "#8fdc6b")]
    p += [path("M980 1080 Q900 930 1090 860 T1060 712 H1130 Q1240 800 1180 880 T1290 1080Z", "#f0d9a4", opacity=.9)]
    p += [toon(oval(x, y, r, r * .36, "#d9c3a0")) for x, y, r in ((1098, 745, 32), (1150, 800, 42), (1105, 865, 52), (1060, 945, 66), (1130, 1035, 82))]
    # the big tree
    p += [toon(path("M168 800 Q268 640 232 330 L360 330 Q330 620 470 806 Q400 780 372 812 Q320 776 276 812 Q230 780 168 800Z", "#9b6238"), path("M320 470 Q460 400 640 420 L640 392 Q470 356 318 400Z", "#9b6238"))]
    p += [line("M270 720 Q296 600 282 470 M330 740 Q316 640 318 560 M250 640 q14 -30 8 -70", "#6e4021", 6), toon(oval(302, 592, 30, 42, "#5b341b")), circ(293, 585, 6, "#fff"), circ(313, 585, 6, "#fff")]
    leaves = [(110, 270, 150, "#2f8f4e"), (470, 250, 165, "#2f8f4e"), (620, 330, 105, "#3aa35a"), (290, 140, 200, "#3aa35a"), (30, 370, 110, "#3aa35a"), (225, 300, 135, "#4fbd68"), (430, 150, 120, "#4fbd68")]
    p.append(ink(*[shade(circ(x, y, r, c)) for x, y, r, c in leaves]))
    for x, y, r, _ in leaves:
        for _ in range(int(r / 16)):
            a, q = rng.uniform(0, 6.28), rng.uniform(0, r * .75)
            p.append(line(f"M{x + q * math.cos(a) - 12:.0f} {y + q * math.sin(a):.0f} q12 14 24 0", "#24733e", 5, opacity=.6))
    p += [toon(circ(x, y, 18, "#ff7043")) + line(f"M{x} {y - 17} q3 -12 11 -13", "#24733e", 5) for x, y in ((90, 220), (215, 95), (375, 215), (500, 160), (520, 320), (150, 370), (640, 330))]
    p += [line("M560 408 V655 M664 408 V655", "#f1ddb0", 8), toon(rect(536, 650, 152, 24, "#ff5d7a", 10))]
    p.append(bunting(650, 260, 1940, 270, 80, 13, PARTY))
    p += [balloon(x, y, c, 1, (820, 735)) for x, y, c in ((750, 420, "#a06cff"), (888, 408, "#2ec4b6"), (820, 350, "#ff5d7a"))] + [gift(820, 775, .8, "#ffc93c", "#ff5d7a")]
    p += tufts(rng, 60, 780, 1070, ["#4fae52", "#5fbf5c", "#3f9a49"])
    p += [toon(flower(rng.uniform(20, W - 20), y, 6 + (y - 790) / 28, rng.choice(["#ffffff", "#ffd9e6", "#ff9ebb", "#d3bcff", "#fff0a8"]))) for y in sorted(rng.uniform(800, 1062) for _ in range(34))]
    for x, y, s, c, d in ((1330, 800, .92, "#ff7f9a", "#ffd0dc"), (1690, 850, 1.05, "#4aa8ff", "#cfe6ff")):
        g = [toon(rect(-150, -10, 20, 110, "#9b6238"), rect(130, -10, 20, 110, "#9b6238"))]
        g.append(toon(path("M-185 -44 H185 L196 20 " + "".join("q-14 34 -28 0 " for _ in range(14)) + "Z", c)))
        g += [rect(-170 + i * 52, -40, 26, 56, d, opacity=.55) for i in range(7)]
        g += [cake(0, -42, .72, "#a06cff", "#ff5d7a")]
        for k in (-130, 120):
            g += [toon(path(f"M{k - 20} -42 l-7 -46 h54 l-7 46Z", "#fff"), rect(k - 25, -74, 50, 12, "#ffc93c")), line(f"M{k + 6} -88 l12 -34", "#2ec4b6", 7)]
        g += [toon(path("M66 -42 l-8 -26 h40 l-8 26Z", "#ff914d"), circ(78, -74, 21, "#ffe3ec")), circ(78, -97, 7, "#ff5d7a")]
        p.append(oval(x, y + 98 * s, 190 * s, 20 * s, "#2f7a3c", opacity=.35) + at(x, y, g, s))
    for x, y, s in ((600, 830, 1), (655, 846, .7), (60, 985, 1.2)):
        p.append(at(x, y, [toon(path("M-13 0 q4 -30 0 -40 h26 q-4 12 0 40Z", "#fff3dc")), toon(path("M-44 -34 Q0 -100 44 -34 Q0 -20 -44 -34Z", "#ff7043")), circ(-14, -52, 7, "#fff"), circ(14, -46, 6, "#fff")], s))
    for x, y, c in ((1000, 520, "#ffb52e"), (1500, 430, "#a06cff"), (420, 880, "#ff7f9a")):
        p.append(at(x, y, [toon(oval(-19, -12, 19, 23, c), oval(19, -12, 19, 23, c), oval(-13, 14, 13, 15, c), oval(13, 14, 13, 15, c)), rect(-4, -22, 8, 46, "#3b2a55", 4)], 1, 15))
    return p, "#2b3a2c", [gradient("sky", (0, "#4db5f0"), (.6, "#c9f0ff")), gradient("grass", (0, "#86d664"), (1, "#48a854"))]


def beach():
    rng = random.Random(8)
    p = [rect(0, 0, W, 540, "url(#sky)"), rays(470, 190, 120, 2400, 18, "#fff", .18), circ(470, 190, 180, "#fff6bf", opacity=.7, filter="url(#soft)"), toon(circ(470, 190, 100, "#ffdd4a"))]
    p += [cloud(1010, 140, 1.05), cloud(1500, 90, .6), cloud(110, 360, .6)]
    p += [toon(path("M1080 486 Q1200 330 1330 420 Q1450 300 1590 486Z", "#4fae7b"), path("M1180 486 Q1270 410 1390 486Z", "#6cc58d"))]
    p.append(at(-68, 0, [toon(poly([(1268, 390), (1332, 390), (1346, 250), (1254, 250)][::-1], "#fff"), rect(1262, 200, 76, 46, "#ffe28a", 6), poly([(1248, 204), (1352, 204), (1300, 152)], "#2ec4b6")), poly([(1257, 280), (1343, 280), (1340, 312), (1260, 312)], "#ff7f9a"), poly([(1263, 342), (1337, 342), (1334, 372), (1266, 372)], "#ff7f9a")]))
    p += [rect(0, 480, W, 280, "url(#sea)")]
    for k, (y, c) in enumerate(((520, "#7fe0ea"), (565, "#9deaf0"), (615, "#bdf3f5"))):
        p += [line(f"M{x + rng.randint(-20, 20)} {y} q22 -20 44 0 t44 0", c, 7, opacity=.85) for x in range(-20 + k * 70, W, 230)]
    p += [at(790, 560, [toon(path("M-120 0 H128 L88 58 H-84Z", "#ff7043")), path("M-104 20 H110 L104 34 H-96Z", "#fff"), toon(rect(-5, -205, 11, 206, "#8a5a34")), toon(path("M12 -196 Q136 -110 118 -20 H12Z", "#fff6df")), toon(path("M-12 -170 Q-104 -90 -92 -20 H-12Z", "#ffc93c")), line("M34 -150 Q96 -90 98 -40", "#e8cf9c", 5), toon(poly([(4, -206), (52, -222), (4, -240)], "#a06cff"))], 1, -3)]
    p += [line(f"M{x} {y} q14 -18 26 0 q14 -18 26 0", "#33506b", 6) for x, y in ((640, 250), (720, 210), (1700, 230))]
    p += [path("M0 700 Q240 640 520 684 T1080 668 T1560 690 T1920 652 V1080 H0Z", "#ffffff"), path("M0 722 Q240 664 520 708 T1080 692 T1560 714 T1920 676 V1080 H0Z", "#e0b878"), path("M0 742 Q240 684 520 728 T1080 712 T1560 734 T1920 696 V1080 H0Z", "url(#sand)")]
    p += [line(f"M{rng.uniform(-60, W):.0f} {y:.0f} q70 -14 140 0 t140 0", "#dca85e", 4, opacity=.55) for y in (rng.uniform(780, 1070) for _ in range(26))]
    # palm
    fr = []
    for a, l, c in ((-168, 380, "#2f9c5c"), (-20, 300, "#2f9c5c"), (-142, 330, "#46b86f"), (-52, 280, "#46b86f"), (-98, 270, "#2f9c5c"), (168, 330, "#46b86f"), (22, 240, "#46b86f")):
        r = math.radians(a); x, y = l * math.cos(r), l * math.sin(r) + 110; mx, my = l * .55 * math.cos(r), l * .55 * math.sin(r) - 60
        fr.append(shade(path(f"M0 0 Q{mx:.0f} {my:.0f} {x:.0f} {y:.0f} Q{mx:.0f} {my + 105:.0f} 0 0Z", c)) + line(f"M0 0 Q{mx:.0f} {my + 34:.0f} {x * .88:.0f} {y * .88:.0f}", "#1f7543", 5, opacity=.7))
    p += [oval(1790, 930, 150, 24, "#a87434", opacity=.35), toon(path("M1720 925 Q1690 620 1772 320 L1826 326 Q1780 620 1846 925Z", "#b5763f"))]
    p += [line(f"M{1712 + k * k * .55:.0f} {880 - k * 66} q48 24 {112 - k * 7} -4", "#7b4a22", 7) for k in range(9)]
    p += [at(1800, 322, [ink(*fr), toon(circ(-24, 26, 27, "#7b4a22")), toon(circ(22, 32, 27, "#8d5930"))])]

    def castle(x, y, s):
        c = "#f2c077"
        g = [oval(10, 16, 280, 30, "#a87434", opacity=.35), toon(rect(-170, -120, 340, 134, c, 6), *[rect(-164 + i * 56, -152, 32, 36, c, 4) for i in range(6)])]
        for tx, h in ((-215, 215), (125, 215), (-50, 300)):
            g += [toon(rect(tx, -h, 92, h + 14, c, 6), *[rect(tx - 8 + i * 38, -h - 30, 32, 36, c, 4) for i in range(3)]), line(f"M{tx + 8} {-h + 34} h76", "#d1974b", 7), path(f"M{tx + 32} {-h + 112} v-32 a14 16 0 0 1 28 0 v32Z", "#8f5a26")]
        g += [toon(path("M-34 14 v-54 a34 36 0 0 1 68 0 v54Z", "#a96f33")), line("M-12 14 v-80 M12 14 v-80", "#7a4a1e", 5), line("M-4 -330 v-92", "#8a5a34", 9), toon(poly([(2, -424), (82, -396), (2, -366)], "#ff5d7a")), circ(28, -396, 9, "#fff")]
        g += [line(f"M{a} {b} h26", "#d1974b", 5) for a, b in ((-140, -80), (-100, -52), (72, -84), (96, -46), (-150, -24), (60, -18), (-20, -210), (8, -178))]
        g += [toon(path(f"M{a} {b} l-20 -20 a22 22 0 0 1 40 0Z", q)) for a, b, q in ((-92, -78, "#ffb3c4"), (92, -104, "#fff"), (0, -96, "#ffd9a0"))]
        return at(x, y, g, s)
    p += [castle(330, 900, 1), castle(1250, 820, .55)]
    p.append(at(640, 930, [oval(20, 20, 130, 16, "#a87434", opacity=.35), line("M-48 -92 Q0 -170 48 -92", "#fff", 8), toon(path("M-56 -84 H56 L40 22 H-40Z", "#2ec4b6"), rect(-62, -98, 124, 24, "#22a598", 10)), toon(poly(star(24), "#ffc93c", transform="translate(0 -30)")), at(120, 12, [toon(rect(-7, -124, 14, 92, "#ffc93c", 6), rect(-26, -136, 52, 18, "#ffc93c", 8)), toon(path("M-28 -36 h56 v32 q-28 44 -56 0Z", "#ff5d7a"))], 1, 14)]))
    # parasol and towel
    p += [toon(poly([(1400, 930), (1680, 930), (1740, 1005), (1370, 1005)], "#a06cff")), poly([(1470, 930), (1520, 930), (1500, 1005), (1440, 1005)], "#e4d4ff"), poly([(1580, 930), (1630, 930), (1650, 1005), (1590, 1005)], "#e4d4ff")]
    p.append(at(1530, 930, [toon(rect(-7, -330, 14, 350, "#fffaf0", 5)), ink(*[shade(path(f"M0 -430 Q{-230 + i * 92} -400 {-230 + i * 92} -270 q46 -34 92 0 Q{-138 + i * 92} -400 0 -430Z", c)) for i, c in enumerate(("#ff914d", "#fff6df", "#ff914d", "#fff6df", "#ff914d"))]), toon(circ(0, -434, 12, "#2ec4b6"))], 1, 8))
    p.append(at(960, 900, [oval(6, 62, 66, 11, "#a87434", opacity=.35), toon(circ(0, 0, 62, "#fffaf0")), *[path(f"M0 -4 L{62 * math.cos(a):.1f} {62 * math.sin(a):.1f} A62 62 0 0 1 {62 * math.cos(a + .75):.1f} {62 * math.sin(a + .75):.1f}Z", c) for a, c in ((0, "#ff5d7a"), (1.57, "#ffc93c"), (3.14, "#4aa8ff"), (4.71, "#2ec4b6"))], line("M-62 0 A62 62 0 1 1 62 0 A62 62 0 1 1 -62 0", "#33506b", 5), oval(-24, -28, 11, 17, "#fff", opacity=.7, transform="rotate(35 -24 -28)")]))
    # crab
    p.append(at(860, 1020, [line("M-50 16 l-26 18 M-42 26 l-18 24 M50 16 l26 18 M42 26 l18 24", "#d9482b", 9), line("M-52 -8 Q-86 -20 -84 -44 M52 -8 Q86 -20 84 -44", "#d9482b", 11), toon(path("M-84 -40 q-30 -16 -14 -46 l14 18 l20 -14 q12 32 -20 42Z", "#ff7043"), path("M84 -40 q30 -16 14 -46 l-14 18 l-20 -14 q-12 32 20 42Z", "#ff7043")), line("M-18 -30 v-26 M18 -30 v-26", "#d9482b", 8), toon(oval(0, 0, 60, 40, "#ff7043")), circ(-18, -60, 13, "#fff"), circ(18, -60, 13, "#fff"), circ(-16, -59, 6, "#222"), circ(20, -59, 6, "#222"), line("M-16 6 q16 16 32 0", "#7a2412", 6)]))
    for x, y, c in ((120, 1020, "#ff914d"), (1180, 960, "#ff7f9a")):
        p.append(at(x, y, [toon(poly(star(46, .48), c, stroke=c, stroke_width=14, stroke_linejoin="round"))] + [circ(a, b, 4, "#fff", opacity=.8) for a, b in ((0, -20), (0, 0), (-14, 8), (14, 8))], 1, 18))
    for x, y, c in ((420, 1040, "#ffb3c4"), (1060, 1045, "#fff"), (1420, 1050, "#d3bcff"), (1850, 1030, "#ffd9a0"), (240, 965, "#fff")):
        p.append(at(x, y, [toon(path("M0 18 L-32 -14 A34 34 0 0 1 32 -14Z", c)), line("M0 12 V-28 M-5 10 L-20 -18 M5 10 L20 -18", "#b98a6a", 4)]))
    return p, "#2d3b55", [gradient("sky", (0, "#2fa4ec"), (1, "#c4f1ff")), gradient("sea", (0, "#1487c4"), (1, "#4fd0d8")), gradient("sand", (0, "#ffe1a1"), (1, "#eeb668"))]


def city():
    rng = random.Random(21)
    p = [rect(0, 0, W, H, "url(#sky)"), rect(0, 0, W, 620, "url(#dots)")]
    p += [circ(rng.uniform(0, W), rng.uniform(0, 420), rng.uniform(1.5, 4), "#fff", opacity=round(rng.uniform(.5, 1), 2)) for _ in range(110)]
    p += [poly([(x + a, y + b) for a, b in star(r, .3, 4)], "#fff3c0") for x, y, r in ((180, 130, 20), (720, 90, 24), (1050, 210, 16), (1830, 120, 22), (520, 250, 14))]
    p += [circ(1440, 200, 230, "#ffe9b0", opacity=.35, filter="url(#soft)"), toon(circ(1440, 200, 135, "#ffeec0"))] + [toon(oval(x, y, r, r * .85, "#f0d192")) for x, y, r in ((1390, 160, 24), (1490, 250, 32), (1485, 135, 15), (1400, 265, 17))]
    p += [cloud(330, 260, .8, "#8a78d6"), cloud(1120, 330, .75, "#8a78d6"), cloud(1700, 330, .85, "#8a78d6")]

    def row(base, colors, lo, hi, wmin, wmax, lit, cell, dark):
        x, out = -30, []
        while x < W:
            w, h, c = rng.randint(wmin, wmax), rng.randint(lo, hi), rng.choice(colors); y = base - h; roof = rng.randrange(6); b = [rect(x, y, w, h + 10, c, 5)]
            if roof == 0: b.append(path(f"M{x} {y + 4} Q{x + w / 2} {y - w * .8} {x + w} {y + 4}Z", c))
            if roof == 1: b += [rect(x + w / 2 - 5, y - 80, 10, 84, c), circ(x + w / 2, y - 84, 12, "#ff5d7a")]
            if roof == 2: b.append(poly([(x, y + 4), (x + w, y + 4), (x + w, y - 60)], c))
            if roof == 3: b += [rect(x + w * .2, y - 34, w * .6, 38, c, 4), rect(x + w * .36, y - 62, w * .28, 32, c, 4)]
            if roof == 4: b.append(poly([(x - 8, y + 4), (x + w / 2, y - 70), (x + w + 8, y + 4)], "#d9659a"))
            out.append(toon(*b)); n = max(2, int((w - 20) // cell)); ww = cell * .55; gap = (w - n * ww) / (n + 1)
            for i in range(n):
                for yy in range(int(y + 26), int(base - 20), int(cell * 1.3)):
                    on = rng.random() < lit; wx = x + gap + i * (ww + gap)
                    out.append(rect(wx, yy, ww, cell * .78, rng.choice(["#ffe07a", "#ffcf5c", "#ffb8d2", "#a5ecff"]) if on else dark, 4))
                    if on: out.append(path(f"M{wx + ww / 2:.1f} {yy} v{cell * .78:.1f} M{wx:.1f} {yy + cell * .36:.1f} h{ww:.1f}", stroke=c, stroke_width=3))
            x += w + rng.randint(2, 18)
        return out
    p += row(740, ["#5a4db8", "#6656c8"], 210, 370, 110, 170, .35, 34, "#4a3fa0") + [rect(0, 480, W, 260, "url(#haze)")] + row(780, ["#3b3590", "#46409f", "#364a9a"], 120, 300, 150, 230, .6, 44, "#2c276f")
    # a striped party airship
    p.append(at(760, 200, [toon(path("M150 -10 L215 -56 V46Z", "#ffc93c"), oval(0, 0, 175, 72, "#ff7f9a")), path("M-120 -52 Q-160 0 -120 52 Q-80 66 -60 67 Q-96 0 -60 -67 Q-90 -64 -120 -52Z M20 -71 Q-14 0 20 71 Q60 70 90 61 Q58 0 90 -61 Q60 -70 20 -71Z", "#ffe3ec"), toon(rect(-60, 66, 110, 38, "#a06cff", 14)), *[circ(-36 + i * 30, 85, 8, "#ffe07a") for i in range(3)]], .85, -5))
    # rooftop
    p += [toon(rect(-20, 712, W + 40, 86, "#b0557f"))] + [rect(x + (34 if r else 0), 724 + r * 34, 58, 24, rng.choice(["#c56a93", "#bd618a", "#d17ba1"]), 5) for r in range(2) for x in range(-40, W, 70)] + [toon(rect(-20, 690, W + 40, 30, "#f0a3c0", 8))]
    p += [rect(0, 798, W, 282, "url(#roof)"), rect(0, 798, W, 26, "#2b1c55", opacity=.3)]
    p += [line(f"M{960 + k * 140} 800 L{960 + k * 350} 1080", "#54418f", 7) for k in range(-8, 9)] + [line(f"M0 {y} H{W}", "#54418f", 7) for y in (838, 902, 990)]
    p += [toon(rect(66, 330, 20, 480, "#6e4a7c", 6)), toon(rect(1836, 330, 20, 480, "#6e4a7c", 6)), line("M76 342 Q960 640 1846 342", "#241a4d", 8)]
    for i in range(1, 17):
        t = i / 17; x = (1 - t) ** 2 * 76 + 2 * t * (1 - t) * 960 + t * t * 1846; y = (1 - t) ** 2 * 342 + 2 * t * (1 - t) * 640 + t * t * 342; c = PARTY[i % 6]
        p += [circ(x, y + 32, 48, c, opacity=.4, filter="url(#soft)"), rect(x - 9, y, 18, 16, "#241a4d", 4), toon(oval(x, y + 34, 17, 22, c)), oval(x - 6, y + 27, 4, 7, "#fff", opacity=.8)]
    p.append(at(290, 800, [oval(10, 60, 130, 18, "#2b1c55", opacity=.4), toon(rect(-88, -70, 18, 130, "#6e4a7c"), rect(70, -70, 18, 130, "#6e4a7c"), rect(-9, -70, 18, 130, "#6e4a7c")), toon(rect(-110, -250, 220, 190, "#d08a52", 14)), line("M-72 -240 V-70 M-36 -240 V-70 M0 -240 V-70 M36 -240 V-70 M72 -240 V-70", "#a5622f", 5), rect(-112, -212, 224, 16, "#7d6a9c", 5), rect(-112, -110, 224, 16, "#7d6a9c", 5), toon(poly([(-132, -244), (132, -244), (0, -350)], "#2ec4b6"))]))
    # a cat on the wall, enjoying the view
    p.append(at(1130, 692, [line("M44 -14 q50 10 44 -46", "#2a2147", 17), toon(path("M-44 0 Q-52 -92 0 -96 Q52 -92 46 0Z", "#3a2f63"), circ(0, -112, 40, "#3a2f63"), poly([(-38, -124), (-32, -172), (-4, -146)], "#3a2f63"), poly([(38, -124), (32, -172), (4, -146)], "#3a2f63")), oval(-15, -114, 8, 11, "#ffe07a"), oval(15, -114, 8, 11, "#ffe07a"), circ(-14, -112, 4, "#1c1436"), circ(16, -112, 4, "#1c1436"), poly([(-5, -98), (5, -98), (0, -92)], "#ff9ebb")]))
    for x, s, c in ((1500, 1, "#ff914d"), (1650, 1.2, "#4aa8ff")):
        p.append(at(x, 880, [oval(6, 4, 64, 12, "#2b1c55", opacity=.4), ink(*[shade(oval(0, -120, 22, 62, g, transform=f"rotate({a} 0 -70)")) for a, g in ((-62, "#2f9c5c"), (62, "#2f9c5c"), (-32, "#46b86f"), (32, "#46b86f"), (0, "#5fce82"))]), toon(path("M-46 -70 H46 L34 4 H-34Z", c), rect(-54, -84, 108, 24, c, 8)), line("M-28 -34 l14 14 14 -14 14 14 14 -14", "#fff", 6)], s))
    return p, "#1d1540", [gradient("sky", (0, "#241a6b"), (.5, "#7446b8"), (.72, "#ff8fae")), gradient("roof", (0, "#7a62bd"), (1, "#a08adb")), gradient("haze", (0, "#ff8fae00"), (1, "#ff8fae88")), dots("dots", "#fff", 26, 5, .09)]


def space():
    rng = random.Random(5)
    p = [rect(0, 0, W, H, "url(#sky)")] + [oval(x, y, rx, ry, c, opacity=.4, filter="url(#soft)", transform=f"rotate({a} {x} {y})") for x, y, rx, ry, c, a in ((640, 260, 620, 90, "#c04fb8", -14), (900, 330, 520, 60, "#4a7dff", -14), (1700, 420, 330, 70, "#2ec4b6", 20))]
    p += [circ(rng.uniform(0, W), rng.uniform(0, 600), rng.uniform(1.5, 4.5), rng.choice(["#fff", "#ffe9b8", "#bfe6ff"]), opacity=round(rng.uniform(.6, 1), 2)) for _ in range(170)]
    p += [poly([(x + a, y + b) for a, b in star(r, .28, 4)], "#fff") for x, y, r in ((120, 90, 24), (560, 120, 18), (960, 390, 20), (1560, 90, 24), (1840, 300, 18))]
    # ringed planet, green planet, small moon
    p.append(at(1180, 220, [line("M-265 0 A265 62 0 0 1 265 0", "#ffe0a3", 26), toon(circ(0, 0, 155, "#ff914d")), path("M-150 -40 Q0 20 150 -40 L154 -6 Q0 56 -154 -6Z M-128 88 Q0 130 128 88 L110 110 Q0 150 -110 110Z", "#ffc27a"), oval(-52, -80, 34, 15, "#ffe0a3", opacity=.7), line("M-265 0 A265 62 0 0 0 265 0", "#1b1245", 38), line("M-265 0 A265 62 0 0 0 265 0", "#ffe0a3", 26), line("M-240 14 A240 48 0 0 0 240 14", "#e0a45e", 6)], 1, -15))
    p += [toon(circ(330, 210, 98, "#2ec4b6")), path("M250 170 q40 -34 78 -8 q18 26 -14 38 q-44 6 -64 -30Z M344 240 q44 -14 66 10 q-14 40 -56 44 q-34 -20 -10 -54Z", "#8fe3a1"), toon(circ(720, 130, 46, "#ff9ebb")), circ(706, 118, 11, "#e76f98"), circ(738, 142, 8, "#e76f98")]
    p += [path("M1500 150 L1860 40 L1530 176Z", "#fff", opacity=.35), toon(circ(1510, 164, 22, "#ffe07a"))]
    p += [toon(path("M-40 680 L150 540 L240 600 L400 480 L560 610 L720 540 L900 640 L1100 530 L1260 630 L1450 510 L1640 640 L1780 550 L1960 640 V800 H-40Z", "#6e4fb8")), path("M150 540 L190 600 L130 640Z M400 480 L460 580 L370 610Z M1100 530 L1150 610 L1070 620Z M1450 510 L1520 600 L1420 620Z", "#8d6fd6")]
    p += [shade(path("M-40 726 Q300 650 700 706 T1400 690 T1960 706 V1120 H-40Z", "url(#ground)"))]
    p += [oval(rng.uniform(0, W), y, 5 + (y - 760) / 40, 3 + (y - 760) / 90, "#6a4db4", opacity=.6) for y in (rng.uniform(780, 1070) for _ in range(70))]

    def dome(x, y, r, c, inside):
        g = [oval(0, 22, r + 40, 22, "#38246f", opacity=.45), toon(path(f"M{-r} 0 A{r} {r} 0 0 1 {r} 0Z", c)), *inside]
        g += [line(f"M0 {-r} V0 M{-r * .55} 0 Q{-r * .5} {-r * .62} 0 {-r} Q{r * .5} {-r * .62} {r * .55} 0", "#fff", 7, opacity=.75), path(f"M{-r * .84} -18 A{r * .86} {r * .86} 0 0 1 {-r * .3} {-r * .78} Q{-r * .62} {-r * .5} {-r * .66} -18Z", "#fff", opacity=.55), toon(rect(-r - 22, -14, 2 * r + 44, 40, "#e6eafc", 14))]
        g += [circ(-r + i * r / 3, 6, 7, PARTY[i % 6]) for i in range(7)]
        return at(x, y, g)
    plants = [toon(oval(k, -50, 24, 44, c), rect(k - 5, -30, 10, 32, "#7b4a22")) for k, c in ((-92, "#46b86f"), (-34, "#5fce82"), (34, "#2f9c5c"), (92, "#46b86f"))]
    windows = [toon(circ(k, -52, 24, "#ffe07a")) for k in (-70, 0, 70)]
    p += [toon(rect(430, 676, 420, 60, "#cdd5f2", 24))] + [rect(x, 678, 14, 56, "#97a3d0") for x in range(490, 820, 56)]
    p += [dome(330, 730, 190, "#7fd0ff", plants), dome(900, 730, 140, "#ff7fb0", windows)]
    p.append(at(1140, 732, [toon(rect(-9, -220, 18, 224, "#cdd5f2"), rect(-44, -10, 88, 20, "#cdd5f2", 8)), at(0, -225, [toon(path("M-88 -34 Q0 96 88 -34Z", "#fff6df")), line("M0 0 L0 -74", "#cdd5f2", 9), toon(circ(0, -80, 14, "#ff5d7a"))], 1, -24)]))
    # rocket
    p.append(at(1500, 790, [oval(0, 22, 170, 24, "#38246f", opacity=.45), toon(path("M-60 -96 Q-150 -40 -132 24 L-60 -20Z", "#a06cff"), path("M60 -96 Q150 -40 132 24 L60 -20Z", "#a06cff")), toon(rect(-46, -44, 92, 40, "#7d88b8", 8)), toon(path("M-96 -60 Q-138 -270 0 -470 Q138 -270 96 -60Z", "#fff6df")), path("M-62 -352 Q-34 -418 0 -470 Q34 -418 62 -352 Q0 -326 -62 -352Z", "#2ec4b6"), path("M-107 -140 Q0 -104 107 -140 L96 -60 H-96Z", "#ffc93c"), *[circ(k, -90, 10, "#ff914d") for k in (-60, -20, 20, 60)], toon(circ(0, -246, 54, "#ff914d")), toon(circ(0, -246, 38, "#7fd0ff")), oval(-13, -260, 9, 14, "#fff", opacity=.8), line("M-104 -190 Q0 -160 104 -190", "#d8c7a0", 5)]))
    # rover
    p.append(at(1765, 880, [oval(0, 36, 140, 18, "#38246f", opacity=.45), line("M84 -60 V-150", "#e6eafc", 8), toon(circ(84, -156, 14, "#ff5d7a")), toon(path("M-60 -58 Q-54 -122 6 -122 Q58 -122 62 -58Z", "#bfeaff")), toon(rect(-122, -66, 244, 66, "#ff914d", 22)), rect(-104, -44, 208, 12, "#fff6df", 6), circ(108, -32, 10, "#ffe07a"), *[toon(circ(k, 10, 34, "#4a4080")) + circ(k, 10, 13, "#cdd5f2") for k in (-82, 0, 82)]]))
    # a small round robot waving
    p.append(at(670, 850, [oval(0, 42, 76, 13, "#38246f", opacity=.45), line("M-52 -36 q-40 6 -46 34 M52 -36 q46 -20 40 -66", "#cdd5f2", 13), toon(circ(94, -108, 14, "#ffc93c")), toon(circ(-98, 2, 14, "#ffc93c")), toon(rect(-34, 14, 24, 28, "#7d88b8", 8), rect(10, 14, 24, 28, "#7d88b8", 8)), toon(rect(-58, -104, 116, 128, "#8fe3a1", 46)), toon(rect(-40, -82, 80, 48, "#2b2157", 22)), circ(-16, -58, 9, "#8ff0ff"), circ(16, -58, 9, "#8ff0ff"), line("M-14 -10 q14 13 28 0", "#2b2157", 6), line("M0 -104 V-128", "#cdd5f2", 7), toon(circ(0, -134, 11, "#ff5d7a"))]))
    for x, y, r in ((160, 900, 105), (1190, 900, 120), (1580, 1000, 110), (420, 1020, 120), (930, 1020, 85)):
        p += [toon(oval(x, y, r, r * .28, "#b79bf0")), oval(x, y + r * .05, r * .8, r * .19, "#6a4db4"), oval(x + r * .1, y + r * .1, r * .62, r * .12, "#7d5fca")]
    for x, y, c, s in ((60, 800, "#2ec4b6", 1), (1080, 800, "#ff7fb0", .8), (1290, 830, "#4aa8ff", .9), (1880, 1010, "#ffc93c", 1.2), (60, 1050, "#ff7fb0", 1.1)):
        p.append(at(x, y, [toon(poly([(-34, 0), (-52, -62), (-30, -88), (-8, 0)], c)), toon(poly([(-16, 0), (-20, -104), (4, -136), (26, -100), (20, 0)], c)), toon(poly([(14, 0), (30, -56), (54, -44), (42, 0)], c)), line("M2 -118 V-16", "#fff", 5, opacity=.6)], s))
    return p, "#1b1245", [gradient("sky", (0, "#140f45"), (1, "#5b2f96")), gradient("ground", (0, "#ae8df0"), (1, "#7e5fce"))]


# --- picture frames ----------------------------------------------------------------------------------

def opening(mx, my, wave, n=5.0, samples=900, cy=H / 2 + 14):
    """The see-through middle: a rounded, uneven shape. `wave(s, i)` pushes the edge in (+) at arc length s."""
    a, b, raw = W / 2 - mx, H / 2 - my, []
    for i in range(6000):
        t = 2 * math.pi * i / 6000; c, s = math.cos(t), math.sin(t)
        raw.append((W / 2 + a * math.copysign(abs(c) ** (2 / n), c), cy + b * math.copysign(abs(s) ** (2 / n), s)))
    d = [0.0]
    for q, r in zip(raw, raw[1:] + raw[:1]): d.append(d[-1] + math.dist(q, r))
    even, j = [], 0
    for i in range(samples):  # evenly spaced points, so the wave is not stretched anywhere
        s = d[-1] * i / samples
        while d[j + 1] < s: j += 1
        k = (s - d[j]) / ((d[j + 1] - d[j]) or 1); (x, y), (x2, y2) = raw[j], raw[(j + 1) % len(raw)]
        even.append((x + (x2 - x) * k, y + (y2 - y) * k))
    pts = []
    for i, (x, y) in enumerate(even):
        (x0, y0), (x2, y2) = even[i - 4], even[(i + 4) % samples]; k = math.hypot(x2 - x0, y2 - y0); w = wave(i / samples, i)
        pts.append((x - (y2 - y0) / k * w, y + (x2 - x0) / k * w))
    return pts


def border(pts, fill, **k):
    hole = "M" + "L".join(f"{x:.0f} {y:.0f}" for x, y in pts) + "Z"
    return path(f"M-60 -60 H{W + 60} V{H + 60} H-60Z {hole}", fill, fill_rule="evenodd", **k)


def ribbon(c, dark, inner):
    """Empty ribbon for the names, centred on (960, 84). frame.js writes on it."""
    return [ink(shade(path("M330 66 L240 84 L276 124 L236 166 L420 160 V66Z M1590 66 L1680 84 L1644 124 L1684 166 L1500 160 V66Z", dark)),
                shade(path("M372 38 Q960 -4 1548 38 L1540 150 Q960 108 380 150Z", c))), line("M398 56 Q960 16 1522 56 M402 132 Q960 92 1518 132", inner, 5, stroke_dasharray="18 14")]


def pup(x, y, s, fur, ear, muzzle, hat, collar, flip=False, patch=True):
    """A round puppy with long floppy ears peeking over the edge."""
    g = [toon(path("M-96 150 Q-100 40 0 34 Q100 40 96 150Z", fur)), toon(path("M-62 66 Q0 104 62 66 L58 88 Q0 124 -58 88Z", collar)), toon(circ(0, 108, 15, "#ffc93c"))]
    g += [toon(oval(0, -20, 104, 92, fur))]
    if patch: g.append(oval(42, -36, 38, 42, ear, opacity=.9))
    g += [toon(path("M-84 -78 Q-168 -66 -156 34 Q-146 78 -108 58 Q-92 0 -66 -62Z", ear)), toon(path("M84 -78 Q168 -66 156 34 Q146 78 108 58 Q92 0 66 -62Z", ear))]
    g += [toon(oval(0, 24, 56, 42, muzzle)), path("M-20 36 Q0 90 20 36Z", "#ff7f9a"), line("M0 14 V32 M-30 28 Q-14 48 0 32 Q14 48 30 28", "#3a2618", 7), toon(oval(0, 2, 21, 15, "#3a2618")), oval(-7, -3, 6, 4, "#fff")]
    for k in (-38, 38): g += [oval(k, -32, 17, 21, "#fff"), oval(k + 3, -29, 12, 16, "#3a2618"), circ(k + 7, -36, 5, "#fff"), circ(k * 1.75, 6, 13, "#ff9e8a", opacity=.7)]
    g += [toon(poly([(-44, -96), (44, -96), (4, -206)], hat)), poly([(-32, -126), (33, -126), (24, -150), (-24, -150)], "#fff"), toon(circ(4, -208, 17, "#ffc93c"))]
    g += [toon(oval(k, 138, 36, 26, muzzle)) + line(f"M{k - 11} 134 v16 M{k + 11} 134 v16", "#3a2618", 5) for k in (-62, 62)]
    return at(x, y, g, s, 0, flip)


def paw(x, y, s, c, rot): return at(x, y, [oval(0, 14, 23, 19, c), oval(-26, -8, 9, 13, c), oval(-10, -23, 9, 13, c), oval(10, -23, 9, 13, c), oval(26, -8, 9, 13, c)], s, rot, opacity=.85)
def bone(x, y, s, rot): return at(x, y, [toon(rect(-42, -13, 84, 26, "#fff6df", 8), circ(-44, -14, 18, "#fff6df"), circ(-44, 14, 18, "#fff6df"), circ(44, -14, 18, "#fff6df"), circ(44, 14, 18, "#fff6df"))], s, rot)


def frame_puppies():
    rng = random.Random(4)
    bump = lambda s, i: 34 * abs(math.sin(s * math.pi * 30)) + 8 * math.sin(s * 14)
    p = [ink(border(opening(146, 126, bump), "#fff6df")), shade(border(opening(112, 96, bump), "#5cc9a7"))]
    for x, y, r in [(60, 330, -20), (84, 520, 15), (50, 690, -10), (1862, 330, 18), (1838, 520, -14), (1872, 690, 12), (560, 1036, 80), (760, 1050, 95), (960, 1036, 85), (1160, 1050, 98), (1360, 1036, 82)]: p.append(paw(x, y, .95, "#3fa584", r))
    p += [bone(660, 1040, .72, -18), bone(1262, 1040, .72, 16), bone(70, 430, .7, 62), bone(1852, 430, .7, -62)]
    p += [balloon(*b) for b in ((78, 96, "#ff5d7a", 1.15), (182, 74, "#ffc93c", .95), (68, 226, "#4aa8ff", .8), (1842, 96, "#a06cff", 1.15), (1738, 74, "#ff914d", .95), (1852, 226, "#ff5d7a", .8))]
    p += ribbon("#ff914d", "#d96a2b", "#ffe3c2")
    p += [pup(158, 936, 1.02, "#fff0d6", "#9b6238", "#ffffff", "#a06cff", "#ff5d7a"), pup(1762, 936, 1.02, "#c98a5a", "#7b4a22", "#ffe9cc", "#ff5d7a", "#2ec4b6", True, False)]
    p += [ink(poly([(x + a, y + b) for a, b in star(24, .5, 5, rng.random())], rng.choice(["#ffc93c", "#fff"]))) for x, y in ((460, 1044), (1460, 1044), (54, 610), (1866, 610))]
    return p, "#3a2618", []


def hero(x, y, s, skin, hair, suit, cape, mask, girl):
    """A party superhero kid of our own: a goggle mask and a balloon on the chest."""
    g = [toon(path("M-60 20 Q-190 70 -170 190 Q-90 150 0 190 Q100 150 178 186 Q190 80 60 20Z", cape))]
    g += [ink(line("M62 66 Q150 50 158 -38", suit, 36)), toon(circ(160, -62, 29, mask)), ink(line("M-62 62 Q-124 84 -92 134", suit, 32)), toon(circ(-82, 136, 24, mask)), toon(path("M-74 190 Q-88 40 0 30 Q88 40 74 190Z", suit))]
    g += [toon(circ(0, 104, 35, "#fff6df")), oval(0, 98, 14, 18, mask), line("M0 116 q5 6 -2 12", mask, 4)]
    if girl: g += [toon(circ(-92, -84, 46, hair)), toon(circ(92, -84, 46, hair)), toon(circ(0, -58, 98, hair))]
    else: g += [toon(path("M-100 -40 Q-132 -150 -40 -146 Q-20 -196 40 -158 Q128 -160 100 -36Z", hair))]
    g += [toon(oval(0, -34, 86, 78, skin)), path("M-86 -44 Q-78 -118 0 -116 Q78 -118 86 -44 Q30 -84 0 -70 Q-34 -86 -86 -44Z", hair)]
    g += [toon(path("M-92 -52 Q0 -76 92 -52 Q100 -4 54 0 Q16 0 0 -20 Q-16 0 -54 0 Q-100 -4 -92 -52Z", mask))]
    for k in (-42, 42): g += [oval(k, -30, 25, 21, "#fff"), circ(k + 5, -28, 12, "#2b1c3d"), circ(k + 10, -34, 5, "#fff")]
    g += [path("M-26 12 Q0 48 28 10 Q0 20 -26 12Z", "#fff", stroke="#2b1c3d", stroke_width=6, stroke_linejoin="round"), circ(-56, 14, 10, "#ff7f7f", opacity=.6), circ(56, 14, 10, "#ff7f7f", opacity=.6)]
    return at(x, y, g, s)


def burst(x, y, r, c1, c2, rot, word=None, size=40):
    g = [toon(poly(star(r, .68, 11), c1)), poly(star(r * .74, .72, 11, .15), c2)]
    if word: g.append(el("text", word, x=0, y=size * .35, fill="#2b1c3d", font_size=size, font_weight=900, font_family="system-ui, sans-serif", text_anchor="middle"))
    return at(x, y, g, 1, rot)


def frame_heroes():
    rng = random.Random(9)
    spikes = [rng.uniform(26, 74) for _ in range(46)]

    def zig(s, i):
        k = s * 46; f = k % 1; return spikes[int(k) % 46] * (1 - abs(2 * f - 1))
    p = [ink(border(opening(146, 124, zig, 6), "#fff6df")), shade(border(opening(122, 102, zig, 6), "#ffc93c")), border(opening(122, 102, zig, 6), "url(#dots)"), shade(border(opening(64, 46, lambda s, i: zig((s + .011) % 1, i) * .8, 7), "#8b5cf0"))]
    for x, y, r in ((52, 330, 34), (58, 470, 24), (46, 600, 32), (1868, 330, 32), (1862, 470, 24), (1874, 600, 34), (470, 1046, 24), (610, 1034, 34), (1310, 1034, 34), (1450, 1046, 24)):
        p.append(at(x, y, [toon(poly(star(r, .52), rng.choice(["#2ee6c8", "#fff6df", "#ff7fb0"]), stroke_linejoin="round"))], 1, rng.uniform(-18, 18)))
    p += [burst(128, 128, 118, "#2ee6c8", "#fff6df", -8, "¡YUJU!", 40), burst(1792, 128, 118, "#ff7fb0", "#fff6df", 8, "¡BRAVO!", 36), burst(960, 1032, 74, "#ff914d", "#fff6df", 0), at(960, 1034, [toon(circ(0, -8, 25, "#ff7fb0")), toon(path("M-24 0 h48 l-9 28 h-30Z", "#8b5cf0"))], 1.05)]
    p += [line(f"M{x} {y} l{a} {b}", "#fff6df", 9) for x, y, a, b in ((770, 1060, -50, -14), (780, 1030, -46, -26), (1150, 1060, 50, -14), (1140, 1030, 46, -26))]
    p += ribbon("#2ee6c8", "#17a893", "#d9fff7")
    p += [hero(186, 906, .98, "#c98658", "#3b2333", "#ff914d", "#8b5cf0", "#17a893", True), hero(1734, 906, .98, "#ffd2ab", "#d9762b", "#17a893", "#ff7fb0", "#8b5cf0", False)]
    return p, "#2b1c3d", [dots("dots", "#ff914d", 24, 7, .6)]


def frame_cake():
    rng = random.Random(12)

    def drip(s, i):
        # arc length starts at the right side, runs down, along the floor, up the left side and along the top
        top = max(0.0, math.sin(math.pi * min(1, max(0, (s - .56) / .38)))) ** .5
        return 13 * math.sin(s * 2 * math.pi * 17) + top * (40 * math.sin(s * 2 * math.pi * 23) + 24 * math.sin(s * 2 * math.pi * 37 + 1) + 12)
    p = [ink(shade(border(opening(134, 116, lambda s, i: 9 * math.sin(s * 2 * math.pi * 40), 6), "#d99a5b"))), shade(border(opening(110, 92, drip, 6), "#ff8fb5"))]
    p += [border(opening(94, 76, lambda s, i: drip(s, i) - 6, 6), "#ffb3cd", opacity=.7)]
    for _ in range(150):
        side = rng.randrange(4); x, y = ((rng.uniform(0, W), rng.uniform(8, 84)), (rng.uniform(0, W), rng.uniform(1000, 1072)), (rng.uniform(8, 88), rng.uniform(0, H)), (rng.uniform(1832, 1912), rng.uniform(0, H)))[side]
        p.append(at(x, y, [rect(-13, -4.5, 26, 9, rng.choice(["#fff6df", "#ffc93c", "#2ec4b6", "#4aa8ff", "#a06cff"]), 4.5)], 1, rng.uniform(0, 180)))
    p += [balloon(84, 116, "#ffc93c", 1.2), balloon(186, 86, "#2ec4b6", .95), balloon(1836, 116, "#4aa8ff", 1.2), balloon(1734, 86, "#ffc93c", .95)]
    for x, c in ((470, "#a06cff"), (720, "#2ec4b6"), (1200, "#ffc93c"), (1450, "#4aa8ff")):  # cupcakes
        p.append(at(x, 1072, [toon(path("M-42 -52 H42 L30 6 H-30Z", c)), line("M-22 -46 l5 44 M0 -46 v44 M22 -46 l-5 44", "#fff", 4, opacity=.7), toon(oval(0, -58, 50, 22, "#fff6df"), oval(0, -78, 36, 19, "#fff6df"), oval(0, -96, 20, 14, "#fff6df")), toon(circ(0, -114, 12, "#ff3d62"))], .82))
    for x, y, c, r in ((66, 430, "#4aa8ff", -12), (66, 640, "#ffc93c", 12), (1854, 430, "#a06cff", 12), (1854, 640, "#2ec4b6", -12)):  # lollipops
        p.append(at(x, y, [toon(rect(-6, 34, 12, 96, "#fff6df", 5)), toon(circ(0, 0, 45, c)), line("M0 0 q14 -14 22 4 q2 26 -24 24 q-34 -6 -28 -38 q14 -34 48 -24", "#fff", 8)], 1, r))
    p += ribbon("#fff6df", "#ffc93c", "#ff8fb5")
    p += [cake(176, 1060, 1.35, "#a06cff", "#2ec4b6"), gift(330, 1066, .82, "#ffc93c", "#ff5d7a", -4), gift(1800, 1060, 1.5, "#2ec4b6", "#ffc93c", 3), gift(1652, 1066, 1.0, "#a06cff", "#ff914d", -5), gift(1750, 926, .8, "#ff5d7a", "#fff6df", 5)]
    return p, "#5a2542", []


SCENES = {"garden": garden, "beach": beach, "city": city, "space": space}
FRAMES = {"puppies": frame_puppies, "heroes": frame_heroes, "cake": frame_cake}


def write(folder: Path, name: str, make, ink_width: int) -> None:
    body, ink_color, defs = make()
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{name}.svg"
    f.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">'
                 f"<defs>{filters(ink_color, ink_width)}{''.join(defs)}</defs>\n" + "\n".join(body) + "\n</svg>\n")
    print(f"{f.parent.name}/{f.name}: {f.stat().st_size // 1024} KB")


def main(out: Path = DISPLAY) -> None:
    for name, make in SCENES.items(): write(out / "backgrounds", name, make, 5)
    for name, make in FRAMES.items(): write(out / "frames", name, make, 6)


if __name__ == "__main__":
    main()
