"""YoloPose post-processing with a fake model output, plus a real-model check when the file exists."""

import os
from pathlib import Path

import numpy as np
import pytest

from kidsar.protocol import NUM_KEYPOINTS
from kidsar.vision.models import DEFAULT_MODEL
from kidsar.vision.yolo_pose import YoloPose, nms


def _bare(in_w=640, in_h=384):
    p = object.__new__(YoloPose)
    p.in_w, p.in_h = in_w, in_h
    p.score_threshold, p.iou_threshold, p.max_people = 0.35, 0.5, 6
    return p


def _row(cx, cy, w, h, score, kx=None, ky=None):
    kx = cx if kx is None else kx
    ky = cy if ky is None else ky
    kps = np.tile([kx, ky, 0.9], NUM_KEYPOINTS)
    return np.concatenate([[cx, cy, w, h, score], kps])


def test_letterbox_and_decode_map_back_to_frame_coordinates():
    p = _bare()
    img = np.zeros((720, 1280, 3), np.uint8)  # 16:9 into 640x384: scale 0.5, pad 12 px top/bottom
    blob, scale, pad_x, pad_y = p._letterbox(img)
    assert blob.shape == (1, 3, 384, 640) and scale == 0.5 and (pad_x, pad_y) == (0, 12)
    # A person centred at frame pixel (640, 360), 200x400 px -> model space (320, 192), 100x200.
    out = np.stack([_row(320, 192, 100, 200, 0.9)])
    (person,) = p._decode(out, 1280, 720, scale, pad_x, pad_y)
    assert person.bbox == pytest.approx((540 / 1280, 160 / 720, 740 / 1280, 560 / 720))
    assert (person.keypoints[0].x, person.keypoints[0].y) == pytest.approx((0.5, 0.5))
    assert person.id == 0  # IDs come from the tracker


def test_low_scores_dropped_and_duplicates_suppressed():
    p = _bare()
    out = np.stack([
        _row(100, 100, 50, 100, 0.9),
        _row(102, 101, 50, 100, 0.8),  # same person, lower score: suppressed
        _row(400, 100, 50, 100, 0.7),
        _row(500, 100, 50, 100, 0.2),  # below threshold
    ])
    people = p._decode(out, 640, 384, 1.0, 0, 0)
    assert [round(x.score, 1) for x in people] == [0.9, 0.7]


def test_max_people_cap():
    p = _bare()
    p.max_people = 2
    out = np.stack([_row(60 * i + 30, 100, 40, 80, 0.9 - i * 0.01) for i in range(5)])
    assert len(p._decode(out, 640, 384, 1.0, 0, 0)) == 2


def test_nms_keeps_best_first():
    boxes = np.array([[0, 0, 10, 10], [1, 1, 11, 11], [50, 50, 60, 60]], float)
    assert nms(boxes, np.array([0.5, 0.9, 0.7]), 0.5) == [1, 2]


MODEL = Path(os.environ.get("KIDSAR_POSE_MODEL", DEFAULT_MODEL))


@pytest.mark.skipif(not MODEL.exists(), reason="pose model not fetched (python -m kidsar.vision.models fetch)")
def test_real_model_runs_and_finds_nobody_in_a_blank_frame():
    pytest.importorskip("onnxruntime")
    p = YoloPose(MODEL)
    assert p.estimate(np.full((720, 1280, 3), 100, np.uint8), 0.0) == []


def test_missing_model_file_has_a_helpful_error(tmp_path):
    pytest.importorskip("onnxruntime")
    with pytest.raises(FileNotFoundError, match="models fetch"):
        YoloPose(tmp_path / "nope.onnx")
