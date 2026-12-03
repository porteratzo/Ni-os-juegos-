"""Pose benchmark helpers (no OpenVINO or camera needed)."""

import argparse
import math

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


def test_glide_interpolates_one_step_behind():
    g = pb.Glide(delay=2 / 30)
    g.push(0.0, [person(1, 0.2)])
    g.push(2 / 30, [person(1, 0.4)])
    mid = g.at(3 / 30)  # shows t = 1/30, halfway between the two results
    assert mid[0].keypoints[0].x == pytest.approx(0.3)
    assert g.at(4 / 30)[0].keypoints[0].x == pytest.approx(0.4)
    assert g.at(0.0)[0].keypoints[0].x == pytest.approx(0.2)  # before the first result: hold it


def test_glide_person_in_one_result_only_is_shown_as_is():
    g = pb.Glide(delay=0.0)
    g.push(0.0, [person(1, 0.2)])
    g.push(1.0, [person(1, 0.4), person(2, 0.8)])
    ids = {p.id: p.keypoints[0].x for p in g.at(0.5)}
    assert ids == {1: pytest.approx(0.3), 2: pytest.approx(0.8)}


def test_keypoint_diff_px_matches_people_by_box():
    ref = [person(0, 0.2), person(0, 0.7)]
    got = [person(0, 0.7 + 1 / 1280), person(0, 0.2)]  # swapped order, one shifted 1 px
    assert pb.keypoint_diff_px(ref, got) == pytest.approx(0.5)
    assert math.isnan(pb.keypoint_diff_px(ref, []))


@pytest.mark.parametrize("mode", ["inline", "threaded"])
def test_e2e_loop_runs_and_counts(mode):
    pytest.importorskip("cv2")
    frame = np.full((pb.FRAME_H, pb.FRAME_W, 3), 90, np.uint8)
    jpegs = pb.to_jpegs([frame])
    calls = []

    def infer(img):
        calls.append(img.shape)
        return [person(0, 0.3 + 0.01 * len(calls))]

    r = pb.run_e2e(infer, jpegs, seconds=0.5, camera_fps=30, model_fps=15, realtime=(mode == "threaded"),
                   mode=mode)
    assert r.frames == 15 and r.model_fps == 15
    assert len(calls) + r.dropped_model_frames == 8  # every 2nd frame goes to the model
    assert calls[0] == (pb.FRAME_H, pb.FRAME_W, 3)
    assert r.stages["capture"]["n"] == 15
    assert r.glide_delay_ms == pytest.approx(1000 * (2 / 30 if mode == "inline" else 3 / 30))


def test_summary_markdown_lists_skipped_devices():
    a = argparse.Namespace(model_fps=15.0, camera_fps=30.0, imgsz=(384, 640), clip=None, warmup=1, iters=1,
                           hint="LATENCY")
    ok = pb.Row("yolo11n-pose", "fp16", "CPU", "openvino", compile_s=0.2,
                infer=pb.summarize([10.0, 12.0]), total=pb.summarize([12.0, 14.0]), people=2, kp_diff_px=0.0)
    skipped = pb.Row("yolo11n-pose", "fp16", "NPU", "openvino", status="no device")
    md = pb.summary_markdown({"host": "nuc", "devices": {"CPU": "Intel"}}, [ok, skipped], a)
    assert "| yolo11n-pose | fp16 | CPU | openvino | 0.2 | 11.0 |" in md
    assert "| NPU | openvino | no device |" in md
