"""Pose ON the OAK camera (RVC2 Myriad X or RVC4): how fast, how late, and is the video still OK?

The camera can run a YOLO pose model itself and send only people + keypoints to the NUC, which
would leave the NUC's CPU/GPU/NPU free. This measures that path with Luxonis' prebuilt models
from their model zoo (or your own NN archive converted with Luxonis HubAI).

    pip install depthai depthai-nodes            # DepthAI v3
    # stop the my_depthai broker first: only one host can drive the camera at a time
    python -m kidsar.tools.oak_pose_bench --ip 192.168.1.50            # PoE camera; omit --ip for USB
    python -m kidsar.tools.oak_pose_bench --models luxonis/yolo26-nano-pose-estimation:coco-512x384 --fps 15

Per model it reports: NN results per second, latency (camera capture -> result on the host,
using DepthAI's host-synced timestamps: p50/p95/p99), people found per frame, and, with
--with-video, whether the 1280x720 game video stream still holds its fps alongside the model.
Writes bench-results/oak-<time>/summary.md and results.json.

Prebuilt RVC2 pose models (models.luxonis.com, FP16; AGPL-3.0 like ours):
  luxonis/yolo26-nano-pose-estimation:coco-512x288   ~29.8 inf/s on RVC2 (Luxonis' number)
  luxonis/yolo26-nano-pose-estimation:coco-512x384   ~24.0 inf/s on RVC2
  luxonis/yolov8-nano-pose-estimation:coco-512x288   ~33.2 inf/s on RVC2 (needs depthai-nodes parser)
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

DEFAULT_MODELS = [
    "luxonis/yolo26-nano-pose-estimation:coco-512x288",
    "luxonis/yolo26-nano-pose-estimation:coco-512x384",
    "luxonis/yolov8-nano-pose-estimation:coco-512x288",
]
RESULTS_DIR = Path(__file__).resolve().parents[3] / "bench-results"


def pct(values: list[float], p: float) -> float:
    if not values:
        return math.nan
    s = sorted(values)
    k = (len(s) - 1) * p / 100
    lo, hi = math.floor(k), math.ceil(k)
    return s[lo] + (s[hi] - s[lo]) * (k - lo)


def summarize(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "mean": math.nan, "p50": math.nan, "p95": math.nan, "p99": math.nan}
    return {"n": len(values), "mean": statistics.fmean(values), "p50": pct(values, 50), "p95": pct(values, 95),
            "p99": pct(values, 99)}


def _people(msg) -> tuple[int, int]:
    """(people, keypoints with confidence) from a DepthAI ImgDetections or depthai-nodes message."""
    dets = getattr(msg, "detections", None) or []
    kps = 0
    for d in dets:
        get = getattr(d, "getKeypoints", None)
        pts = get() if callable(get) else getattr(d, "keypoints", None) or []
        kps += len(pts)
    return len(dets), kps


def _open_device(ip: Optional[str]):
    import depthai as dai

    return dai.Device(dai.DeviceInfo(ip)) if ip else dai.Device()


def bench_model(model: str, a: argparse.Namespace) -> dict:
    import depthai as dai

    row: dict = {"model": model, "fps_requested": a.fps, "status": "ok"}
    device = _open_device(a.ip)
    row["device"] = {"name": device.getDeviceName(), "platform": str(device.getPlatformAsString()),
                     "mxid": device.getDeviceId() if hasattr(device, "getDeviceId") else ""}
    with dai.Pipeline(device) as pipeline:
        cam = pipeline.create(dai.node.Camera).build(dai.CameraBoardSocket.CAM_A)
        local = model.endswith(".tar.xz") or Path(model).exists()
        source = dai.NNArchive(model) if local else dai.NNModelDescription(model)
        if a.parser == "nodes" or (a.parser == "auto" and "yolov8" in model):
            from depthai_nodes.node import ParsingNeuralNetwork

            nn = pipeline.create(ParsingNeuralNetwork).build(cam, source, fps=a.fps)
        else:
            nn = pipeline.create(dai.node.DetectionNetwork).build(cam, source, fps=a.fps)
        q_nn = nn.out.createOutputQueue(maxSize=4, blocking=False)
        q_vid = None
        if a.with_video:
            vid = cam.requestOutput((1280, 720), type=dai.ImgFrame.Type.NV12, fps=a.video_fps)
            q_vid = vid.createOutputQueue(maxSize=4, blocking=False)
        t_start = time.monotonic()
        pipeline.start()
        row["startup_s"] = time.monotonic() - t_start
        lat, people, kps, nn_times, vid_times = [], [], [], [], []
        t_end = time.monotonic() + a.warmup + a.seconds
        t_measure = time.monotonic() + a.warmup
        while pipeline.isRunning() and time.monotonic() < t_end:
            msg = q_nn.tryGet()
            if q_vid is not None:
                while (f := q_vid.tryGet()) is not None:
                    if time.monotonic() >= t_measure:
                        vid_times.append(time.monotonic())
            if msg is None:
                time.sleep(0.001)
                continue
            now = time.monotonic()
            if now < t_measure:
                continue
            lat.append((dai.Clock.now() - msg.getTimestamp()).total_seconds() * 1000)
            n, k = _people(msg)
            people.append(n)
            kps.append(k)
            nn_times.append(now)
        try:
            row["chip_temp_c"] = device.getChipTemperature().average
        except Exception:  # noqa: BLE001 - informative only
            pass
    rate = lambda ts: (len(ts) - 1) / (ts[-1] - ts[0]) if len(ts) > 1 else 0.0  # noqa: E731
    row.update(nn_fps=rate(nn_times), latency_ms=summarize(lat),
               people_mean=statistics.fmean(people) if people else math.nan,
               keypoints_per_person=(sum(kps) / sum(people)) if sum(people) else math.nan,
               video_fps=rate(vid_times) if a.with_video else None)
    return row


def summary_markdown(rows: list[dict], a: argparse.Namespace) -> str:
    f = lambda v, nd=1: "–" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.{nd}f}"  # noqa: E731
    lines = [f"# OAK on-device pose benchmark, {datetime.now():%Y-%m-%d %H:%M}", "",
             f"- requested NN fps {a.fps:g}, {a.seconds:g} s measured after {a.warmup:g} s warmup"
             + (f", 1280x720 video at {a.video_fps:g} fps alongside" if a.with_video else ""),
             "- latency = camera capture -> result on the host (DepthAI host-synced timestamps). For the game,"
             " compare with NUC capture age + pose time; the video frame itself still comes over the broker.", "",
             "| model | device | NN fps | latency p50 | p95 | p99 | people | kp/person | video fps | temp C | status |",
             "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r.get("status") != "ok":
            lines.append(f"| {r['model']} | | | | | | | | | | {r['status']} |")
            continue
        L = r["latency_ms"]
        dev = r.get("device", {})
        lines.append(f"| {r['model']} | {dev.get('name', '')} {dev.get('platform', '')} | {f(r['nn_fps'])} "
                     f"| {f(L['p50'])} | {f(L['p95'])} | {f(L['p99'])} | {f(r['people_mean'])} "
                     f"| {f(r['keypoints_per_person'], 0)} | {f(r['video_fps'])} | {f(r.get('chip_temp_c'))} | ok |")
    return "\n".join(lines) + "\n"


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--ip", help="PoE camera IP (default: first device found)")
    ap.add_argument("--models", nargs="+", default=DEFAULT_MODELS,
                    help="Luxonis zoo slugs (luxonis/<model>:<variant>) or paths to NN archives (.tar.xz)")
    ap.add_argument("--fps", type=float, default=30.0,
                    help="camera fps feeding the model; ask for more than it can do to find its ceiling")
    ap.add_argument("--seconds", type=float, default=20.0)
    ap.add_argument("--warmup", type=float, default=3.0)
    ap.add_argument("--parser", choices=["auto", "native", "nodes"], default="auto",
                    help="native = dai.node.DetectionNetwork; nodes = depthai-nodes ParsingNeuralNetwork")
    ap.add_argument("--with-video", action="store_true", help="also stream 1280x720 video (the game's feed)")
    ap.add_argument("--video-fps", type=float, default=30.0)
    ap.add_argument("--out", help="results folder (default bench-results/oak-<time>)")
    a = ap.parse_args(argv)
    try:
        import depthai  # noqa: F401
    except ImportError:
        sys.exit("needs DepthAI v3: pip install depthai depthai-nodes")
    out_dir = Path(a.out) if a.out else RESULTS_DIR / f"oak-{datetime.now():%Y%m%d-%H%M%S}"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for m in a.models:
        print(f"{m} ...", flush=True)
        try:
            r = bench_model(m, a)
        except Exception as ex:  # noqa: BLE001 - keep going through the list
            r = {"model": m, "status": f"error: {type(ex).__name__}: {str(ex).splitlines()[0][:200]}"}
        print(json.dumps(r, default=str))
        rows.append(r)
        time.sleep(2)  # let the device reset between pipelines
    (out_dir / "results.json").write_text(json.dumps({"args": vars(a), "rows": rows}, indent=2, default=str))
    (out_dir / "summary.md").write_text(summary_markdown(rows, a))
    print((out_dir / "summary.md").read_text())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
