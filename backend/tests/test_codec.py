"""Contract tests: our decoder against messages built by the camera service's own encoder."""

import base64
import json
from datetime import timezone
from pathlib import Path

import pytest
from shared.core import camera_stream as wire

from kidsar.capture import camera_stream_codec as codec

FIX = json.loads((Path(__file__).parent / "fixtures" / "camera_message.json").read_text())
JPEG = base64.b64decode(FIX["frame_b64"])


def _recorded(**over):
    """The committed fixture as Redis returns it (bytes keys and values)."""
    f = {k.encode(): v.encode() for k, v in FIX["fields"].items()}
    f[b"frame"] = JPEG
    for k, v in over.items():
        if v is None:
            f.pop(k.encode(), None)
        else:
            f[k.encode()] = v if isinstance(v, bytes) else v.encode()
    return f


def _live(**kw):
    """A message built now by the pinned library's encoder, keyed the way redis-py returns it."""
    args = dict(camera_id="camera_1", cam_type="color", output_type="video", frame=JPEG, shape=(720, 1280, 3))
    args.update(kw)
    return {k.encode(): v for k, v in wire.encode_frame_message(**args).items()}


def test_fixture_matches_pinned_wire_format():
    assert FIX["wire_format"] == wire.WIRE_FORMAT_VERSION == codec.EXPECTED_WIRE_FORMAT
    # The recorded message has exactly the fields today's encoder writes (without the optional
    # capture_timestamp), so a renamed field shows up here.
    assert set(_recorded()) == set(_live())
    assert set(_live(capture_timestamp="2026-12-01T10:00:00+00:00")) - set(_live()) == {b"capture_timestamp"}


def test_decode_recorded_fixture():
    m = codec.decode(_recorded())
    assert (m.camera_id, m.cam_type, m.output_type, m.width, m.height) == ("camera_1", "color", "preview", 64, 36)
    assert m.jpeg[:2] == b"\xff\xd8" and not m.is_fallback
    assert m.t_capture is None  # recorded from a broker that did not send capture_timestamp
    assert m.t_publish.year == 2026 and m.t_publish.tzinfo is not None


def test_decode_live_encoder_message():
    m = codec.decode(_live())
    assert (m.width, m.height, m.output_type) == (1280, 720, "video")
    assert m.t_publish.tzinfo == timezone.utc


def test_capture_timestamp_used_when_present():
    m = codec.decode(_live(capture_timestamp="2026-12-01T10:00:00.000000+00:00",
                           timestamp="2026-12-01T10:00:00.045000+00:00"))
    assert m.t_capture is not None and (m.t_publish - m.t_capture).total_seconds() == 0.045


def test_str_keys_accepted():
    assert codec.decode({k.decode(): v for k, v in _live().items()}).camera_id == "camera_1"


def test_fallback_flag():
    assert codec.decode(_live(is_fallback=True)).is_fallback
    assert not codec.decode(_recorded(is_fallback=None)).is_fallback  # older brokers omit it


def test_missing_shape_gives_zero_size():
    m = codec.decode(_recorded(shape=None))
    assert (m.width, m.height) == (0, 0)


@pytest.mark.parametrize("over", [{"frame": None}, {"timestamp": None}, {"timestamp": "not-a-time"}])
def test_unusable_message_rejected(over):
    with pytest.raises(ValueError):
        codec.decode(_recorded(**over))


def test_non_jpeg_rejected():
    with pytest.raises(ValueError):
        codec.decode(_live(encoding="png"))
