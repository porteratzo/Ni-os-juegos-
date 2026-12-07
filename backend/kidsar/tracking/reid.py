"""Re-identification: a kid who leaves the frame and comes back keeps the same ID (and costume).

The tracker forgets a kid ~0.5 s after they leave and gives the next track the lowest free ID, so
without this a returning kid (or a different kid) could get any costume. This stage sits after the
tracker and maps each tracker track to a lasting *identity*:

- While a track is seen well (shoulders and hips), it collects an appearance signature: colour
  histograms of the torso and the legs (HSV hue x saturation, plus grey levels for black, white
  and grey clothes), cut out of the camera image with the pose keypoints. Cheap: numpy only,
  a few hundred sampled pixels per person.
- When a track ends, its identity stays in a gallery for `ttl_s` (default 10 minutes).
- A new track is held back (not published) for up to `decide_s` while it collects samples, then
  matched against the gallery identities that are not on screen. Close enough and clearly better
  than the runner-up: it takes that identity back. Otherwise it gets a new identity.

Identity IDs are what the browser sees as `Person.id`, so floor picks (perKid in main.js) and
anything else keyed by ID follow the kid. IDs are never reused while still in the gallery.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from ..protocol import Person

# COCO-17 indices
L_SH, R_SH, L_HIP, R_HIP, L_KNEE, R_KNEE, L_ANK, R_ANK = 5, 6, 11, 12, 13, 14, 15, 16

H_BINS, S_BINS, GREY_BINS = 6, 2, 3
SIG_LEN = H_BINS * S_BINS + GREY_BINS


def _hist(pixels: np.ndarray) -> Optional[np.ndarray]:
    """Colour histogram of RGB uint8 pixels (N, 3): hue x saturation for colourful pixels, plus
    brightness bins for greys. Normalized to sum 1, or None if too few pixels."""
    if len(pixels) < 20:
        return None
    p = pixels.astype(np.float32) / 255.0
    mx, mn = p.max(1), p.min(1)
    v, d = mx, mx - mn
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0.0)
    r, g, b = p[:, 0], p[:, 1], p[:, 2]
    dd = np.maximum(d, 1e-6)
    h = np.where(mx == r, ((g - b) / dd) % 6, np.where(mx == g, (b - r) / dd + 2, (r - g) / dd + 4)) / 6.0
    colourful = (s > 0.25) & (v > 0.2)
    out = np.zeros(SIG_LEN, np.float32)
    hi = np.minimum((h[colourful] * H_BINS).astype(int), H_BINS - 1)
    si = np.minimum(((s[colourful] - 0.25) / 0.75 * S_BINS).astype(int), S_BINS - 1)
    np.add.at(out, hi * S_BINS + si, 1.0)
    gi = np.minimum((v[~colourful] * GREY_BINS).astype(int), GREY_BINS - 1)
    np.add.at(out, H_BINS * S_BINS + gi, 1.0)
    return out / out.sum()


def _sample(img: np.ndarray, x0: float, y0: float, x1: float, y1: float, n: int = 24) -> np.ndarray:
    """Up to n x n pixels on a grid inside the box (pixel coords), clipped to the image."""
    h, w = img.shape[:2]
    x0, x1 = max(0, int(x0)), min(w - 1, int(x1))
    y0, y1 = max(0, int(y0)), min(h - 1, int(y1))
    if x1 - x0 < 3 or y1 - y0 < 3:
        return np.zeros((0, 3), np.uint8)
    xs = np.linspace(x0, x1, min(n, x1 - x0)).astype(int)
    ys = np.linspace(y0, y1, min(n, y1 - y0)).astype(int)
    return img[ys[:, None], xs[None, :]].reshape(-1, 3)


PARTS = 3  # chest, belly, legs


def signature(img: np.ndarray, p: Person, conf: float = 0.5) -> Optional[np.ndarray]:
    """Colour signature in three stripes (chest, belly, legs), or None if the body isn't seen well
    enough (needs both shoulders and both hips). Stripes keep "blue top, jeans" apart from "jeans
    colour top, blue trousers". A missing stripe (legs out of view) is NaN, not "black"."""
    k = p.keypoints
    if min(k[i].c for i in (L_SH, R_SH, L_HIP, R_HIP)) < conf:
        return None
    h, w = img.shape[:2]
    xy = np.array([(q.x * w, q.y * h) for q in k])
    sh_y = (xy[L_SH, 1] + xy[R_SH, 1]) / 2
    hip_y = (xy[L_HIP, 1] + xy[R_HIP, 1]) / 2
    torso = hip_y - sh_y
    if torso < 8:
        return None
    xs = xy[[L_SH, R_SH, L_HIP, R_HIP], 0]
    # Inner part of the body only (sideways kids are narrow; the background must stay out).
    cx, half = xs.mean(), 0.6 * max((xs.max() - xs.min()) / 2, 0.25 * torso)
    mid = sh_y + 0.55 * torso
    parts = [_hist(_sample(img, cx - half, sh_y + 0.12 * torso, cx + half, mid, 16)),
             _hist(_sample(img, cx - half, mid, cx + half, hip_y, 16))]
    if parts[0] is None or parts[1] is None:
        return None
    legs = None
    for a, b in ((L_KNEE, R_KNEE), (L_ANK, R_ANK)):
        if min(k[a].c, k[b].c) >= conf:
            low = (xy[a, 1] + xy[b, 1]) / 2
            lx = xy[[L_HIP, R_HIP, a, b], 0]
            pad = 0.15 * (lx.max() - lx.min())
            legs = _hist(_sample(img, lx.min() + pad, hip_y + 0.1 * torso, lx.max() - pad, low, 16))
            break
    parts.append(legs if legs is not None else np.full(SIG_LEN, np.nan, np.float32))
    return np.concatenate(parts)


