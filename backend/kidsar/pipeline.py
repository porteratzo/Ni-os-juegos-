"""capture -> estimate -> encode loop. Latest-frame-wins: never queues, never replays."""

from __future__ import annotations

import io
import threading
import time
from dataclasses import dataclass
from typing import Callable, Optional

from PIL import Image

from .capture.base import Frame, FrameSource
from .protocol import FrameHeader, encode_message
from .tags.cards import CardReader
from .timing import PoseScheduler
from .tracking.reid import ReId
from .tracking.tracker import Tracker
from .vision.base import PoseEstimator


@dataclass
class Metrics:
    frames: int = 0
    fps: float = 0.0
    last_timing_ms: dict | None = None
    # No frame yet means no camera: start offline, the first real frame clears it.
    camera_offline: bool = True


class Pipeline:
    def __init__(self, source: FrameSource, pose: PoseEstimator, jpeg_quality: int = 80,
                 stale_after_s: float = 1.0, tracker: Optional[Tracker] = None,
                 scheduler: Optional[PoseScheduler] = None, reid: Optional[ReId] = None):
        self.source, self.pose, self.tracker = source, pose, tracker
        self.reid = reid if tracker is not None else None  # needs the tracker's track serials
        # Default: model on every frame, published at once (the M0/M1a behaviour).
        self.scheduler = scheduler or PoseScheduler(pose_fps=0, interpolate=False)
        self.jpeg_quality = jpeg_quality
        self.stale_after_s = stale_after_s
        self.metrics = Metrics()
        self._lock = threading.Lock()
        self._latest: Optional[tuple[int, bytes]] = None  # (frame_id, message)
        self._cond = threading.Condition(self._lock)
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._frame_id = 0
        self._last_frame_at = 0.0
        self._fps_window: list[float] = []
        self._sched_lock = threading.Lock()
        self._pose_wake = threading.Event()
        self._pose_job: Optional[tuple] = None
        self._last_pose_timing: dict = {}
        self._pose_thread: Optional[threading.Thread] = None
        # Floor play area sent with every frame (D14); set by the server from the saved calibration.
        self.floor: Optional[list[tuple[float, float]]] = None
        self.cards: Optional[CardReader] = None  # command cards (D28); set by build_pipeline
        self._last_image = None  # newest camera image, for one-shot jobs such as floor calibration

    # --- lifecycle
    def start(self) -> None:
        self.source.start()
        self._last_frame_at = time.monotonic()
        self._thread = threading.Thread(target=self._run, name="pipeline", daemon=True)
        self._pose_thread = threading.Thread(target=self._pose_worker, name="pose", daemon=True)
        self._pose_thread.start()
        if self.cards:
            self.cards.start()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        with self._cond:
            self._cond.notify_all()
        self._pose_wake.set()
        if self.cards:
            self.cards.stop()
        for th in (self._thread, self._pose_thread):
            if th:
                th.join(timeout=2)
        self.source.stop()

    # --- consumers
    def wait_newer(self, last_id: int, timeout: float = 1.0) -> Optional[tuple[int, bytes]]:
        """Block until a frame newer than last_id exists; returns only the NEWEST one."""
        with self._cond:
            self._cond.wait_for(lambda: self._stop.is_set() or (self._latest and self._latest[0] > last_id),
                                timeout=timeout)
            if self._latest and self._latest[0] > last_id:
                return self._latest
            return None

    def latest_image(self):
        """Newest camera image (RGB numpy array), or None before the first frame."""
        return self._last_image

    # --- loop
    def _encode_jpeg(self, frame: Frame) -> bytes:
        if frame.jpeg is not None:
            return frame.jpeg
        buf = io.BytesIO()
        Image.fromarray(frame.image).save(buf, format="JPEG", quality=self.jpeg_quality)
        return buf.getvalue()

    def _publish(self, msg: bytes) -> None:
        with self._cond:
            self._latest = (self._frame_id, msg)
            self._cond.notify_all()

    def _offline_message(self) -> bytes:
        self._frame_id += 1
        h = FrameHeader(self._frame_id, int(time.time() * 1000), 0, 0, camera_offline=True)
        return encode_message(h, b"")

    def _run(self) -> None:
        while not self._stop.is_set():
            frame = self.source.latest()
            now = time.monotonic()
            if frame is None:
                self._publish_due(now)
                if now - self._last_frame_at > self.stale_after_s:
                    self.metrics.camera_offline = True
                    self._publish(self._offline_message())
                    self._last_frame_at = now  # re-announce once per stale window
                time.sleep(0.002)
                continue
            self._last_frame_at = now
            self.metrics.camera_offline = frame.offline
            if frame.offline:
                self._publish(self._offline_message())
                continue
            self._last_image = frame.image
            if self.scheduler.pose_fps <= 0:
                # Model on every frame: run it inline, so each frame carries its own people.
                t0 = time.perf_counter()
                people = self.pose.estimate(frame.image, now)
                t_pose = time.perf_counter()
                people = self._track(people, frame.image, now)
                timing = {"pose": (t_pose - t0) * 1000, "track": (time.perf_counter() - t_pose) * 1000}
                with self._sched_lock:
                    self.scheduler.add((frame, timing), now, people)
                self._publish_due(time.monotonic())
                continue
            # Lower model rate: the model runs in its own thread so a slow inference never stalls the video: frames
            # keep arriving and going out on time while it works.
            with self._sched_lock:
                run_pose = self._pose_job is None and self.scheduler.should_run_pose(now)
                entry = self.scheduler.add((frame, {} if run_pose else {"pose": 0.0, "track": 0.0}), now,
                                           pending=run_pose)
            if run_pose:
                self._pose_job = (entry, frame, now)
                self._pose_wake.set()
            self._publish_due(time.monotonic())

    def _pose_worker(self) -> None:
        while not self._stop.is_set():
            if not self._pose_wake.wait(timeout=0.2):
                continue
            self._pose_wake.clear()
            job = self._pose_job
            if job is None:
                continue
            entry, frame, t = job
            t0 = time.perf_counter()
            people = self.pose.estimate(frame.image, t)
            t_pose = time.perf_counter()
            people = self._track(people, frame.image, t)
            self._last_pose_timing = {"pose": (t_pose - t0) * 1000, "track": (time.perf_counter() - t_pose) * 1000}
            entry.frame[1].update(self._last_pose_timing)
            with self._sched_lock:
                self.scheduler.resolve(entry, people)
            self._pose_job = None

    def _track(self, people, image, t):
        """Tracker IDs, then lasting identities (re-ID) so a kid who comes back keeps their costume."""
        if self.tracker is None:
            return people
        people = self.tracker.update(people, t)
        if self.reid is not None:
            people = self.reid.update(people, image, t, self.tracker.serials())
        return people

    def _publish_due(self, now: float) -> None:
        with self._sched_lock:
            ready = self.scheduler.due(now)
        cards = [vars(c) for c in self.cards.current()] if self.cards and ready else []
        for (frame, timing), people in ready:
            t1 = time.perf_counter()
            jpeg = self._encode_jpeg(frame)
            self._frame_id += 1
            h, w = frame.image.shape[:2]
            # Frames the model skipped (or hasn't finished) report the newest model timing.
            timing = {**self._last_pose_timing, **{k: v for k, v in timing.items() if v}, "encode": (time.perf_counter() - t1) * 1000,
                      "age_at_publish": time.time() * 1000 - frame.t_capture_ms}
            if self.cards:
                timing["cards"] = self.cards.last_ms
            self.metrics.last_timing_ms = timing
            self._publish(encode_message(FrameHeader(self._frame_id, frame.t_capture_ms, w, h,
                                                     people=people, timing_ms=timing, floor=self.floor, cards=cards), jpeg))
            self._tick_fps(now)

    def _tick_fps(self, now: float) -> None:
        self.metrics.frames += 1
        self._fps_window.append(now)
        self._fps_window = [t for t in self._fps_window if now - t <= 2.0]
        span = self._fps_window[-1] - self._fps_window[0]
        if len(self._fps_window) > 1 and span > 0:
            self.metrics.fps = (len(self._fps_window) - 1) / span
