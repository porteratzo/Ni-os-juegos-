"""VideoFile: replay a recorded clip as if it were the camera (development and tuning, ARCHITECTURE 5.1).

Paced to the clip's own frame rate by default, looping, so the whole stack behaves as it would
live. `realtime=False` hands out every frame as fast as asked (offline evaluation).
Needs OpenCV: pip install -e '.[video]'.
"""

from __future__ import annotations

import time
from typing import Optional

import numpy as np

from .base import Frame


class VideoFile:
    def __init__(self, path: str, loop: bool = True, realtime: bool = True, max_width: int = 1280):
        self.path, self.loop, self.realtime, self.max_width = path, loop, realtime, max_width
        self._cap = None
        self.fps = 30.0
        self._t0 = 0.0
        self._index = -1  # index of the last frame handed out
        self.ended = False

    def start(self) -> None:
        import cv2

        self._cap = cv2.VideoCapture(self.path)
        if not self._cap.isOpened():
            raise FileNotFoundError(f"cannot open video {self.path!r}")
        self.fps = self._cap.get(cv2.CAP_PROP_FPS) or 30.0
        self._t0 = time.monotonic()
        self._index = -1
        self.ended = False

    def stop(self) -> None:
        if self._cap is not None:
            self._cap.release()
        self._cap = None

    def latest(self) -> Optional[Frame]:
        if self._cap is None or self.ended:
            return None
        if self.realtime:
            due = int((time.monotonic() - self._t0) * self.fps)
            if due <= self._index:
                return None  # next frame not due yet
            # Latest-frame-wins, like the camera: skip frames we are too slow for.
            for _ in range(due - self._index - 1):
                if not self._cap.grab():
                    break
                self._index += 1
        ok, bgr = self._cap.read()
        if not ok:
            if not self.loop:
                self.ended = True
                return None
            self._cap.set(1, 0)  # CAP_PROP_POS_FRAMES
            self._t0, self._index = time.monotonic(), -1
            ok, bgr = self._cap.read()
            if not ok:
                self.ended = True
                return None
        self._index += 1
        rgb = np.ascontiguousarray(bgr[:, :, ::-1])
        if rgb.shape[1] > self.max_width:
            import cv2

            h = int(rgb.shape[0] * self.max_width / rgb.shape[1])
            rgb = cv2.resize(rgb, (self.max_width, h), interpolation=cv2.INTER_AREA)
        return Frame(image=rgb, t_capture_ms=int(time.time() * 1000), camera_id="video")
