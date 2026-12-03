import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from kidsar.capture.video_file import VideoFile  # noqa: E402


@pytest.fixture
def clip(tmp_path):
    path = str(tmp_path / "clip.avi")
    w = cv2.VideoWriter(path, cv2.VideoWriter_fourcc(*"MJPG"), 30, (64, 48))
    for v in (0, 80, 160, 240):
        w.write(np.full((48, 64, 3), v, np.uint8))
    w.release()
    return path


def test_reads_every_frame_in_order_as_rgb(clip):
    src = VideoFile(clip, loop=False, realtime=False)
    src.start()
    means = []
    while (f := src.latest()) is not None:
        assert f.image.shape == (48, 64, 3) and f.image.dtype == np.uint8
        means.append(int(f.image.mean()))
    src.stop()
    assert len(means) == 4 and means == sorted(means) and src.ended


def test_loops(clip):
    src = VideoFile(clip, loop=True, realtime=False)
    src.start()
    frames = [src.latest() for _ in range(6)]
    src.stop()
    assert all(f is not None for f in frames)
    assert int(frames[4].image.mean()) < 10  # back to the first (black) frame


def test_realtime_waits_for_the_next_frame(clip):
    src = VideoFile(clip, realtime=True)
    src.start()
    assert src.latest() is not None
    assert src.latest() is None  # next frame not due for ~33 ms
    src.stop()


def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        VideoFile(str(tmp_path / "none.mp4")).start()
