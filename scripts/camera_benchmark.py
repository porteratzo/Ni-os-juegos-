#!/usr/bin/env python3
"""M1a benchmark: how fast and how fresh are frames from the my_depthai broker over Redis?

Run on the NUC with the broker publishing:

    python scripts/camera_benchmark.py --seconds 20 --camera-id camera_1 --output preview

Reports, for our camera id and output type:
- fps published, and how many messages arrived in a batch (more than 1 means we fell behind)
- age at read: now minus the broker's publish timestamp (Redis hop plus our read).
- capture age: now minus the device capture timestamp (my_depthai >= 0.2.0), i.e. the whole
  camera -> PoE -> broker -> Redis -> us path, minus exposure. Missing on older brokers.
- JPEG size and decode time (PIL, what the vision service does).

Needs only the backend's dependencies plus redis: `pip install -e 'backend[redis]'`.
"""

from __future__ import annotations

import argparse
import io
import statistics
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from PIL import Image  # noqa: E402

from kidsar.capture import camera_stream_codec as codec  # noqa: E402


def pct(values: list[float], p: float) -> float:
    if not values:
        return float("nan")
    s = sorted(values)
    return s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--redis-url", default="redis://localhost:6379/0")
    ap.add_argument("--stream", default="camera_frames")
    ap.add_argument("--camera-id", default="camera_1")
    ap.add_argument("--output", default="preview", help="output_type to measure")
    ap.add_argument("--seconds", type=float, default=15.0)
    args = ap.parse_args()

    import redis

    r = redis.Redis.from_url(args.redis_url, socket_timeout=2.0)
    r.ping()
    last = r.xrevrange(args.stream, count=1)
    last_id = last[0][0] if last else b"0-0"

    ages, cap_ages, sizes, decodes, batch_sizes = [], [], [], [], []
    seen_other, fallbacks, bad, shape = set(), 0, 0, None
    t_end = time.monotonic() + args.seconds
    t_first = t_last = None
    while time.monotonic() < t_end:
        resp = r.xread({args.stream: last_id}, count=1000, block=100)
        if not resp:
            continue
        entries = resp[0][1]
        last_id = entries[-1][0]
        ours = 0
        for _, fields in entries:
            now = datetime.now(timezone.utc)
            try:
                m = codec.decode(fields)
            except ValueError:
                bad += 1
                continue
            if (m.camera_id, m.output_type) != (args.camera_id, args.output):
                seen_other.add((m.camera_id, m.output_type))
                continue
            if m.is_fallback:
                fallbacks += 1
                continue
            ours += 1
            t_last = time.monotonic()
            t_first = t_first or t_last
            ages.append((now - m.t_publish).total_seconds() * 1000)
            if m.t_capture is not None:
                cap_ages.append((now - m.t_capture).total_seconds() * 1000)
            sizes.append(len(m.jpeg))
            t0 = time.perf_counter()
            img = Image.open(io.BytesIO(m.jpeg)).convert("RGB")
            img.load()
            decodes.append((time.perf_counter() - t0) * 1000)
            shape = img.size
        if ours:
            batch_sizes.append(ours)

    n = len(ages)
    print(f"stream={args.stream} camera={args.camera_id} output={args.output} window={args.seconds:.0f}s")
    if not n:
        print("No frames for this camera/output. Seen instead:", sorted(seen_other) or "nothing")
        return 1
    fps = (n - 1) / (t_last - t_first) if n > 1 and t_last > t_first else float("nan")
    print(f"frames          {n}  ({fps:.1f} fps), size {shape[0]}x{shape[1]}")
    print(f"age at read ms  p50 {pct(ages, 50):.1f}  p95 {pct(ages, 95):.1f}  max {max(ages):.1f}"
          "  (since broker publish)")
    if cap_ages:
        print(f"capture age ms  p50 {pct(cap_ages, 50):.1f}  p95 {pct(cap_ages, 95):.1f}  max {max(cap_ages):.1f}"
              f"  (since device capture; {len(cap_ages)}/{n} frames had it)")
    else:
        print("capture age ms  n/a (broker does not send capture_timestamp; needs my_depthai >= 0.2.0)")
    print(f"jpeg KB         mean {statistics.mean(sizes) / 1024:.0f}  p95 {pct(sizes, 95) / 1024:.0f}")
    print(f"decode ms       p50 {pct(decodes, 50):.1f}  p95 {pct(decodes, 95):.1f}")
    behind = sum(1 for b in batch_sizes if b > 1)
    print(f"reads with >1 frame waiting: {behind}/{len(batch_sizes)}")
    print(f"fallback (offline) frames: {fallbacks}, undecodable: {bad}")
    if seen_other:
        print("other camera/outputs on the stream:", sorted(seen_other))
    return 0


if __name__ == "__main__":
    sys.exit(main())
