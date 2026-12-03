"""PoseScheduler: model rate, hold vs glide, and the video delay that keeps costumes in sync."""

import time

import numpy as np
import pytest

from kidsar.capture.base import Frame
from kidsar.pipeline import Pipeline
from kidsar.protocol import NUM_KEYPOINTS, Keypoint, Person, decode_message
from kidsar.timing import PoseScheduler, blend

DT = 1 / 30


def person(pid, x):
    return Person(pid, 0.9, (x - 0.1, 0.2, x + 0.1, 0.9), [Keypoint(x, 0.5, 0.9)] * NUM_KEYPOINTS)


def run(s, n, xs):
    """Feed n frames at 30 fps; the model 'sees' person 1 at xs(i). Returns (frame, x) as published."""
    out = []
    for i in range(n):
        t = i * DT
        people = [person(1, xs(i))] if s.should_run_pose(t) else None
        s.add(i, t, people)
        out += [(f, p[0].keypoints[0].x if p else None) for f, p in s.due(t)]
    out += [(f, p[0].keypoints[0].x if p else None) for f, p in s.due(1e9)]
    return out


def test_15fps_runs_the_model_on_every_second_frame():
    s = PoseScheduler(15, interpolate=False)
    assert [s.should_run_pose(i * DT + 1e-6) for i in range(8)] == [True, False] * 4


def test_zero_rate_means_every_frame():
    s = PoseScheduler(0)
    assert all(s.should_run_pose(i * DT) for i in range(5)) and s.delay_s == 0


def test_hold_publishes_at_once_with_newest_people():
    s = PoseScheduler(15, interpolate=False)
    out = run(s, 6, lambda i: i / 10)
    assert [f for f, _ in out] == list(range(6))
    assert [x for _, x in out] == pytest.approx([0.0, 0.0, 0.2, 0.2, 0.4, 0.4])


def test_glide_blends_between_results_and_keeps_order():
    s = PoseScheduler(15, interpolate=True)
    out = run(s, 7, lambda i: i / 10)  # true position moves 0.1 per frame
    assert [f for f, _ in out] == list(range(7))
    # The model only ran on even frames, yet odd frames get the in-between position.
    assert [x for _, x in out] == pytest.approx([i / 10 for i in range(7)])


def test_glide_holds_frames_back_one_model_interval():
    s = PoseScheduler(15, interpolate=True)
    assert s.delay_s == pytest.approx(1 / 15)
    s.add("a", 0.0, [person(1, 0.1)])
    assert s.due(0.05) == []  # not yet: costume and video must wait together
    assert [f for f, _ in s.due(0.07)] == ["a"]


def test_blend_handles_people_arriving_and_leaving():
    a, b = [person(1, 0.2), person(2, 0.8)], [person(1, 0.4), person(3, 0.5)]
    early, late = blend(a, b, 0.25), blend(a, b, 0.75)
    assert [p.id for p in early] == [1] and early[0].keypoints[0].x == pytest.approx(0.25)
    assert [p.id for p in late] == [1, 3]  # #2 left; #3 shows up halfway


class _Src:
    def __init__(self, n):
        self.frames = [Frame(np.zeros((36, 64, 3), np.uint8), 0) for _ in range(n)]
    def start(self): pass
    def stop(self): pass
    def latest(self):
        time.sleep(DT)
        return self.frames.pop(0) if self.frames else None


class _CountingPose:
    def __init__(self):
        self.calls = 0
    def estimate(self, image, t):
        self.calls += 1
        return [person(1, 0.5)]


def test_pipeline_runs_model_at_half_rate_and_still_publishes_every_frame():
    pose = _CountingPose()
    p = Pipeline(_Src(12), pose, scheduler=PoseScheduler(15, interpolate=True))
    p.start()
    seen, last = [], 0
    deadline = time.time() + 3
    while time.time() < deadline and len(seen) < 12:
        item = p.wait_newer(last, timeout=0.5)
        if item:
            last = item[0]
            header = decode_message(item[1])[0]
            if not header.camera_offline:  # the source runs dry at the end
                seen.append(header)
    p.stop()
    assert len(seen) >= 10  # every frame gets through (consumer may miss one at the edges)
    assert 5 <= pose.calls <= 8  # ~half of 12
    assert all(len(h.people) == 1 for h in seen)
