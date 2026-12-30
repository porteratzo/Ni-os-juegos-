"""Command cards (ARCHITECTURE.md D28): printed cards with a square tag that a grown-up shows to the camera.

This module only answers "which cards are in the picture right now". When a card in view turns into
a command (hold time, repeats, D31) is the display's job: frontend/display/cards.js.

Reading runs in its own thread on the newest camera frame, so it can never hold up the video or the
pose model. Coordinates are normalized *camera* image coordinates (not mirrored), like the floor's.
"""

from __future__ import annotations

import logging
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

import numpy as np

from .floor import detect_tags

log = logging.getLogger(__name__)

# Tag id -> command. Floor tags are 0-3 and magic props 10-29 (D14, D15). `scripts/print_cards.py`
# prints exactly this table. Never reuse an id: a card already printed would start the wrong thing.
CARDS = {
    30: "pick",
    31: "photo",
    32: "cancel",
    33: "balloons",
    34: "poses",
    35: "stars",
    36: "puppies",  # the three birthday picture frames, 36, 41 and 42 (D34)
    # 37-40 are kept for the 4 full backgrounds (D30).
    41: "heroes",
    42: "cake",
}

# A missed read or two (blur, a finger on the tag) must not look like the card went away.
HOLD_S = 0.3


@dataclass(frozen=True)
class CardSeen:
    tag: int
    name: str
    corners: tuple[tuple[float, float], ...]  # 4 points, normalized


def find_cards(image: np.ndarray) -> list[CardSeen]:
    """Command cards in an RGB image, ordered by tag id. Other tags are ignored."""
    h, w = image.shape[:2]
    return [CardSeen(i, CARDS[i], tuple((float(x) / w, float(y) / h) for x, y in c))
            for i, c in sorted(detect_tags(image).items()) if i in CARDS]


class CardReader:
    """Reads cards `fps` times a second from `get_image()` (newest frame or None)."""

    def __init__(self, get_image: Callable[[], Optional[np.ndarray]], fps: float = 10.0, hold_s: float = HOLD_S,
                 find: Callable[[np.ndarray], list[CardSeen]] = find_cards):
        self._get_image, self._find = get_image, find
        self._period, self._hold_s = 1.0 / fps, hold_s
        self._seen: dict[int, tuple[float, CardSeen]] = {}  # tag -> (last seen, card)
        self._last_image = None
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self.last_ms = 0.0

    def start(self) -> None:
        self._thread = threading.Thread(target=self._run, name="cards", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    def current(self, now: Optional[float] = None) -> list[CardSeen]:
        """Cards in view, including ones missed for less than `hold_s`."""
        now = time.monotonic() if now is None else now
        with self._lock:
            return [c for _, (t, c) in sorted(self._seen.items()) if now - t <= self._hold_s]

    def read_once(self, now: float) -> None:
        image = self._get_image()
        if image is None or image is self._last_image:
            return  # no new picture: a frozen camera must not keep a card "in view"
        self._last_image = image
        t0 = time.perf_counter()
        found = self._find(image)
        self.last_ms = (time.perf_counter() - t0) * 1000
        with self._lock:
            self._seen = {i: v for i, v in self._seen.items() if now - v[0] <= self._hold_s}
            self._seen.update({c.tag: (now, c) for c in found})

    def _run(self) -> None:
        while not self._stop.is_set():
            t0 = time.monotonic()
            try:
                self.read_once(t0)
            except Exception:  # cards are an extra: the keys and the show must keep working
                log.exception("card reading stopped; the keyboard still works")
                return
            self._stop.wait(max(0.0, self._period - (time.monotonic() - t0)))


def build_reader(get_image: Callable[[], Optional[np.ndarray]], fps: float) -> Optional[CardReader]:
    """A reader, or None when turned off (fps <= 0) or OpenCV is not installed."""
    if fps <= 0:
        return None
    try:
        import cv2  # noqa: F401  (optional dependency, pose / video extras)
    except ImportError:
        log.warning("OpenCV is not installed: command cards are off, the keyboard still works")
        return None
    return CardReader(get_image, fps)
