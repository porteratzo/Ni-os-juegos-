"""YoloPose post-processing with a fake model output, plus a real-model check when the file exists."""

import os
from pathlib import Path

import numpy as np
import pytest

from kidsar.protocol import NUM_KEYPOINTS
from kidsar.vision.models import DEFAULT_MODEL
from kidsar.vision.yolo_pose import YoloPose, nms, to_rows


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


def test_end2end_rows_decode_without_nms():
    """YOLO26's default export: (N, 57) x0 y0 x1 y1 score cls kps, already de-duplicated."""
    p = _bare()
    kps = np.tile([320, 192, 0.9], NUM_KEYPOINTS)
    e2e = np.stack([
        np.concatenate([[270, 92, 370, 292, 0.9, 0], kps]),
        np.concatenate([[100, 92, 200, 292, 0.8, 0], kps]),  # a second person
        np.concatenate([[0, 0, 10, 10, 0.1, 0], kps]),  # padding row below threshold
    ])
    rows = to_rows(e2e)
    assert rows.shape == (3, 5 + 3 * NUM_KEYPOINTS)
    assert rows[0, :5] == pytest.approx([320, 192, 100, 200, 0.9])
    people = p._decode(rows, 640, 384, 1.0, 0, 0, nms_needed=False)
    assert [round(x.score, 1) for x in people] == [0.9, 0.8]
    assert people[0].bbox == pytest.approx((270 / 640, 92 / 384, 370 / 640, 292 / 384))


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


def _e2e(box, score, kx, ky):
    kps = np.stack([kx, ky, np.full(NUM_KEYPOINTS, 0.9)], axis=1).ravel()
    return np.concatenate([box, [score, 0], kps])


def test_end2end_duplicate_of_one_person_is_dropped():
    """Regression: YOLO26's NMS-free head sometimes returns one adult twice (reference clip), which
    gave the adult two IDs and two costumes. Same box, same pose: keep only the best."""
    p = _bare()
    rng = np.random.default_rng(0)
    kx, ky = rng.uniform(270, 370, NUM_KEYPOINTS), rng.uniform(92, 292, NUM_KEYPOINTS)
    e2e = np.stack([_e2e([270, 92, 370, 292], 0.6, kx, ky),
                    _e2e([272, 95, 368, 290], 0.4, kx + 3, ky - 2)])
    people = p._decode(to_rows(e2e), 640, 384, 1.0, 0, 0, nms_needed=False)
    assert [round(x.score, 1) for x in people] == [0.6]


def test_end2end_baby_on_a_lap_is_not_a_duplicate():
    """A small person inside a big person's box is two people: their keypoints are elsewhere."""
    p = _bare()
    rng = np.random.default_rng(1)
    adult = _e2e([200, 50, 400, 350], 0.7, rng.uniform(200, 400, NUM_KEYPOINTS), rng.uniform(50, 350, NUM_KEYPOINTS))
    # Big overlap on purpose (IoU > 0.6), different pose.
    baby = _e2e([210, 60, 400, 330], 0.5, rng.uniform(210, 400, NUM_KEYPOINTS), rng.uniform(60, 330, NUM_KEYPOINTS))
    people = p._decode(to_rows(np.stack([adult, baby])), 640, 384, 1.0, 0, 0, nms_needed=False)
    assert len(people) == 2
