"""Pose benchmark helpers (no OpenVINO or camera needed)."""

import argparse
import math
import time

import numpy as np
import pytest

from kidsar.protocol import Keypoint, Person
from kidsar.tools import oak_pose_bench, pose_bench as pb


def person(pid: int, x: float, y: float = 0.5, c: float = 0.9) -> Person:
    kps = [Keypoint(x, y, c) for _ in range(17)]
    return Person(id=pid, score=0.9, bbox=(x - 0.1, y - 0.2, x + 0.1, y + 0.2), keypoints=kps)


def test_summarize_percentiles():
    s = pb.summarize([float(v) for v in range(1, 101)])
    assert s["n"] == 100 and s["mean"] == pytest.approx(50.5)
    assert s["p50"] == pytest.approx(50.5) and s["p99"] == pytest.approx(99.01)
    assert math.isnan(pb.summarize([])["p95"])
    assert oak_pose_bench.pct([1.0, 2.0, 3.0], 50) == 2.0


def test_keypoint_diff_px_matches_people_by_box():
    ref = [person(0, 0.2), person(0, 0.7)]
    got = [person(0, 0.7 + 1 / 1280), person(0, 0.2)]  # swapped order, one shifted 1 px
    assert pb.keypoint_diff_px(ref, got) == pytest.approx(0.5)
    assert math.isnan(pb.keypoint_diff_px(ref, []))


@pytest.mark.parametrize("mode", ["inline", "threaded"])
def test_e2e_loop_runs_the_game_scheduler(mode):
    pytest.importorskip("cv2")
    frame = np.full((pb.FRAME_H, pb.FRAME_W, 3), 90, np.uint8)
    jpegs = pb.to_jpegs([frame])
    calls = []

    def infer(img):
        calls.append(img.shape)
        return [person(0, 0.3 + 0.01 * len(calls))]

    r = pb.run_e2e(infer, jpegs, seconds=1.0, camera_fps=30, model_fps=15, mode=mode)
    # every frame comes out, except the last one or two still waiting for a model result at the end
    assert r.frames == 30 and r.published >= 28
    # ~15 of 30 fps; frame-time jitter near a slot boundary can add a run (scheduler slots are wall-clock)
    assert 14 <= r.model_runs <= 20 and r.model_runs == len(calls)
    assert calls[0] == (pb.FRAME_H, pb.FRAME_W, 3)
    assert r.glide_delay_ms == pytest.approx(1000 / 15)
    assert r.shown_delay["p50"] >= r.glide_delay_ms - 1  # shown one model interval behind live
    assert r.stalled_frames <= 2  # instant model: no hitches (allow scheduler jitter on a busy CI box)


def test_e2e_slow_model_stalls_and_drops():
    pytest.importorskip("cv2")
    jpegs = pb.to_jpegs([np.full((pb.FRAME_H, pb.FRAME_W, 3), 90, np.uint8)])

    def slow(img):
        time.sleep(0.1)  # slower than the 66 ms a 15 fps model gets
        return [person(0, 0.5)]

    r = pb.run_e2e(slow, jpegs, seconds=1.0, camera_fps=30, model_fps=15, mode="threaded", draw=False,
                   encode=False)
    assert r.dropped_model_slots > 0 and r.stalled_frames > 0
    assert r.late_frames <= 2  # threaded: the loop itself keeps up


def test_summary_markdown_lists_skipped_devices():
    a = argparse.Namespace(model_fps=15.0, camera_fps=30.0, imgsz=(384, 640), clip=None, warmup_seconds=1, seconds=1,
                           hint="LATENCY")
    ok = pb.Row("yolo11n-pose", "fp16", "CPU", "openvino", compile_s=0.2,
                infer=pb.summarize([10.0, 12.0]), total=pb.summarize([12.0, 14.0]), people=2, kp_diff_px=0.0)
    skipped = pb.Row("yolo11n-pose", "fp16", "NPU", "openvino", status="no device")
    md = pb.summary_markdown({"host": "nuc", "devices": {"CPU": "Intel"}}, [ok, skipped], a)
    assert "| yolo11n-pose | fp16 | CPU | openvino | 0.2 | 11.0 |" in md
    assert "| NPU | openvino | no device |" in md
