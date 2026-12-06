"""Re-ID: a kid who leaves the frame and comes back gets their old ID (and costume) back.

Synthetic kids: a COCO-17 skeleton plus a painted shirt and trousers in a numpy image, run through
the real Tracker and ReId, the same way the pipeline does.
"""

import numpy as np

from kidsar.protocol import Keypoint, Person
from kidsar.tracking.reid import ReId, distance, signature
from kidsar.tracking.tracker import Tracker

W, H = 320, 240
DT = 1 / 15
GREY = (128, 128, 128)
RED, BLUE, GREEN, YELLOW = (220, 30, 30), (30, 60, 220), (30, 170, 60), (230, 210, 40)


def kid(cx, h=0.6, top=0.2):
    """Skeleton for a kid standing at cx (normalized), height h from the head at `top`."""
    sw = 0.22 * h  # shoulder width
    y_sh, y_hip, y_knee, y_ank = top + 0.2 * h, top + 0.55 * h, top + 0.78 * h, top + h
    pts = [(cx, top + 0.08 * h), (cx - 0.03, top + 0.06 * h), (cx + 0.03, top + 0.06 * h),
           (cx - 0.05, top + 0.08 * h), (cx + 0.05, top + 0.08 * h),
           (cx - sw / 2, y_sh), (cx + sw / 2, y_sh), (cx - sw / 2 - 0.02, top + 0.38 * h),
           (cx + sw / 2 + 0.02, top + 0.38 * h), (cx - sw / 2 - 0.02, y_hip), (cx + sw / 2 + 0.02, y_hip),
           (cx - sw / 3, y_hip), (cx + sw / 3, y_hip), (cx - sw / 3, y_knee), (cx + sw / 3, y_knee),
           (cx - sw / 3, y_ank), (cx + sw / 3, y_ank)]
    kps = [Keypoint(x, y, 0.9) for x, y in pts]
    return Person(0, 0.9, (cx - sw, top, cx + sw, top + h), kps)


def paint(img, p, shirt, trousers):
    k = p.keypoints
    x0, x1 = int(k[5].x * W) - 2, int(k[6].x * W) + 2
    img[int(k[5].y * H):int(k[11].y * H), x0:x1] = shirt
    img[int(k[11].y * H):int(k[15].y * H), x0:x1] = trousers


class World:
    """Runs Tracker + ReId on a scene of painted kids, like Pipeline._track."""

    def __init__(self, **reid_kw):
        self.tracker, self.reid, self.t = Tracker(), ReId(**reid_kw), 0.0

    def step(self, kids):
        """kids: list of (cx, shirt, trousers). Returns {cx: published id}."""
        img = np.full((H, W, 3), GREY, np.uint8)
        people = []
        for cx, shirt, trousers in kids:
            p = kid(cx)
            paint(img, p, shirt, trousers)
            people.append(p)
        out = self.tracker.update(people, self.t)
        out = self.reid.update(out, img, self.t, self.tracker.serials())
        self.t += DT
        return {round((p.bbox[0] + p.bbox[2]) / 2, 2): p.id for p in out}

    def run(self, kids, n):
        for _ in range(n):
            ids = self.step(kids)
        return ids

    def gap(self, seconds):
        self.run([], int(seconds / DT))


def test_signature_tells_shirts_apart_and_matches_itself():
    img = np.full((H, W, 3), GREY, np.uint8)
    a, b = kid(0.3), kid(0.7)
    paint(img, a, RED, BLUE)
    paint(img, b, GREEN, YELLOW)
    sa, sb = signature(img, a), signature(img, b)
    assert distance(sa, sa) < 0.01
    assert distance(sa, sb) > 0.8


def test_signature_needs_shoulders_and_hips():
    img = np.full((H, W, 3), GREY, np.uint8)
    p = kid(0.5)
    p.keypoints[11] = Keypoint(p.keypoints[11].x, p.keypoints[11].y, 0.1)
    assert signature(img, p) is None


def test_kid_who_leaves_and_comes_back_keeps_their_id():
    w = World()
    first = w.run([(0.3, RED, BLUE)], 15)[0.3]
    w.gap(3.0)  # far longer than the tracker remembers (~0.5 s)
    assert w.tracker.serials() == {}
    assert w.run([(0.7, RED, BLUE)], 15)[0.7] == first  # back on the other side of the screen


def test_two_kids_who_swap_sides_while_away_get_their_own_ids_back():
    w = World()
    before = w.run([(0.25, RED, BLUE), (0.75, GREEN, YELLOW)], 15)
    w.gap(2.0)
    after = w.run([(0.25, GREEN, YELLOW), (0.75, RED, BLUE)], 15)
    assert after[0.75] == before[0.25]
    assert after[0.25] == before[0.75]


def test_new_kid_in_different_clothes_gets_a_new_id_not_the_old_one():
    w = World()
    old = w.run([(0.3, RED, BLUE)], 15)[0.3]
    w.gap(2.0)
    new = w.run([(0.3, GREEN, YELLOW)], 15)[0.3]
    assert new != old


def test_ids_of_kids_on_screen_are_never_given_to_a_lookalike():
    # Two kids in the same clothes: the one on screen keeps their ID, the other gets a new one.
    w = World()
    a = w.run([(0.3, RED, BLUE)], 15)[0.3]
    ids = w.run([(0.3, RED, BLUE), (0.7, RED, BLUE)], 15)
    assert ids[0.3] == a and ids[0.7] != a


def test_reused_tracker_id_does_not_carry_the_old_identity():
    # The tracker hands out the lowest free ID again; the identity must follow the kid, not the ID.
    w = World()
    a = w.run([(0.3, RED, BLUE)], 15)[0.3]
    w.gap(2.0)
    b = w.run([(0.3, GREEN, YELLOW)], 15)[0.3]
    assert w.tracker.tracks[0].id == 1  # same tracker ID as the first kid had
    assert b != a


def test_new_track_is_held_back_only_briefly():
    w = World(decide_s=0.3)
    shown_at = None
    for i in range(20):
        if w.step([(0.5, RED, BLUE)]):
            shown_at = i
            break
    assert shown_at is not None and shown_at * DT <= 0.4


def test_gallery_forgets_after_ttl():
    w = World(ttl_s=3.0)  # the tracker itself holds a lost kid ~1 s, then the gallery takes over
    w.run([(0.3, RED, BLUE)], 15)
    w.gap(5.0)
    w.run([(0.3, RED, BLUE)], 15)
    assert w.reid.stats == {"new": 2, "rematched": 0}  # forgotten: a fresh identity
    w.gap(2.0)
    w.run([(0.3, RED, BLUE)], 15)
    assert w.reid.stats == {"new": 2, "rematched": 1}  # within the TTL: matched


def test_track_serials_are_never_reused():
    tr = Tracker()
    tr.update([kid(0.3)], 0.0)
    s1 = tr.serials()
    for i in range(1, 30):
        tr.update([], i * DT)
    tr.update([kid(0.3)], 30 * DT)
    s2 = tr.serials()
    assert list(s1) == list(s2) == [1]  # same tracker ID...
    assert s1[1] != s2[1]  # ...different track
