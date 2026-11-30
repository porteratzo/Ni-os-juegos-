"""RedisCamera: frames from the my_depthai broker's `camera_frames` Redis stream (ARCHITECTURE.md 2.1).

Consumption contract:
- Start after the stream's newest message at connect time (only messages published after we
  connect); never replay the backlog. On a reconnect we resume from the last id we saw.
- Each `latest()` reads whatever arrived since the last call and keeps only the NEWEST message for
  our camera id and output type. Older ones are skipped.
- Redis down or restarting is not an error: `latest()` returns None and we reconnect with backoff,
  so the pipeline's stale timer shows the "reconnecting" screen.
"""

from __future__ import annotations

import io
import logging
import time
from typing import Any, Callable, Optional

import numpy as np
from PIL import Image

from . import camera_stream_codec as codec
from .base import Frame

log = logging.getLogger(__name__)

_EMPTY = np.zeros((1, 1, 3), np.uint8)


class RedisCamera:
    def __init__(
        self,
        redis_url: str = "redis://localhost:6379/0",
        stream: str = "camera_frames",
        camera_id: str = "camera_1",
        output_type: str = "preview",
        block_ms: int = 20,
        client_factory: Optional[Callable[[], Any]] = None,
    ):
        self.stream, self.camera_id, self.output_type = stream, camera_id, output_type
        self.block_ms = block_ms
        self._factory = client_factory or (lambda: _redis_from_url(redis_url))
        self._client: Any = None
        self._last_id = "$"
        self._retry_at = 0.0
        self._backoff = 0.5
        self.skipped = 0  # messages dropped because a newer one was in the same read (metrics)
        self.bad = 0  # messages that failed to decode

    # --- FrameSource
    def start(self) -> None:
        self._last_id = "$"
        self._connect()

    def stop(self) -> None:
        if self._client is not None:
            try:
                self._client.close()
            except Exception:  # noqa: BLE001 - closing a dead connection must not raise
                pass
        self._client = None

    def latest(self) -> Optional[Frame]:
        if self._client is None and not self._connect():
            return None
        try:
            # COUNT is a safety cap; at 30 fps and a ~20 ms block a read holds 1-2 messages.
            resp = self._client.xread({self.stream: self._last_id}, count=100, block=self.block_ms)
        except Exception as e:  # noqa: BLE001 - any redis/network error means "no frame, reconnect"
            log.warning("redis read failed (%s); reconnecting", e)
            self.stop()
            self._retry_at = time.monotonic() + self._backoff
            return None
        if not resp:
            return None
        _, entries = resp[0]
        self._last_id = _s(entries[-1][0])  # advance past everything we saw, used or not
        for i in range(len(entries) - 1, -1, -1):
            frame = self._to_frame(entries[i][1])
            if frame is not None:
                self.skipped += i
                return frame
        return None

    # --- internals
    def _connect(self) -> bool:
        if time.monotonic() < self._retry_at:
            return False
        try:
            client = self._factory()
            client.ping()
        except Exception as e:  # noqa: BLE001
            log.warning("redis not reachable (%s); retrying in %.1fs", e, self._backoff)
            self._retry_at = time.monotonic() + self._backoff
            self._backoff = min(self._backoff * 2, 5.0)
            return False
        self._client = client
        self._backoff = 0.5
        if self._last_id == "$":
            # Pin "$" to a concrete id now. Re-sending "$" on every read would lose anything
            # published between two reads; a concrete id never does, and still skips the backlog.
            try:
                last = client.xrevrange(self.stream, count=1)
            except Exception:  # noqa: BLE001
                last = []
            self._last_id = _s(last[0][0]) if last else "0-0"
        return True

    def _to_frame(self, fields: Any) -> Optional[Frame]:
        try:
            m = codec.decode(fields)
        except ValueError as e:
            self.bad += 1
            log.debug("dropping camera message: %s", e)
            return None
        if m.camera_id != self.camera_id or (m.output_type != self.output_type and not m.is_fallback):
            return None
        t_ms = int((m.t_capture or m.t_publish).timestamp() * 1000)
        if m.is_fallback:
            return Frame(image=_EMPTY, t_capture_ms=t_ms, camera_id=m.camera_id, offline=True)
        try:
            image = np.asarray(Image.open(io.BytesIO(m.jpeg)).convert("RGB"))
        except Exception:  # noqa: BLE001 - corrupt JPEG
            self.bad += 1
            return None
        return Frame(image=image, t_capture_ms=t_ms, camera_id=m.camera_id, jpeg=m.jpeg)


def _s(v: Any) -> str:
    return v.decode() if isinstance(v, bytes) else str(v)


def _redis_from_url(url: str) -> Any:
    import redis  # optional dependency: pip install -e '.[redis]'

    return redis.Redis.from_url(url, socket_timeout=2.0, socket_connect_timeout=2.0)
