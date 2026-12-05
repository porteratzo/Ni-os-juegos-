"""pose_compare metrics: OKS, matching, warp inversion and the synthetic clip maker."""

import numpy as np
import pytest

from kidsar.tools.pose_compare import make_clip, match_by_oks, oks, to_source


def _gt(cx=100.0, cy=100.0):
    xy = np.stack([np.linspace(cx - 20, cx + 20, 17), np.linspace(cy - 50, cy + 50, 17)], axis=1)
    return np.column_stack([xy, np.full(17, 2.0)])


def test_oks_is_one_for_a_perfect_prediction_and_drops_with_error():
    gt = _gt()
    assert oks(gt[:, :2], gt, area=4000) == pytest.approx(1.0)
    assert oks(gt[:, :2] + 5, gt, area=4000) < oks(gt[:, :2] + 1, gt, area=4000) < 1.0


def test_oks_ignores_unlabelled_keypoints():
    gt = _gt()
    gt[:5, 2] = 0
    pred = gt[:, :2].copy()
    pred[:5] += 500  # wrong, but not labelled
    assert oks(pred, gt, area=4000) == pytest.approx(1.0)


def test_match_by_oks_pairs_each_gt_with_its_own_prediction():
    a, b = _gt(100, 100), _gt(400, 100)
    preds = [np.column_stack([b[:, :2] + 1, np.ones(17)]), np.column_stack([a[:, :2], np.ones(17)])]
    m = match_by_oks(preds, [(a, 4000), (b, 4000), (_gt(800, 100), 4000)])
    assert [(g, p) for g, p, _ in m] == [(0, 1), (1, 0), (2, None)]


def test_to_source_inverts_the_clip_warp():
    m = np.array([[1.5, 0, 30], [0, 1.5, -12]])
    src = np.array([[10.0, 20.0], [300.0, 5.0]])
    frame = src * 1.5 + m[:, 2]
    assert to_source(frame, m) == pytest.approx(src)


def test_make_clip_shapes_and_warps():
    pytest.importorskip("cv2")
    rng = np.random.default_rng(0)
    frames, warps = make_clip(np.full((480, 640, 3), 128, np.uint8), seconds=0.2, fps=30, rng=rng)
    assert len(frames) == len(warps) == 6
    assert frames[0].shape == (720, 1280, 3) and frames[0].dtype == np.uint8
    assert warps[0].shape == (2, 3) and warps[0][0, 0] == pytest.approx(1.5, rel=0.02)
