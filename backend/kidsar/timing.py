"""PoseScheduler: run the pose model at a lower rate than the video and glide costumes between results.

Chosen setting (omar, 2026-12-03, from side-by-side renders of 10/15/20/30 fps, hold vs glide):
**pose at 15 fps with gliding**. It looked as smooth as running the model on every 30 fps frame,
and it halves the model's CPU load.

How it works:
- `should_run_pose(t)` says which frames the model runs on (an even cadence: every 2nd frame at
  15 of 30 fps). Rate 0 means every frame (no scheduling).
- Hold mode: every frame is published at once with the newest people.
- Glide mode: a frame is held back until the model result *after* it exists, then published with
  people blended between the results before and after it. To keep the video and costumes in
  the same message (decision D2), the video waits too: every frame goes out `delay_s` after it
  arrived (default one model interval, ~67 ms at 15 fps). Glide has no extra lag if the model
  runs on every frame.
- People are matched by tracker ID. Someone in the next result but not the last one appears
  halfway through; someone who left the next result disappears at once.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field, replace
from typing import Any, Deque, Optional

from .protocol import Keypoint, Person


@dataclass
class _Entry:
    frame: Any
    t: float  # arrival time (monotonic seconds)
    people: Optional[list[Person]] = None  # set when the model ran on this frame
    ready: Optional[list[Person]] = field(default=None)  # people to publish with


class PoseScheduler:
    def __init__(self, pose_fps: float = 15.0, interpolate: bool = True, delay_s: Optional[float] = None):
        self.pose_fps = pose_fps
        self.interpolate = interpolate and pose_fps > 0
        self.delay_s = (1.0 / pose_fps if self.interpolate else 0.0) if delay_s is None else delay_s
        self._slot: Optional[int] = None
        self._last: list[Person] = []  # hold mode: newest people
        self._prev: Optional[_Entry] = None  # glide mode: last frame the model ran on
        self._queue: Deque[_Entry] = deque()
        self._waiting_first = False  # the first model result is on its way

    def should_run_pose(self, t: float) -> bool:
        if self.pose_fps <= 0:
            return True
        slot = int(t * self.pose_fps)
        if slot != self._slot:
            self._slot = slot
            return True
        return False

    def add(self, frame: Any, t: float, people: Optional[list[Person]] = None, pending: bool = False) -> _Entry:
        """Add a frame. Pass `people` if the model already ran on it, or `pending=True` if it is
        running now (then call `resolve` with the result). Returns a handle for `resolve`."""
        entry = _Entry(frame, t)
        self._queue.append(entry)
        if not self.interpolate:
            entry.ready = self._last  # hold: publish now with the newest people
        elif not pending and people is None and self._prev is None and not self._waiting_first:
            entry.ready = []  # model never asked yet: show the video plain
        if pending and self._prev is None:
            self._waiting_first = True
        if people is not None:
            self.resolve(entry, people)
        return entry

    def resolve(self, entry: _Entry, people: list[Person]) -> None:
        """The model's result for `entry` arrived."""
        entry.people = people
        if not self.interpolate:
            self._last = people
            if entry.ready is not None and entry in self._queue:
                entry.ready = people
            return
        prev = self._prev
        for e in self._queue:
            if e is entry:
                break
            if e.ready is not None:
                continue
            if prev is None:
                e.ready = people
            else:
                w = (e.t - prev.t) / max(entry.t - prev.t, 1e-6)
                e.ready = blend(prev.people or [], people, min(max(w, 0.0), 1.0))
        entry.ready = people
        self._prev = entry

    def due(self, now: float) -> list[tuple[Any, list[Person]]]:
        """Frames ready to publish now, oldest first."""
        out = []
        while self._queue and self._queue[0].ready is not None and now - self._queue[0].t >= self.delay_s:
            e = self._queue.popleft()
            out.append((e.frame, e.ready))
        # Safety valve: never hold more than ~1 s of video if the model stops answering.
        while len(self._queue) > 60:
            e = self._queue.popleft()
            out.append((e.frame, self._prev.people if self._prev and self._prev.people else []))
        return out


def blend(a: list[Person], b: list[Person], w: float) -> list[Person]:
    """People at fraction w of the way from result a to result b, matched by tracker ID."""
    by_id = {p.id: p for p in b}
    out = []
    for p in a:
        q = by_id.get(p.id)
        if q is None:
            continue
        out.append(replace(
            q,
            bbox=tuple(x + (y - x) * w for x, y in zip(p.bbox, q.bbox)),  # type: ignore[arg-type]
            keypoints=[Keypoint(k.x + (m.x - k.x) * w, k.y + (m.y - k.y) * w, min(k.c, m.c))
                       for k, m in zip(p.keypoints, q.keypoints)],
        ))
    if w >= 0.5:
        seen = {p.id for p in a}
        out += [q for q in b if q.id not in seen]
    out.sort(key=lambda p: p.id)
    return out
