"""The ONE place that knows the camera service's Redis message format.

The format is owned by `shared.core.camera_stream` in the `tep-shared` package (wire format 1),
the same module `my_depthai`'s broker uses to encode. We call its decoder and map the result to
our own fixed `CameraFrameMessage`, so nothing else in this repo depends on the library's types.
tests/test_codec.py checks this against messages built by the library's encoder.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Mapping, Optional, Union

from shared.core import camera_stream as wire

# The wire format this decoder was written against. A bump means fields were removed or renamed.
EXPECTED_WIRE_FORMAT = 1
if wire.WIRE_FORMAT_VERSION != EXPECTED_WIRE_FORMAT:  # pragma: no cover - guards a bad pin
    raise ImportError(
        f"tep-shared camera stream wire format {wire.WIRE_FORMAT_VERSION}, kidsar expects {EXPECTED_WIRE_FORMAT}"
    )

Raw = Union[bytes, str]


@dataclass
class CameraFrameMessage:
    camera_id: str
    cam_type: str
    output_type: str
    width: int
    height: int
    jpeg: bytes
    t_publish: datetime
    # Device capture time (tep-shared >= 0.3.0 `capture_timestamp`). None for fallback frames,
    # older brokers, or when the broker couldn't determine it.
    t_capture: Optional[datetime]
    is_fallback: bool


def decode(fields: Mapping[Raw, bytes]) -> CameraFrameMessage:
    """Decode one `camera_frames` stream entry. Raises ValueError on an unusable message.

    The library decoder never raises and fills defaults; we are stricter because a frame we
    cannot draw or time is worse than a dropped one. A fallback ("CAMERA OFFLINE") message is
    returned, not rejected, so the display can show its reconnecting screen.
    """
    m = wire.decode_frame_message(fields)
    if m["encoding"] != wire.SUPPORTED_ENCODING:
        raise ValueError(f"unsupported camera frame encoding: {m['encoding']!r}")
    if not m["frame"]:
        raise ValueError("camera message has no frame bytes")
    t_publish = wire.parse_frame_timestamp(m["timestamp"])
    if t_publish is None:
        raise ValueError(f"camera message has a missing or invalid timestamp: {m['timestamp']!r}")
    height, width = (m["shape"][0], m["shape"][1]) if m["shape"] else (0, 0)
    return CameraFrameMessage(
        camera_id=m["camera_id"],
        cam_type=m["cam_type"],
        output_type=m["output_type"],
        width=width,
        height=height,
        jpeg=m["frame"],
        t_publish=t_publish,
        t_capture=wire.parse_frame_timestamp(m["capture_timestamp"]),
        is_fallback=m["is_fallback"],
    )
