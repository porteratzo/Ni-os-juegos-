"""Tracker: stable IDs for each kid across frames, plus jitter smoothing.

- Association: greedy on a cost that mixes box overlap (IoU) and keypoint distance, between
  this frame's detections and the tracks we already have. With 2-4 kids, greedy matching is
  exact enough and has no dependencies.
- A track that misses a few frames keeps its ID (a kid briefly hidden behind another stays
  the same kid). While hidden it keeps moving at its last speed, so a kid who walks behind
  another and comes out the other side is matched again. After `max_missed` frames it is
  dropped; a new kid gets a new ID.
- New tracks must be seen `min_hits` frames in a row before they are published, so a single
  false detection never flashes a costume on the TV.
- Keypoints and box are smoothed with a One-Euro filter: strong smoothing when still (no
  shaking hats), little smoothing when moving fast (no lag on jumps).
- IDs are small integers, reused lowest-first after a track is dropped, so effects can map
  ID to colour/costume slot simply.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

from ..protocol import NUM_KEYPOINTS, Keypoint, Person


class OneEuro:
    """One-Euro filter (Casiez et al. 2012) over a numpy vector."""

    def __init__(self, min_cutoff: float = 1.0, beta: float = 0.3, d_cutoff: float = 1.0):
        self.min_cutoff, self.beta, self.d_cutoff = min_cutoff, beta, d_cutoff
        self._x: Optional[np.ndarray] = None
        self._dx: Optional[np.ndarray] = None
        self._t: Optional[float] = None

    @staticmethod
    def _alpha(cutoff: np.ndarray | float, dt: float) -> np.ndarray | float:
        tau = 1.0 / (2 * math.pi * cutoff)
        return 1.0 / (1.0 + tau / dt)

    def reset(self) -> None:
        self._x = self._dx = self._t = None

    def __call__(self, x: np.ndarray, t: float, mask: Optional[np.ndarray] = None) -> np.ndarray:
        """Filter x at time t (seconds). Where mask is False, the previous value is held."""
        if self._x is None or self._t is None:
            self._x, self._dx, self._t = x.copy(), np.zeros_like(x), t
            return x.copy()
        dt = max(t - self._t, 1e-3)
        self._t = t
        dx = (x - self._x) / dt
        a_d = self._alpha(self.d_cutoff, dt)
        dx_hat = a_d * dx + (1 - a_d) * self._dx
        cutoff = self.min_cutoff + self.beta * np.abs(dx_hat)
        a = self._alpha(cutoff, dt)
        x_hat = a * x + (1 - a) * self._x
        if mask is not None:
            x_hat = np.where(mask, x_hat, self._x)
            dx_hat = np.where(mask, dx_hat, self._dx)
        self._x, self._dx = x_hat, dx_hat
        return x_hat.copy()


@dataclass
class _Track:
    id: int
    bbox: np.ndarray  # raw x0 y0 x1 y1
    kps: np.ndarray  # raw (17, 3)
    score: float
    hits: int = 1
    missed: int = 0
    velocity: np.ndarray = field(default_factory=lambda: np.zeros(2))  # box-centre motion per frame
    kp_filter: OneEuro = field(default_factory=OneEuro)
    box_filter: OneEuro = field(default_factory=OneEuro)
    smooth_xy: Optional[np.ndarray] = None
    smooth_box: Optional[np.ndarray] = None
    serial: int = 0  # never reused (IDs are), so re-ID can tell a new track from an old one


class Tracker:
    def __init__(
        self,
        max_missed: int = 15,  # ~0.5 s at 30 fps
        min_hits: int = 2,
        max_cost: float = 0.85,
        kp_conf: float = 0.3,  # keypoints below this are held, not followed
        # Tuned on synthetic motion (tests/test_tracker.py): still-pose jitter cut ~70%, lag at
        # 0.6 screen-widths/s about 1% of the width. Raise beta for less lag, lower for less shake.
        min_cutoff: float = 0.5,
        beta: float = 10.0,
    ):
        self.max_missed, self.min_hits, self.max_cost, self.kp_conf = max_missed, min_hits, max_cost, kp_conf
        self.min_cutoff, self.beta = min_cutoff, beta
        self.tracks: list[_Track] = []
        self.created = 0  # tracks ever started (for ID-stability stats)

    def reset(self) -> None:
        self.tracks = []

    def update(self, people: list[Person], t: float) -> list[Person]:
        """Match detections to tracks; return smoothed people with stable IDs (confirmed only)."""
        dets = [(np.array(p.bbox, np.float64), _kps(p), p.score) for p in people]
        pairs = self._match(dets)
        matched_dets = set()
        for ti, di in pairs:
            tr = self.tracks[ti]
            step = (_centre(dets[di][0]) - _centre(tr.bbox)) / (tr.missed + 1)
            tr.velocity = 0.6 * tr.velocity + 0.4 * step if tr.hits > 1 else step
            tr.bbox, tr.kps, tr.score = dets[di]
            tr.hits += 1
            tr.missed = 0
            matched_dets.add(di)
        matched_tracks = {ti for ti, _ in pairs}
        for ti, tr in enumerate(self.tracks):
            if ti not in matched_tracks:
                tr.missed += 1
                # Coast: keep moving at the last speed so it can be re-found after an occlusion.
                tr.bbox = tr.bbox + np.tile(tr.velocity, 2)
                tr.kps = tr.kps.copy()
                tr.kps[:, :2] += tr.velocity
                tr.hits = tr.hits if tr.hits >= self.min_hits else 0  # unconfirmed tracks must restart
        self.tracks = [tr for tr in self.tracks if tr.missed <= self.max_missed and tr.hits > 0]
        for di, (box, kps, score) in enumerate(dets):
            if di not in matched_dets:
                self.created += 1
                self.tracks.append(_Track(
                    self._free_id(), box, kps, score, serial=self.created,
                    kp_filter=OneEuro(self.min_cutoff, self.beta), box_filter=OneEuro(self.min_cutoff, self.beta),
                ))

        out: list[Person] = []
        for tr in self.tracks:
            if tr.missed == 0:  # only smooth on a new observation
                mask = np.repeat((tr.kps[:, 2] >= self.kp_conf)[:, None], 2, axis=1)
                tr.smooth_xy = tr.kp_filter(tr.kps[:, :2], t, mask)
                tr.smooth_box = tr.box_filter(tr.bbox, t)
            if tr.hits < self.min_hits or tr.missed > 0 or tr.smooth_xy is None:
                continue  # unconfirmed, or not seen this frame (effects hide rather than freeze)
            kps = [Keypoint(float(x), float(y), float(c))
                   for (x, y), c in zip(tr.smooth_xy, tr.kps[:, 2])]
            b = tr.smooth_box
            out.append(Person(id=tr.id, score=tr.score, bbox=(float(b[0]), float(b[1]), float(b[2]), float(b[3])),
                              keypoints=kps))
        out.sort(key=lambda p: p.id)
        return out

    def serials(self) -> dict[int, int]:
        """Track ID -> serial for every live track (seen or coasting)."""
        return {tr.id: tr.serial for tr in self.tracks}

    # --- internals
    def _match(self, dets: list[tuple[np.ndarray, np.ndarray, float]]) -> list[tuple[int, int]]:
        if not self.tracks or not dets:
            return []
        cost = np.array([[_cost(tr.bbox, tr.kps, box, kps, self.kp_conf) for box, kps, _ in dets]
                         for tr in self.tracks])
        pairs = []
        while True:
            ti, di = np.unravel_index(np.argmin(cost), cost.shape)
            if cost[ti, di] > self.max_cost:
                break
            pairs.append((int(ti), int(di)))
            cost[ti, :] = np.inf
            cost[:, di] = np.inf
        return pairs

    def _free_id(self) -> int:
        used = {tr.id for tr in self.tracks}
        i = 1
        while i in used:
            i += 1
        return i


def _centre(box: np.ndarray) -> np.ndarray:
    return np.array([(box[0] + box[2]) / 2, (box[1] + box[3]) / 2])


def _kps(p: Person) -> np.ndarray:
    a = np.array([(k.x, k.y, k.c) for k in p.keypoints], np.float64)
    if a.shape != (NUM_KEYPOINTS, 3):
        raise ValueError(f"expected {NUM_KEYPOINTS} keypoints, got {a.shape}")
    return a


def _cost(box_a: np.ndarray, kps_a: np.ndarray, box_b: np.ndarray, kps_b: np.ndarray, kp_conf: float) -> float:
    """0 = same place and pose; ~1 = unrelated. Mixes 1-IoU with keypoint distance / body size."""
    x0 = max(box_a[0], box_b[0]); y0 = max(box_a[1], box_b[1])
    x1 = min(box_a[2], box_b[2]); y1 = min(box_a[3], box_b[3])
    inter = max(0.0, x1 - x0) * max(0.0, y1 - y0)
    area_a = (box_a[2] - box_a[0]) * (box_a[3] - box_a[1])
    area_b = (box_b[2] - box_b[0]) * (box_b[3] - box_b[1])
    iou = inter / max(area_a + area_b - inter, 1e-9)
    both = (kps_a[:, 2] >= kp_conf) & (kps_b[:, 2] >= kp_conf)
    if both.sum() >= 3:
        size = max(math.hypot(box_a[2] - box_a[0], box_a[3] - box_a[1]), 1e-6)
        d = np.linalg.norm(kps_a[both, :2] - kps_b[both, :2], axis=1).mean() / size
        return 0.5 * (1 - iou) + 0.5 * min(d * 2, 1.0)
    return 1 - iou
