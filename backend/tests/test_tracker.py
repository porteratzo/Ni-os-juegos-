"""Tracker: stable IDs, occlusion, blips, smoothing. Pure synthetic people, no model needed."""

import numpy as np

from kidsar.protocol import NUM_KEYPOINTS, Keypoint, Person
from kidsar.tracking.tracker import OneEuro, Tracker

DT = 1 / 30


def person(cx, cy=0.6, h=0.5, jitter=0.0, rng=None, score=0.9):
    """A stick figure centred at cx: keypoints spread over a box of height h."""
    rng = rng or np.random.default_rng(0)
    w = h * 0.4
    kps = []
    for i in range(NUM_KEYPOINTS):
        fx = (i % 3 - 1) * 0.4 * w
        fy = (i / NUM_KEYPOINTS - 0.5) * h
        kps.append(Keypoint(cx + fx + rng.normal(0, jitter), cy + fy + rng.normal(0, jitter), 0.9))
    return Person(0, score, (cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2), kps)


def centre(p):
    return (p.bbox[0] + p.bbox[2]) / 2


def test_ids_stay_with_each_person():
    tr = Tracker()
    seen = {}
    for f in range(60):
        a, b = person(0.2 + f * 0.002), person(0.7 - f * 0.002)
        out = tr.update([b, a] if f % 2 else [a, b], f * DT)  # detection order must not matter
        for p in out:
            seen.setdefault(p.id, []).append(centre(p))
    assert sorted(seen) == [1, 2]
    left, right = sorted(seen.values(), key=lambda xs: xs[0])
    assert all(x < 0.5 for x in left) and all(x > 0.5 for x in right)


def test_new_person_needs_two_frames_and_blips_never_show():
    tr = Tracker(min_hits=2)
    assert tr.update([person(0.5)], 0) == []  # first sighting: not yet confirmed
    assert [p.id for p in tr.update([person(0.5)], DT)] == [1]
    tr2 = Tracker(min_hits=2)
    tr2.update([person(0.5)], 0)
    assert tr2.update([], DT) == [] and tr2.tracks == []  # one-frame false detection dropped


def test_crossing_with_occlusion_keeps_ids():
    """A walks left->right, B right->left; A is hidden behind B for 8 frames as they cross."""
    tr = Tracker()
    traj = {}
    for f in range(90):
        xa, xb = 0.1 + f * 0.009, 0.9 - f * 0.009
        dets = [person(xb)]
        if not 41 <= f <= 48:
            dets.append(person(xa))
        for p in tr.update(dets, f * DT):
            traj.setdefault(p.id, []).append((f, centre(p)))
    assert len(traj) == 2
    for xs in traj.values():
        direction = np.sign(xs[-1][1] - xs[0][1])
        steps = np.diff([x for _, x in xs])
        assert (np.sign(steps[np.abs(steps) > 1e-4]) == direction).all(), "an ID jumped to the other kid"


def test_track_dropped_after_max_missed_and_id_reused():
    tr = Tracker(max_missed=5)
    for f in range(3):
        tr.update([person(0.3), person(0.7)], f * DT)
    for f in range(3, 10):
        out = tr.update([person(0.7)], f * DT)
    assert [p.id for p in out] == [2] and len(tr.tracks) == 1
    for f in range(10, 12):
        out = tr.update([person(0.7), person(0.2)], f * DT)
    assert sorted(p.id for p in out) == [1, 2]  # lowest free number reused


def test_hidden_person_is_not_published_while_coasting():
    tr = Tracker()
    for f in range(5):
        tr.update([person(0.3)], f * DT)
    assert tr.update([], 5 * DT) == []
    assert [p.id for p in tr.update([person(0.3)], 6 * DT)] == [1]


def test_smoothing_cuts_jitter_when_still():
    rng = np.random.default_rng(1)
    tr = Tracker()
    raw, smooth = [], []
    for f in range(90):
        p = person(0.5, jitter=0.004, rng=rng)
        out = tr.update([p], f * DT)
        if f > 30 and out:
            raw.append(p.keypoints[0].x)
            smooth.append(out[0].keypoints[0].x)
    assert np.std(smooth) < 0.4 * np.std(raw)


def test_smoothing_follows_fast_motion():
    tr = Tracker()
    for f in range(30):
        out = tr.update([person(0.2 + f * 0.02)], f * DT)  # fast: 60% of the screen per second
    lag = (0.2 + 29 * 0.02) - centre(out[0])
    assert abs(lag) < 0.015  # ~19 px at 1280 wide


def test_low_confidence_keypoint_is_held():
    f = OneEuro()
    x = np.array([[0.5, 0.5]])
    f(x, 0.0)
    held = f(np.array([[0.9, 0.9]]), DT, mask=np.array([[False, False]]))
    assert np.allclose(held, [[0.5, 0.5]])
