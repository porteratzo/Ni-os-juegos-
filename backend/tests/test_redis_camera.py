"""RedisCamera against an in-memory Redis, with messages from the camera service's own encoder."""

import io
import time

import fakeredis
import numpy as np
import pytest
from PIL import Image
from shared.core.camera_stream import encode_frame_message

from kidsar.capture.redis_camera import RedisCamera
from kidsar.config import Settings
from kidsar.pipeline import Pipeline
from kidsar.protocol import decode_message
from kidsar.server import build_pipeline
from kidsar.vision.fake_pose import NoPose

STREAM = "camera_frames"


def _jpeg(value: int, w: int = 64, h: int = 36) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(np.full((h, w, 3), value, np.uint8)).save(buf, format="JPEG", quality=95)
    return buf.getvalue()


@pytest.fixture
def server():
    return fakeredis.FakeServer()


def _client(server):
    return fakeredis.FakeRedis(server=server)


def _publish(server, value=128, camera_id="camera_1", output_type="preview", fallback=False):
    fields = encode_frame_message(camera_id=camera_id, cam_type="color", output_type=output_type,
                                  frame=_jpeg(value), shape=(36, 64, 3), is_fallback=fallback)
    _client(server).xadd(STREAM, fields)


def _cam(server, **kw):
    cam = RedisCamera(stream=STREAM, block_ms=1, client_factory=lambda: _client(server), **kw)
    cam.start()
    return cam


def test_ignores_backlog_from_before_start(server):
    _publish(server, 10)
    cam = _cam(server)
    assert cam.latest() is None
    _publish(server, 200)
    f = cam.latest()
    assert f is not None and abs(int(f.image.mean()) - 200) < 3


def test_keeps_only_newest_and_forwards_camera_jpeg(server):
    cam = _cam(server)
    for v in (10, 60, 110, 160):
        _publish(server, v)
    f = cam.latest()
    assert abs(int(f.image.mean()) - 160) < 3 and cam.skipped == 3
    assert f.jpeg[:2] == b"\xff\xd8" and f.image.shape == (36, 64, 3) and not f.offline
    assert abs(f.t_capture_ms - time.time() * 1000) < 5000
    assert cam.latest() is None  # nothing new: no replay


def test_filters_other_cameras_and_outputs(server):
    cam = _cam(server, camera_id="camera_1", output_type="preview")
    _publish(server, 50)
    _publish(server, 99, camera_id="camera_2")
    _publish(server, 99, output_type="video")
    f = cam.latest()
    assert abs(int(f.image.mean()) - 50) < 3


def test_fallback_is_offline(server):
    cam = _cam(server)
    _publish(server, 0, fallback=True)
    f = cam.latest()
    assert f.offline and f.jpeg is None


def test_bad_message_dropped(server):
    cam = _cam(server)
    _client(server).xadd(STREAM, {"camera_id": "camera_1", "encoding": "png", "frame": b"x"})
    assert cam.latest() is None and cam.bad == 1


def test_redis_down_returns_none_then_recovers(server):
    calls = {"n": 0}

    def factory():
        calls["n"] += 1
        if calls["n"] == 1:
            raise ConnectionError("redis not up yet")
        return _client(server)

    cam = RedisCamera(stream=STREAM, block_ms=1, client_factory=factory)
    cam.start()
    assert cam.latest() is None  # inside backoff window
    cam._retry_at = 0  # skip the wait
    assert cam.latest() is None and calls["n"] == 2  # connected, no new data yet
    _publish(server, 77)
    assert cam.latest() is not None


def test_pipeline_streams_camera_jpeg_unchanged(server):
    cam = _cam(server)
    p = Pipeline(cam, NoPose())
    p.start()
    _publish(server, 140)
    item = p.wait_newer(0, timeout=2)
    p.stop()
    header, jpeg = decode_message(item[1])
    assert jpeg == _jpeg(140) and header.people == [] and (header.width, header.height) == (64, 36)


def test_build_pipeline_redis_without_model_shows_raw_video():
    p = build_pipeline(Settings(source="redis", pose_model="/nonexistent/pose.onnx"))
    assert isinstance(p.source, RedisCamera) and isinstance(p.pose, NoPose)
