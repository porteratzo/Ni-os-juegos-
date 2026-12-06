import time

import numpy as np
from fastapi.testclient import TestClient

from kidsar.capture.base import Frame
from kidsar.config import Settings
from kidsar.pipeline import Pipeline
from kidsar.protocol import decode_message
from kidsar.server import create_app
from kidsar.vision.fake_pose import FakePose


class ScriptedSource:
    """Hands out queued frames once each; used to test stale/offline behaviour."""
    def __init__(self, frames):
        self.frames = list(frames)
    def start(self): pass
    def stop(self): pass
    def latest(self):
        return self.frames.pop(0) if self.frames else None


def _img():
    return np.zeros((36, 64, 3), np.uint8)


def test_stream_delivers_frames_with_people():
    app = create_app(Settings(width=320, height=180, fps=30))
    with TestClient(app) as c:
        assert c.get("/health").json()["ok"]
        with c.websocket_connect("/ws/stream") as ws:
            header, jpeg = decode_message(ws.receive_bytes())
            assert jpeg[:2] == b"\xff\xd8"
            assert header.width == 320 and len(header.people) == 2
            h2, _ = decode_message(ws.receive_bytes())
            assert h2.frame_id > header.frame_id
        m = c.get("/metrics").json()
        assert m["frames"] > 0 and m["timing_ms"] is not None


def test_consumer_only_gets_newest_frame():
    frames = [Frame(_img(), int(time.time() * 1000)) for _ in range(5)]
    p = Pipeline(ScriptedSource(frames), FakePose(1))
    p.start()
    time.sleep(0.3)  # let all five be processed while nobody consumes
    item = p.wait_newer(0, timeout=1)
    p.stop()
    assert item is not None and item[0] == 5  # skipped 1-4: no backlog


def test_offline_frame_flagged():
    p = Pipeline(ScriptedSource([Frame(_img(), 0, offline=True)]), FakePose(1))
    p.start()
    item = p.wait_newer(0, timeout=1)
    p.stop()
    header, jpeg = decode_message(item[1])
    assert header.camera_offline and jpeg == b"" and header.people == []


def test_silence_becomes_offline_message():
    p = Pipeline(ScriptedSource([]), FakePose(1), stale_after_s=0.1)
    p.start()
    item = p.wait_newer(0, timeout=1)
    p.stop()
    assert item is not None and decode_message(item[1])[0].camera_offline


def test_camera_counts_as_offline_until_first_frame():
    # Regression (NUC install dry run): /health said camera_offline=false for the first second
    # after start, before any frame had arrived, so setup-nuc.sh reported a healthy camera while
    # the broker was crash-looping.
    p = Pipeline(ScriptedSource([]), FakePose(1), stale_after_s=60)
    p.start()
    time.sleep(0.05)
    offline_before = p.metrics.camera_offline
    p.stop()
    assert offline_before


def test_first_real_frame_clears_offline():
    p = Pipeline(ScriptedSource([Frame(_img(), int(time.time() * 1000))]), FakePose(1))
    p.start()
    p.wait_newer(0, timeout=1)
    p.stop()
    assert not p.metrics.camera_offline


def test_private_art_listing(tmp_path, monkeypatch):
    import kidsar.server as srv

    (tmp_path / "celeste").mkdir()
    (tmp_path / "celeste" / "ears.png").write_bytes(b"\x89PNG")
    (tmp_path / "celeste" / "notes.txt").write_text("not served in the listing")
    (tmp_path / "gigante-roca").mkdir()
    (tmp_path / "gigante-roca" / "manifest.json").write_text('{"name": "Gigante Roca", "attachments": []}')
    (tmp_path / "gigante-roca" / "fist.png").write_bytes(b"\x89PNG")
    (tmp_path / "empty").mkdir()
    monkeypatch.setattr(srv, "PRIVATE_ART", tmp_path)
    s = Settings(width=160, height=90, photo_dir=str(tmp_path / "p"), floor_file=str(tmp_path / "f.json"))
    with TestClient(create_app(s)) as c:
        assert c.get("/api/private-art").json() == {
            "art": {"celeste": ["ears.png"], "gigante-roca": ["fist.png", "manifest.json"]}}
        assert c.get("/private-art/celeste/ears.png").content == b"\x89PNG"
