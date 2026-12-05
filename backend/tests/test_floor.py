import json
import time

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from fastapi.testclient import TestClient  # noqa: E402

from kidsar.capture.base import Frame  # noqa: E402
from kidsar.config import Settings  # noqa: E402
from kidsar.pipeline import Pipeline  # noqa: E402
from kidsar.protocol import decode_message  # noqa: E402
from kidsar.server import create_app  # noqa: E402
from kidsar.tags.floor import CalibrationError, FloorCalibration, calibrate, order_quad  # noqa: E402
from kidsar.vision.fake_pose import FakePose  # noqa: E402

W, H = 1280, 720


def floor_scene(ids=(0, 1, 2, 3), order=(2, 0, 3, 1)):
    """A 1280x720 camera view of a floor with tags at its corners, seen in perspective.

    `order` places the tag ids in the corners in a scrambled way: calibration must not care.
    Returns the image and the expected back-left, back-right, front-right, front-left centres."""
    size, tag = 1000, 120
    floor = np.full((size, size), 200, np.uint8)
    d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    centres = [(100, 100), (900, 100), (900, 900), (100, 900)]  # bl, br, fr, fl on the flat floor
    for (cx, cy), slot in zip(centres, order):
        if slot >= len(ids):
            continue
        m = cv2.aruco.generateImageMarker(d, ids[slot], tag)
        pad = np.full((tag + 40, tag + 40), 255, np.uint8)
        pad[20:-20, 20:-20] = m
        h2 = pad.shape[0] // 2
        floor[cy - h2:cy + h2, cx - h2:cx + h2] = pad
    # Perspective: far edge narrow and high, near edge wide and low.
    src = np.float32([[0, 0], [size, 0], [size, size], [0, size]])
    dst = np.float32([[420, 330], [860, 330], [1180, 690], [100, 690]])
    M = cv2.getPerspectiveTransform(src, dst)
    img = cv2.warpPerspective(floor, M, (W, H), borderValue=90)
    pts = cv2.perspectiveTransform(np.float32([centres]), M)[0] / (W, H)
    return cv2.cvtColor(img, cv2.COLOR_GRAY2RGB), pts


def test_calibrate_finds_the_play_area_in_perspective():
    img, expected = floor_scene()
    cal = calibrate(img)
    assert np.allclose(np.array(cal.quad), expected, atol=0.004)
    assert cal.image_size == (W, H)


def test_missing_tag_is_reported():
    img, _ = floor_scene(ids=(0, 1, 2))  # tag 3 never placed
    with pytest.raises(CalibrationError) as e:
        calibrate(img)
    assert "[3]" in str(e.value) and e.value.found == [0, 1, 2]


def test_order_quad_sorts_back_then_front():
    q = order_quad(np.array([[0.9, 0.9], [0.3, 0.4], [0.1, 0.95], [0.7, 0.42]]))
    assert q.tolist() == [[0.3, 0.4], [0.7, 0.42], [0.9, 0.9], [0.1, 0.95]]


def test_save_load_roundtrip(tmp_path):
    cal = FloorCalibration([(0.3, 0.4), (0.7, 0.4), (0.9, 0.9), (0.1, 0.9)], (W, H))
    f = tmp_path / "sub" / "floor.json"
    cal.save(f)
    assert FloorCalibration.load(f).quad == cal.quad
    assert FloorCalibration.load(tmp_path / "none.json") is None
    assert json.loads(f.read_text())["image_size"] == [W, H]


class StillSource:
    def __init__(self, image):
        self.image = image
    def start(self): pass
    def stop(self): pass
    def latest(self):
        time.sleep(0.01)
        return Frame(self.image, int(time.time() * 1000))


def test_calibrate_endpoint_saves_and_streams_the_floor(tmp_path):
    img, expected = floor_scene()
    s = Settings(floor_file=str(tmp_path / "floor.json"), photo_dir=str(tmp_path / "p"))
    app = create_app(s, Pipeline(StillSource(img), FakePose(1)))
    with TestClient(app) as c:
        assert c.get("/api/floor").json()["calibrated"] is False
        deadline = time.time() + 2
        while c.post("/api/floor/calibrate").status_code == 503 and time.time() < deadline:
            time.sleep(0.02)
        r = c.post("/api/floor/calibrate").json()
        assert r["ok"] and np.allclose(r["quad"], expected, atol=0.004)
        with c.websocket_connect("/ws/stream") as ws:
            # The first frame can be one encoded just before calibration finished (the stream
            # always hands out the newest frame it already has), so read a few.
            for _ in range(20):
                header, _ = decode_message(ws.receive_bytes())
                if header.floor is not None:
                    break
        assert header.floor is not None and np.allclose(header.floor, expected, atol=0.004)
    # A restart loads the saved calibration.
    app2 = create_app(s, Pipeline(StillSource(img), FakePose(1)))
    with TestClient(app2) as c:
        assert c.get("/api/floor").json()["calibrated"] is True


def test_calibrate_endpoint_explains_missing_tags(tmp_path):
    img, _ = floor_scene(ids=(0, 1))
    s = Settings(floor_file=str(tmp_path / "floor.json"), photo_dir=str(tmp_path / "p"))
    with TestClient(create_app(s, Pipeline(StillSource(img), FakePose(1)))) as c:
        deadline = time.time() + 2
        r = c.post("/api/floor/calibrate")
        while r.status_code == 503 and time.time() < deadline:
            time.sleep(0.02)
            r = c.post("/api/floor/calibrate")
        assert r.status_code == 422 and r.json()["found"] == [0, 1]
    assert not (tmp_path / "floor.json").exists()