def distance(a: np.ndarray, b: np.ndarray) -> float:
    """0 = same colours, 1 = nothing in common: mean Bhattacharyya distance over the stripes both
    signatures have."""
    ds = []
    for i in range(PARTS):
        p, q = a[i * SIG_LEN:(i + 1) * SIG_LEN], b[i * SIG_LEN:(i + 1) * SIG_LEN]
        if np.isnan(p).any() or np.isnan(q).any():
            continue
        ds.append(float(np.sqrt(max(0.0, 1.0 - np.sqrt(p * q).sum()))))
    return float(np.mean(ds))


@dataclass
class _Identity:
    id: int
    bank: list = field(default_factory=list)  # signatures, oldest first
    last_seen: float = 0.0
    serial: Optional[int] = None  # tracker track currently wearing this identity

    def add(self, sig: np.ndarray, keep: int) -> None:
        self.bank.append(sig)
        if len(self.bank) > keep:  # keep a spread over time, not only the newest
            del self.bank[1 if len(self.bank) > 2 else 0]

    def dist(self, sig: np.ndarray) -> float:
        return min(distance(sig, s) for s in self.bank)


@dataclass
class _Pending:
    first_t: float
    sigs: list = field(default_factory=list)


class ReId:
    def __init__(self, ttl_s: float = 600.0, decide_s: float = 0.3, need: int = 3,
                 max_dist: float = 0.45, margin: float = 0.05, keep: int = 12, sample_every_s: float = 0.5):
        self.ttl_s, self.decide_s, self.need = ttl_s, decide_s, need
        self.max_dist, self.margin, self.keep, self.sample_every_s = max_dist, margin, keep, sample_every_s
        self.ids: dict[int, _Identity] = {}
        self.by_serial: dict[int, int] = {}  # tracker serial -> identity id
        self.pending: dict[int, _Pending] = {}  # tracker serial -> samples so far
        self._last_sample: dict[int, float] = {}
        self.stats = {"new": 0, "rematched": 0}

    def reset(self) -> None:
        self.__init__(self.ttl_s, self.decide_s, self.need, self.max_dist, self.margin, self.keep,
                      self.sample_every_s)

    def update(self, people: list[Person], image: Optional[np.ndarray], t: float,
               serials: dict[int, int]) -> list[Person]:
        """people: tracker output; serials: tracker id -> never-reused track serial for every live
        track (Tracker.serials()). Returns people with identity IDs; tracks still being decided
        are left out."""
        live = set(serials.values())
        for s in [s for s in self.by_serial if s not in live]:  # track ended: identity goes to the gallery
            ident = self.ids.get(self.by_serial.pop(s))
            if ident is not None and ident.serial == s:
                ident.serial = None
        for s in [s for s in self.pending if s not in live]:
            del self.pending[s]
        for i in [i for i, d in self.ids.items() if d.serial is None and t - d.last_seen > self.ttl_s]:
            del self.ids[i]

        out: list[Person] = []
        for p in people:
            serial = serials.get(p.id)
            if serial is None:
                continue
            sig = signature(image, p) if image is not None else None
            ident_id = self.by_serial.get(serial)
            if ident_id is None:
                pend = self.pending.setdefault(serial, _Pending(t))
                if sig is not None:
                    pend.sigs.append(sig)
                if len(pend.sigs) < self.need and t - pend.first_t < self.decide_s:
                    continue  # still collecting
                ident_id = self._decide(serial, pend.sigs, t)
                del self.pending[serial]
                self._last_sample[serial] = t
            else:
                ident = self.ids[ident_id]
                if sig is not None and t - self._last_sample.get(serial, -1e9) >= self.sample_every_s:
                    ident.add(sig, self.keep)
                    self._last_sample[serial] = t
            self.ids[ident_id].last_seen = t
            out.append(Person(id=ident_id, score=p.score, bbox=p.bbox, keypoints=p.keypoints))
        out.sort(key=lambda q: q.id)
        return out

    def _decide(self, serial: int, sigs: list, t: float) -> int:
        best = None
        if sigs:
            free = [d for d in self.ids.values() if d.serial is None and d.bank]
            scored = sorted((float(np.median([d.dist(s) for s in sigs])), d.id) for d in free)
            if scored and scored[0][0] <= self.max_dist and (
                    len(scored) == 1 or scored[1][0] - scored[0][0] >= self.margin):
                best = scored[0][1]
        if best is None:
            best = self._new_id()
            self.ids[best] = _Identity(best)
            self.stats["new"] += 1
        else:
            self.stats["rematched"] += 1
        ident = self.ids[best]
        ident.serial = serial
        for s in sigs:
            ident.add(s, self.keep)
        self.by_serial[serial] = best
        return best

    def _new_id(self) -> int:
        i = 1
        while i in self.ids:
            i += 1
        return i
