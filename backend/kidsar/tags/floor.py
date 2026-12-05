"""Floor calibration with 4 ArUco tags (ARCHITECTURE.md D14).

At setup, 4 printed tags (DICT_4X4_50, ids 0-3, `scripts/print_tags.py`) are laid at the corners
of the play area. One detection finds their centres; those 4 points are the floor quad. Which tag
goes in which corner does not matter: the corners are sorted by position (the two farther from
the camera, higher in the image, are the back edge). The quad is saved to a JSON file so the tags
can be picked up afterwards; recalibrate if the camera moves.

Coordinates are normalized image coordinates of the *camera* image (not mirrored). The display
mirrors and builds its own perspective mapping from the quad (frontend/display/show/floor.js).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

FLOOR_TAG_IDS = (0, 1, 2, 3)
TAG_DICT = "DICT_4X4_50"
# A play area smaller than this share of the image is almost certainly a mis-detection.
MIN_AREA = 0.02

Point = tuple[float, float]


class CalibrationError(RuntimeError):
    def __init__(self, message: str, found: list[int]):
        super().__init__(message)
        self.found = found


@dataclass
class FloorCalibration:
    # back-left, back-right, front-right, front-left; normalized camera-image coordinates
    quad: list[Point]
    image_size: tuple[int, int]  # (width, height) of the frame it was measured on
    created: float = field(default_factory=time.time)

    def to_dict(self) -> dict:
        return {"quad": [[round(x, 5), round(y, 5)] for x, y in self.quad],
                "image_size": list(self.image_size), "created": self.created}

    @classmethod
    def from_dict(cls, d: dict) -> "FloorCalibration":
        quad = [(float(x), float(y)) for x, y in d["quad"]]
        if len(quad) != 4:
            raise ValueError("floor quad needs 4 points")
        return cls(quad, (int(d["image_size"][0]), int(d["image_size"][1])), float(d.get("created", 0)))

    def save(self, path: str | Path) -> None:
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=1))
        tmp.replace(p)  # atomic: a crash never leaves a half-written file

    @classmethod
    def load(cls, path: str | Path) -> Optional["FloorCalibration"]:
        p = Path(path).expanduser()
        if not p.exists():
            return None
        return cls.from_dict(json.loads(p.read_text()))


def _detector():
    import cv2  # optional dependency (pose / video extras)

    d = cv2.aruco.getPredefinedDictionary(getattr(cv2.aruco, TAG_DICT))
    return cv2.aruco.ArucoDetector(d, cv2.aruco.DetectorParameters())


def detect_tags(image: np.ndarray) -> dict[int, np.ndarray]:
    """All tags in an RGB image: id -> (4, 2) corner pixels."""
    import cv2

    gray = cv2.cvtColor(image, cv2.COLOR_RGB2GRAY) if image.ndim == 3 else image
    corners, ids, _ = _detector().detectMarkers(gray)
    if ids is None:
        return {}
    return {int(i): c.reshape(4, 2) for i, c in zip(ids.ravel(), corners)}


def order_quad(points: np.ndarray) -> np.ndarray:
    """Sort 4 points into back-left, back-right, front-right, front-left (image y grows to the front)."""
    pts = np.asarray(points, np.float64)
    by_y = pts[np.argsort(pts[:, 1])]
    back, front = by_y[:2], by_y[2:]
    bl, br = back[np.argsort(back[:, 0])]
    fl, fr = front[np.argsort(front[:, 0])]
    return np.array([bl, br, fr, fl])


def quad_area(q: np.ndarray) -> float:
    x, y = q[:, 0], q[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


def is_convex(q: np.ndarray) -> bool:
    signs = []
    for i in range(4):
        a, b, c = q[i], q[(i + 1) % 4], q[(i + 2) % 4]
        signs.append(np.sign((b[0] - a[0]) * (c[1] - b[1]) - (b[1] - a[1]) * (c[0] - b[0])))
    return all(s == signs[0] and s != 0 for s in signs)


def calibrate(image: np.ndarray) -> FloorCalibration:
    """Find the 4 floor tags in one frame. Raises CalibrationError naming what is missing."""
    tags = detect_tags(image)
    found = sorted(i for i in tags if i in FLOOR_TAG_IDS)
    missing = [i for i in FLOOR_TAG_IDS if i not in tags]
    if missing:
        raise CalibrationError(f"floor tags not found: {missing} (found {found})", found)
    h, w = image.shape[:2]
    centres = np.array([tags[i].mean(axis=0) / (w, h) for i in FLOOR_TAG_IDS])
    q = order_quad(centres)
    if not is_convex(q) or quad_area(q) < MIN_AREA:
        raise CalibrationError("floor tags found but they do not form a usable play area "
                               "(too small or crossed); spread them to the 4 corners", found)
    return FloorCalibration([(float(x), float(y)) for x, y in q], (w, h))
