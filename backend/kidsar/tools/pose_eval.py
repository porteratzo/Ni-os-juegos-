"""Run a clip through pose + tracking and report speed and ID stability (M1b check, no camera).

    python -m kidsar.tools.pose_eval clip.mp4 [--out review.mp4] [--max-frames 300]

Prints per-stage timing and, per track ID, how many frames it lived. With --out, writes the
clip with skeletons and ID labels drawn, to check by eye that IDs stay on the same person.
"""

from __future__ import annotations

import argparse
import statistics
import time
from collections import Counter
from pathlib import Path

import numpy as np

from ..capture.video_file import VideoFile
from ..tracking.tracker import Tracker
from ..vision.models import DEFAULT_MODEL
from ..vision.yolo_pose import YoloPose

BONES = [(5, 7), (7, 9), (6, 8), (8, 10), (5, 6), (5, 11), (6, 12), (11, 12),
         (11, 13), (13, 15), (12, 14), (14, 16), (0, 1), (0, 2), (1, 3), (2, 4)]
COLORS = [(66, 135, 245), (245, 66, 96), (66, 245, 135), (245, 200, 66), (180, 66, 245), (66, 230, 245)]


def draw(img: np.ndarray, people, kp_conf: float = 0.3) -> np.ndarray:
    import cv2

    out = img[:, :, ::-1].copy()  # to BGR for OpenCV
    h, w = out.shape[:2]
    for p in people:
        col = COLORS[(p.id - 1) % len(COLORS)]
        pts = [(int(k.x * w), int(k.y * h), k.c) for k in p.keypoints]
        for a, b in BONES:
            if pts[a][2] >= kp_conf and pts[b][2] >= kp_conf:
                cv2.line(out, pts[a][:2], pts[b][:2], col, 2)
        x0, y0 = int(p.bbox[0] * w), int(p.bbox[1] * h)
        cv2.rectangle(out, (x0, y0), (int(p.bbox[2] * w), int(p.bbox[3] * h)), col, 1)
        cv2.putText(out, f"#{p.id}", (x0, max(12, y0 - 4)), cv2.FONT_HERSHEY_SIMPLEX, 0.5, col, 2)
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("clip")
    ap.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    ap.add_argument("--out", type=Path, help="write an annotated video (.mp4)")
    ap.add_argument("--max-frames", type=int, default=0)
    ap.add_argument("--threads", type=int, default=0)
    a = ap.parse_args()

    import cv2

    src = VideoFile(a.clip, loop=False, realtime=False)
    src.start()
    pose, tracker = YoloPose(a.model, threads=a.threads), Tracker()
    writer = None
    pose_ms, track_ms, detected, published = [], [], [], []
    lifetimes: Counter = Counter()
    n = 0
    while True:
        frame = src.latest()
        if frame is None or (a.max_frames and n >= a.max_frames):
            break
        t = n / src.fps  # clip time, so smoothing sees the real frame spacing
        t0 = time.perf_counter()
        raw = pose.estimate(frame.image, t)
        t1 = time.perf_counter()
        people = tracker.update(raw, t)
        t2 = time.perf_counter()
        pose_ms.append((t1 - t0) * 1000); track_ms.append((t2 - t1) * 1000)
        detected.append(len(raw)); published.append(len(people))
        lifetimes.update(p.id for p in people)
        if a.out:
            img = draw(frame.image, people)
            if writer is None:
                writer = cv2.VideoWriter(str(a.out), cv2.VideoWriter_fourcc(*"mp4v"), src.fps,
                                         (img.shape[1], img.shape[0]))
            writer.write(img)
        n += 1
    src.stop()
    if writer is not None:
        writer.release()
    if not n:
        print("no frames read")
        return 1
    q = lambda xs, p: sorted(xs)[min(len(xs) - 1, int(p / 100 * (len(xs) - 1)))]  # noqa: E731
    print(f"{a.clip}: {n} frames at {src.fps:.1f} fps, {frame_size(a.clip)}")
    print(f"runtime: {', '.join(pose.providers)}")
    print(f"pose  ms  p50 {q(pose_ms, 50):.1f}  p95 {q(pose_ms, 95):.1f}  (budget 20)")
    print(f"track ms  p50 {q(track_ms, 50):.2f}  p95 {q(track_ms, 95):.2f}  (budget 2)")
    print(f"people per frame: detected mean {statistics.mean(detected):.2f}, "
          f"published mean {statistics.mean(published):.2f}")
    confirmed = len(lifetimes)
    print(f"tracks started: {tracker.created} (incl. unconfirmed blips); "
          f"ID numbers shown: {confirmed}; frames per ID number (numbers are reused): "
          + ", ".join(f"#{i}:{c}" for i, c in sorted(lifetimes.items())))
    if a.out:
        print(f"annotated video: {a.out}")
    return 0


def frame_size(path: str) -> str:
    import cv2

    cap = cv2.VideoCapture(path)
    s = f"{int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))}x{int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))}"
    cap.release()
    return s


if __name__ == "__main__":
    raise SystemExit(main())
