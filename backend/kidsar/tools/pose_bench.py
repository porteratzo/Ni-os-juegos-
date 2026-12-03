"""Pose model benchmark for the NUC: CPU vs GPU vs NPU, several models and precisions.

Built for the Lunar Lake NUC (Core Ultra 200V: P/E-core CPU, Arc 140V iGPU, NPU 4), but runs on
any machine with OpenVINO; devices that are not present are skipped and listed as such.

    pip install -e '.[bench]'                       # openvino + ultralytics (export) + opencv
    python -m kidsar.tools.pose_bench prepare       # once: export every model to OpenVINO FP16 + INT8
    python -m kidsar.tools.pose_bench run --clip party.mp4

Per setting (model x precision x device), about 32 s with the defaults:
- compile time (first load; the GPU and NPU compile slowly, OpenVINO caches the result)
- `--warmup-seconds` (10) of back-to-back inferences, then a keypoint check against the CPU FP16
  result of the same model on 30 frames (catches an INT8 or NPU build that is fast but wrong)
- `--seconds` (20) of the clip through the game loop: 30 fps camera, model at 15 fps in its own
  thread, tracker + smoothing, the game's own PoseScheduler gliding between results, skeleton
  draw and JPEG encode, paced in real time. Every inference in it is timed (mean/p50/p95/p99, plus
  letterbox and decode/NMS), and it reports the real delay on screen, stalls and dropped model slots.
Defaults: YOLO26 n/s/m x FP16/INT8 x CPU/GPU/NPU = 18 settings, about 10 minutes.

Results go to bench-results/<host>-<time>/ as summary.md, results.json and results.csv.
Input size is fixed (static shapes, the NPU needs them): 384x640 by default, as in the game.
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import platform
import shutil
import socket
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from ..protocol import NUM_KEYPOINTS, Keypoint, Person
from ..tracking.tracker import Tracker
from ..vision.models import MODELS_DIR
from ..vision.yolo_pose import YoloPose, iou

BENCH_DIR = MODELS_DIR / "bench"
RESULTS_DIR = Path(__file__).resolve().parents[3] / "bench-results"
# n = the size the game runs today. s and m: a 15 fps model has ~66 ms per result, so a bigger model
# may fit on the GPU and buy accuracy. COCO pose mAP50-95: 26n 57.2, 26s 63.0, 26m 68.8
# (docs.ultralytics.com/tasks/pose); 11n 50.0, 11s 58.9, 11m 64.9 (Ultralytics YOLO11 release table).
# Default: YOLO26 only (same cost as YOLO11 at each size, +5-7 AP). Add YOLO11 with
# --models yolo11n-pose ... to compare with the model the game ships today.
DEFAULT_MODELS = ["yolo26n-pose", "yolo26s-pose", "yolo26m-pose"]
ALL_MODELS = ["yolo11n-pose", "yolo26n-pose", "yolo11s-pose", "yolo26s-pose", "yolo11m-pose", "yolo26m-pose"]
DEFAULT_PRECISIONS = ["fp16", "int8"]
DEFAULT_DEVICES = ["CPU", "GPU", "NPU"]
FRAME_W, FRAME_H = 1280, 720  # the camera's game stream


# --------------------------------------------------------------------------- stats


def pct(values: list[float], p: float) -> float:
    """Percentile by linear interpolation (numpy's default). NaN for no values."""
    if not values:
        return float("nan")
    return float(np.percentile(np.asarray(values, np.float64), p))


def summarize(values: list[float]) -> dict:
    if not values:
        return {"n": 0, "mean": math.nan, "p50": math.nan, "p95": math.nan, "p99": math.nan, "max": math.nan}
    return {"n": len(values), "mean": statistics.fmean(values), "p50": pct(values, 50),
            "p95": pct(values, 95), "p99": pct(values, 99), "max": max(values)}


# --------------------------------------------------------------------------- model files


def ir_dir(model: str, precision: str, imgsz: tuple[int, int]) -> Path:
    return BENCH_DIR / f"{model}_{precision}_{imgsz[0]}x{imgsz[1]}_openvino"


def onnx_path(model: str, imgsz: tuple[int, int]) -> Path:
    return BENCH_DIR / f"{model}_{imgsz[0]}x{imgsz[1]}.onnx"


def _export(yolo, **kw) -> Path:
    """Ultralytics export across versions: `quantize=16|8` (8.4+) or the older half/int8 flags."""
    q = kw.pop("quantize", None)
    try:
        return Path(yolo.export(**kw, **({"quantize": q} if q else {})))
    except (SyntaxError, TypeError) as e:  # older ultralytics: 'quantize' is not a valid argument
        if q is None or "quantize" not in str(e):
            raise
        legacy = {16: {"half": True}, 8: {"int8": True}}[q]
        return Path(yolo.export(**kw, **legacy))


def prepare(models: list[str], precisions: list[str], imgsz: tuple[int, int], calib_data: str,
            onnx: bool, force: bool) -> None:
    """Download each model's .pt (Ultralytics assets) and export static-shape OpenVINO IR (+ ONNX)."""
    try:
        from ultralytics import YOLO
    except ImportError:
        sys.exit("prepare needs ultralytics: pip install -e '.[bench]'")
    BENCH_DIR.mkdir(parents=True, exist_ok=True)
    work = BENCH_DIR / "_work"
    work.mkdir(exist_ok=True)
    for m in models:
        jobs = [(p, ir_dir(m, p, imgsz)) for p in precisions]
        if onnx:
            jobs.append(("onnx", onnx_path(m, imgsz)))
        todo = [(p, d) for p, d in jobs if force or not d.exists()]
        if not todo:
            print(f"{m}: all exports present")
            continue
        pt = work / f"{m}.pt"
        yolo = YOLO(str(pt) if pt.exists() else f"{m}.pt")  # downloads into the cwd
        if not pt.exists() and Path(f"{m}.pt").exists():
            shutil.move(f"{m}.pt", pt)
            yolo = YOLO(str(pt))
        for prec, dest in todo:
            t0 = time.time()
            kw = dict(imgsz=list(imgsz), dynamic=False, batch=1)  # static shapes: NPU requirement
            if prec == "onnx":
                out = _export(yolo, format="onnx", opset=17, simplify=True, **kw)
            elif prec == "fp16":
                out = _export(yolo, format="openvino", quantize=16, **kw)
            elif prec == "int8":
                # Post-training quantization (NNCF). Calibration images come from `calib_data`;
                # the default coco8-pose has only a few images, so check the kp-diff column, or
                # pass a bigger set (e.g. a dataset yaml of frames from the party room).
                out = _export(yolo, format="openvino", quantize=8, data=calib_data, **kw)
            elif prec == "fp32":
                out = _export(yolo, format="openvino", **kw)
            else:
                sys.exit(f"unknown precision {prec}")
            if dest.exists():
                shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
            shutil.move(str(out), dest)
            print(f"{m} {prec}: {dest.name} ({time.time() - t0:.0f} s)")


# --------------------------------------------------------------------------- runners


class Runner:
    """One compiled model on one device. `infer(blob)` returns the raw (1, 56, N) output."""

    name: str
    compile_s: float

    def infer(self, blob: np.ndarray) -> np.ndarray:  # pragma: no cover - interface
        raise NotImplementedError


class OpenVinoRunner(Runner):
    def __init__(self, core, xml: Path, device: str, cache_dir: Optional[Path], hint: str = "LATENCY"):
        config = {"PERFORMANCE_HINT": hint}
        if cache_dir is not None:
            config["CACHE_DIR"] = str(cache_dir)
        t0 = time.perf_counter()
        self.compiled = core.compile_model(str(xml), device, config)
        self.compile_s = time.perf_counter() - t0
        self.request = self.compiled.create_infer_request()
        self.name = f"openvino:{device}"
        shape = list(self.compiled.input(0).get_shape())
        self.in_h, self.in_w = int(shape[2]), int(shape[3])

    def infer(self, blob: np.ndarray) -> np.ndarray:
        self.request.infer({0: blob})
        return self.request.get_output_tensor(0).data


class OrtRunner(Runner):
    """What the game uses today: onnxruntime + OpenVINO execution provider, with device_type set."""

    def __init__(self, onnx: Path, device: str, cache_dir: Optional[Path]):
        import onnxruntime as ort

        opts = {"device_type": device}
        if device != "CPU":
            opts["precision"] = "FP16"
        if cache_dir is not None:
            opts["cache_dir"] = str(cache_dir)
        t0 = time.perf_counter()
        self.session = ort.InferenceSession(str(onnx), providers=["OpenVINOExecutionProvider"],
                                            provider_options=[opts])
        self.compile_s = time.perf_counter() - t0
        if "OpenVINOExecutionProvider" not in self.session.get_providers():
            raise RuntimeError("onnxruntime fell back off OpenVINO (is onnxruntime-openvino installed?)")
        self.input_name = self.session.get_inputs()[0].name
        _, _, self.in_h, self.in_w = (int(d) for d in self.session.get_inputs()[0].shape)
        self.name = f"ort-openvino:{device}"

    def infer(self, blob: np.ndarray) -> np.ndarray:
        return self.session.run(None, {self.input_name: blob})[0]


def make_decoder(in_h: int, in_w: int) -> YoloPose:
    """YoloPose's letterbox + decode without an onnxruntime session (same code the game runs)."""
    dec = object.__new__(YoloPose)
    dec.in_h, dec.in_w = in_h, in_w
    dec.score_threshold, dec.iou_threshold, dec.max_people = 0.35, 0.5, 6
    return dec


def estimate(runner: Runner, dec: YoloPose, image: np.ndarray, times: Optional[dict] = None) -> list[Person]:
    t0 = time.perf_counter()
    blob, scale, px, py = dec._letterbox(image)
    t1 = time.perf_counter()
    out = runner.infer(blob)
    t2 = time.perf_counter()
    if out.ndim != 3 or out.shape[1] != 5 + 3 * NUM_KEYPOINTS:
        raise ValueError(f"unexpected output {out.shape}; need (1, 56, N) (export without nms/end2end)")
    people = dec._decode(np.asarray(out)[0].T, image.shape[1], image.shape[0], scale, px, py)
    t3 = time.perf_counter()
    if times is not None:
        times["pre"].append((t1 - t0) * 1000)
        times["infer"].append((t2 - t1) * 1000)
        times["post"].append((t3 - t2) * 1000)
    return people


def keypoint_diff_px(ref: list[Person], got: list[Person], w: int = FRAME_W, h: int = FRAME_H,
                     conf: float = 0.5) -> float:
    """Mean distance (px) between matched people's confident keypoints. NaN if nothing to compare."""
    if not ref or not got:
        return math.nan
    rb = np.array([p.bbox for p in ref]); gb = np.array([p.bbox for p in got])
    used: set[int] = set()
    dists: list[float] = []
    for i, r in enumerate(ref):
        ious = iou(rb[i], gb)
        for j in np.argsort(-ious):
            if int(j) in used or ious[j] < 0.3:
                continue
            used.add(int(j))
            for a, b in zip(r.keypoints, got[int(j)].keypoints):
                if a.c >= conf:
                    dists.append(math.hypot((a.x - b.x) * w, (a.y - b.y) * h))
            break
    return statistics.fmean(dists) if dists else math.nan


# --------------------------------------------------------------------------- game loop pieces


@dataclass
class E2EResult:
    mode: str  # threaded (what the game does at a lower model rate) | inline
    camera_fps: float
    model_fps: float
    seconds: float
    glide_delay_ms: float = 0.0  # planned delay: video + costumes shown this far behind live
    frames: int = 0
    published: int = 0
    late_frames: int = 0  # camera frames picked up over half a frame late (the loop is falling behind)
    model_runs: int = 0
    dropped_model_slots: int = 0  # model slots skipped because the model was still busy
    stalled_frames: int = 0  # published more than one camera frame later than planned (a visible hitch)
    achieved_fps: float = 0.0
    busy_pct: float = 0.0  # loop work time / wall time (the model thread not included when threaded)
    stages: dict = field(default_factory=dict)  # stage -> summary, ms
    model_frame_total: dict = field(default_factory=dict)  # loop time of iterations that ran the model inline
    other_frame_total: dict = field(default_factory=dict)
    shown_delay: dict = field(default_factory=dict)  # frame arrival -> published, ms
    result_age: dict = field(default_factory=dict)  # frame arrival -> tracked result ready, ms


def run_e2e(infer_people: Callable[[np.ndarray], list[Person]], jpegs: list[bytes], seconds: float,
            camera_fps: float = 30.0, model_fps: float = 15.0, draw: bool = True, encode: bool = True,
            mode: str = "threaded", glide_delay_s: Optional[float] = None) -> E2EResult:
    """The game loop, driven by the game's own PoseScheduler (kidsar/timing.py), paced in real time.

    Per camera frame (arriving every 1/camera_fps): capture (JPEG decode, as frames come from
    Redis) -> scheduler.add; on model slots the model + tracker run, then scheduler.resolve ->
    every frame the scheduler releases is drawn (skeletons, a server-side stand-in for the
    browser's costumes) and JPEG-encoded.

    mode "threaded" mirrors kidsar/pipeline.py at a lower model rate: the model runs in its own
    thread and a slot is skipped if it is still busy. Mode "inline" runs the model inside the
    loop (simpler; a model frame then has to fit one camera slot).
    A frame published more than one camera frame later than the planned glide delay is "stalled":
    the video and costumes visibly hitch while the glide waits for a model result.
    """
    import threading

    import cv2
    from PIL import Image

    from ..timing import PoseScheduler
    from .pose_eval import draw as draw_people

    period = 1.0 / camera_fps
    sched = PoseScheduler(model_fps, interpolate=True, delay_s=glide_delay_s)
    tracker = Tracker()
    res = E2EResult(mode, camera_fps, model_fps, seconds, glide_delay_ms=sched.delay_s * 1000)
    names = ("capture", "pose", "track", "draw", "encode")
    st: dict[str, list[float]] = {k: [] for k in names}
    model_tot: list[float] = []
    other_tot: list[float] = []
    shown: list[float] = []
    ages: list[float] = []
    lock = threading.Lock()
    job: list = []  # single slot: (entry, image, t_arrival)
    wake, stop = threading.Event(), threading.Event()
    slots_seen: set[int] = set()

    def model_step(entry, img: np.ndarray, t: float) -> None:
        a = time.perf_counter()
        people = infer_people(img)
        b = time.perf_counter()
        tracked = tracker.update(people, t)
        c = time.perf_counter()
        with lock:
            sched.resolve(entry, tracked)
            st["pose"].append((b - a) * 1000)
            st["track"].append((c - b) * 1000)
            ages.append((time.monotonic() - t) * 1000)
            res.model_runs += 1

    def worker() -> None:
        while not stop.is_set():
            if not wake.wait(0.05):
                continue
            wake.clear()
            if job:
                model_step(*job[0])
                job.clear()

    def publish_due(now: float) -> None:
        with lock:
            ready = sched.due(now)
        for (img, t_arr), _people in ready:
            a = time.perf_counter()
            canvas = draw_people(img, _people) if draw else img
            b = time.perf_counter()
            if encode:
                Image.fromarray(canvas).save(io.BytesIO(), format="JPEG", quality=80)
            c = time.perf_counter()
            st["draw"].append((b - a) * 1000)
            st["encode"].append((c - b) * 1000)
            d = (time.monotonic() - t_arr) * 1000
            shown.append(d)
            if d > (sched.delay_s + period) * 1000 + 1.0:
                res.stalled_frames += 1
            res.published += 1

    th = None
    if mode == "threaded":
        th = threading.Thread(target=worker, name="pose-bench-model", daemon=True)
        th.start()
    n = int(seconds * camera_fps)
    work = 0.0
    wall0 = time.perf_counter()
    for i in range(n):
        # Wait for this frame's arrival, releasing due frames meanwhile (as the game loop does).
        arrival = wall0 + i * period
        while (left := arrival - time.perf_counter()) > 0:
            time.sleep(min(left, 0.002))
            a = time.perf_counter()
            publish_due(time.monotonic())
            work += time.perf_counter() - a
        if time.perf_counter() - arrival > period / 2:
            res.late_frames += 1  # picked up half a frame or more late: the loop is falling behind
        t0 = time.perf_counter()
        now = time.monotonic()
        img = cv2.cvtColor(cv2.imdecode(np.frombuffer(jpegs[i % len(jpegs)], np.uint8), cv2.IMREAD_COLOR),
                           cv2.COLOR_BGR2RGB)
        t1 = time.perf_counter()
        slots_seen.add(int(now * model_fps))
        ran_inline = False
        if mode == "inline":
            with lock:
                run = sched.should_run_pose(now)
                entry = sched.add((img, now), now, pending=run)
            if run:
                model_step(entry, img, now)
                ran_inline = True
        else:
            with lock:
                run = not job and sched.should_run_pose(now)  # same rule as kidsar/pipeline.py
                entry = sched.add((img, now), now, pending=run)
            if run:
                job.append((entry, img, now))
                wake.set()
        t2 = time.perf_counter()
        publish_due(time.monotonic())
        t3 = time.perf_counter()
        st["capture"].append((t1 - t0) * 1000)
        (model_tot if ran_inline else other_tot).append((t3 - t0) * 1000)
        work += t3 - t0
    end = time.perf_counter() + sched.delay_s + 0.5  # drain what is still queued
    while time.perf_counter() < end:
        publish_due(time.monotonic())
        time.sleep(0.002)
    wall = time.perf_counter() - wall0
    stop.set()
    if th is not None:
        th.join(timeout=2.0)
    res.frames = n
    res.dropped_model_slots = max(0, len(slots_seen) - res.model_runs)
    res.achieved_fps = res.published / wall if wall else 0.0
    res.busy_pct = 100.0 * work / (n * period) if n else 0.0
    res.stages = {k: summarize(v) for k, v in st.items()}
    res.model_frame_total = summarize(model_tot)
    res.other_frame_total = summarize(other_tot)
    res.shown_delay = summarize(shown)
    res.result_age = summarize(ages)
    return res


# --------------------------------------------------------------------------- inputs


def load_clip(clip: Optional[str], start_s: float, seconds: float, fps: float) -> list[bytes]:
    """`seconds` of the clip from `start_s`, as 1280x720 JPEGs at the camera rate (what Redis
    delivers). Without a clip: Ultralytics' bus.jpg sample (has people), repeated."""
    import cv2

    if clip:
        cap = cv2.VideoCapture(clip)
        src_fps = cap.get(cv2.CAP_PROP_FPS) or fps
        cap.set(cv2.CAP_PROP_POS_MSEC, start_s * 1000)
        raw: list[np.ndarray] = []
        while len(raw) < seconds * src_fps:
            ok, bgr = cap.read()
            if not ok:
                break
            raw.append(bgr)
        cap.release()
        if not raw:
            sys.exit(f"could not read frames from {clip} at {start_s:g} s")
        if len(raw) < seconds * src_fps:
            print(f"warning: clip has only {len(raw) / src_fps:.1f} s after {start_s:g} s; it will loop")
        # Resample to the camera rate by time (a 25 or 60 fps clip still plays at real speed).
        picked = [raw[int(i / fps * src_fps) % len(raw)] for i in range(int(seconds * fps))]
        return [_jpeg(_fit(cv2.cvtColor(b, cv2.COLOR_BGR2RGB))) for b in picked]
    try:
        from ultralytics.utils import ASSETS

        bgr = cv2.imread(str(ASSETS / "bus.jpg"))
    except ImportError:
        bgr = None
    if bgr is None:
        print("warning: no --clip and no sample image; using noise (decode/NMS cost understated)")
        return [_jpeg(np.random.default_rng(0).integers(0, 255, (FRAME_H, FRAME_W, 3), np.uint8))]
    return [_jpeg(_fit(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))]


def decode_some(jpegs: list[bytes], count: int) -> list[np.ndarray]:
    """Up to `count` frames spread evenly through the clip, decoded to RGB."""
    import cv2

    idx = sorted({int(i * len(jpegs) / count) for i in range(count)}) if len(jpegs) > count else range(len(jpegs))
    return [cv2.cvtColor(cv2.imdecode(np.frombuffer(jpegs[i], np.uint8), cv2.IMREAD_COLOR), cv2.COLOR_BGR2RGB)
            for i in idx]


def _jpeg(rgb: np.ndarray, quality: int = 80) -> bytes:
    import cv2

    return cv2.imencode(".jpg", cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()


def _fit(rgb: np.ndarray) -> np.ndarray:
    """Letterbox any frame into 1280x720 (the camera's game stream size)."""
    import cv2

    h, w = rgb.shape[:2]
    s = min(FRAME_W / w, FRAME_H / h)
    nw, nh = int(round(w * s)), int(round(h * s))
    out = np.zeros((FRAME_H, FRAME_W, 3), np.uint8)
    x, y = (FRAME_W - nw) // 2, (FRAME_H - nh) // 2
    out[y:y + nh, x:x + nw] = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_AREA)
    return out


def to_jpegs(frames: list[np.ndarray], quality: int = 80) -> list[bytes]:
    return [_jpeg(f, quality) for f in frames]


# --------------------------------------------------------------------------- run


@dataclass
class Row:
    model: str
    precision: str
    device: str
    runtime: str
    status: str = "ok"
    device_name: str = ""
    compile_s: float = math.nan
    infer: dict = field(default_factory=dict)
    pre: dict = field(default_factory=dict)
    post: dict = field(default_factory=dict)
    total: dict = field(default_factory=dict)
    people: float = math.nan
    kp_diff_px: float = math.nan
    e2e: Optional[dict] = None  # mode -> E2EResult as a dict


def system_info(core) -> dict:
    info = {"host": socket.gethostname(), "platform": platform.platform(), "python": platform.python_version(),
            "cpu": platform.processor() or platform.machine(), "time": datetime.now().isoformat(timespec="seconds")}
    if core is not None:
        import openvino as ov

        info["openvino"] = ov.get_version()
        info["devices"] = {}
        for d in core.available_devices:
            try:
                info["devices"][d] = core.get_property(d, "FULL_DEVICE_NAME")
            except Exception:  # noqa: BLE001 - informative only
                info["devices"][d] = "?"
    try:
        import onnxruntime as ort

        info["onnxruntime"] = f"{ort.__version__} {ort.get_available_providers()}"
    except ImportError:
        pass
    return info


def run(a: argparse.Namespace) -> int:
    import openvino as ov

    core = ov.Core()
    info = system_info(core)
    print(json.dumps(info, indent=2))
    available = set(core.available_devices)
    imgsz = tuple(a.imgsz)
    jpegs = load_clip(a.clip, a.start, a.seconds, a.camera_fps)
    check_frames = decode_some(jpegs, 30)
    settings = len(a.models) * (len(a.precisions) * len(a.devices) * ("openvino" in a.runtimes)
                                + len(a.devices) * ("ort" in a.runtimes))
    est = settings * (a.warmup_seconds + a.seconds * len(a.e2e_modes) + 2)
    print(f"{settings} settings, about {est / 60:.0f} min if every device is present ({a.warmup_seconds:g} s warmup + "
          f"{a.seconds:g} s x {len(a.e2e_modes)} mode(s) per setting, plus compile)")
    cache = None if a.no_cache else BENCH_DIR / "_cache"
    if cache:
        cache.mkdir(parents=True, exist_ok=True)
    out_dir = Path(a.out) if a.out else RESULTS_DIR / f"{info['host']}-{datetime.now():%Y%m%d-%H%M%S}"
    out_dir.mkdir(parents=True, exist_ok=True)

    rows: list[Row] = []
    for model in a.models:
        reference: Optional[list[list[Person]]] = None
        for runtime in a.runtimes:
            precisions = a.precisions if runtime == "openvino" else ["fp32"]
            for prec in precisions:
                for dev in a.devices:
                    row = Row(model, prec, dev, runtime)
                    rows.append(row)
                    label = f"{model:14s} {prec:5s} {dev:4s} {runtime}"
                    if not any(d == dev or d.startswith(dev + ".") for d in available):
                        row.status = "no device"
                        print(f"{label}: skipped, {dev} not available ({sorted(available)})")
                        continue
                    path = ir_dir(model, prec, imgsz) / f"{model}.xml" if runtime == "openvino" else onnx_path(model, imgsz)
                    if runtime == "openvino" and not path.exists():
                        xmls = list(path.parent.glob("*.xml"))
                        path = xmls[0] if xmls else path
                    if not path.exists():
                        row.status = "missing (run prepare)"
                        print(f"{label}: {path} missing, run `prepare` first")
                        continue
                    row.device_name = info.get("devices", {}).get(dev, "")
                    try:
                        runner: Runner = (OpenVinoRunner(core, path, dev, cache, a.hint) if runtime == "openvino"
                                          else OrtRunner(path, dev, cache))
                        dec = make_decoder(runner.in_h, runner.in_w)
                        row.compile_s = runner.compile_s
                        # Warmup: back-to-back inferences on the clip for --warmup-seconds (clocks and
                        # caches settle; a hot GPU/NPU is what the party gets).
                        t_end = time.perf_counter() + a.warmup_seconds
                        i = 0
                        while time.perf_counter() < t_end:
                            estimate(runner, dec, check_frames[i % len(check_frames)])
                            i += 1
                        # Accuracy check against CPU FP16 on a few frames (well under a second).
                        outs = [estimate(runner, dec, f) for f in check_frames]
                        row.people = statistics.fmean(len(o) for o in outs)
                        if reference is None and dev == "CPU":
                            reference = outs
                        if reference is not None:
                            diffs = [keypoint_diff_px(r, g) for r, g in zip(reference, outs)]
                            diffs = [d for d in diffs if not math.isnan(d)]
                            row.kp_diff_px = statistics.fmean(diffs) if diffs else math.nan
                        # Measured: --seconds of the clip through the game loop; every inference in
                        # it is timed, so latency is measured under the real load.
                        row.e2e = {}
                        for k, mode in enumerate(a.e2e_modes):
                            times: dict[str, list[float]] = {"pre": [], "infer": [], "post": []}
                            e = run_e2e(lambda img: estimate(runner, dec, img, times), jpegs, a.seconds,
                                        a.camera_fps, a.model_fps, draw=not a.no_draw, encode=not a.no_encode,
                                        mode=mode, glide_delay_s=None if a.glide_delay_ms is None
                                        else a.glide_delay_ms / 1000)
                            row.e2e[mode] = asdict(e)
                            if k == 0:  # latency columns come from the first (default: threaded) mode
                                row.infer, row.pre, row.post = (summarize(times[x]) for x in ("infer", "pre", "post"))
                                row.total = summarize([p + q + r for p, q, r in
                                                       zip(times["pre"], times["infer"], times["post"])])
                                print(f"{label}: compile {row.compile_s:5.1f} s  infer p50 {row.infer['p50']:6.1f} "
                                      f"p95 {row.infer['p95']:6.1f} p99 {row.infer['p99']:6.1f} ms (n={row.infer['n']})  "
                                      f"total p50 {row.total['p50']:6.1f} ms  people {row.people:.1f}  "
                                      f"kp diff {row.kp_diff_px:.1f} px")
                            print(f"{'':{len(label)}}  {mode:8s}: shown delay p50/p95 "
                                  f"{e.shown_delay['p50']:.0f}/{e.shown_delay['p95']:.0f} ms (plan "
                                  f"{e.glide_delay_ms:.0f}), stalled {e.stalled_frames}/{e.published}, "
                                  f"loop late {e.late_frames}, dropped slots {e.dropped_model_slots}, "
                                  f"result age p95 {e.result_age['p95']:.1f} ms")
                        del runner
                    except Exception as ex:  # noqa: BLE001 - one bad config must not stop the matrix
                        row.status = f"error: {type(ex).__name__}: {str(ex).splitlines()[0][:160]}"
                        print(f"{label}: {row.status}")
    write_results(out_dir, info, rows, a)
    print(f"\nresults: {out_dir}/summary.md")
    print((out_dir / "summary.md").read_text())
    return 0


def _f(v: float, nd: int = 1) -> str:
    return "–" if v is None or (isinstance(v, float) and math.isnan(v)) else f"{v:.{nd}f}"


def summary_markdown(info: dict, rows: list[Row], a: argparse.Namespace) -> str:
    budget_model = 1000.0 / a.model_fps
    budget_cam = 1000.0 / a.camera_fps
    lines = [f"# Pose benchmark, {info.get('host', '?')}, {info.get('time', '')}", ""]
    lines.append(f"- OpenVINO {info.get('openvino', '?')}; devices: "
                 + ", ".join(f"{k} = {v}" for k, v in info.get("devices", {}).items()))
    if "onnxruntime" in info:
        lines.append(f"- onnxruntime {info['onnxruntime']}")
    lines.append(f"- input {a.imgsz[0]}x{a.imgsz[1]} (static), frames from {a.clip or 'bus.jpg sample'}, "
                 f"{a.warmup_seconds:g} s warmup + {a.seconds:g} s measured per setting, hint {a.hint}")
    lines.append(f"- total = letterbox + inference + decode/NMS. Budgets: {budget_model:.1f} ms per model "
                 f"result at {a.model_fps:g} fps, {budget_cam:.1f} ms per camera frame at {a.camera_fps:g} fps.")
    lines.append("- kp diff = mean keypoint distance from the CPU FP16 result of the same model, px at 1280x720.")
    lines += ["", "## Model latency (ms)", "",
              "| model | prec | device | runtime | compile s | infer mean | p50 | p95 | p99 | total p50 | total p95 "
              f"| max model fps | people | kp diff px | fits {a.model_fps:g} fps |",
              "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in rows:
        if r.status != "ok":
            lines.append(f"| {r.model} | {r.precision} | {r.device} | {r.runtime} | {r.status} |" + " |" * 10)
            continue
        fits = "yes" if r.total["p95"] <= budget_model else "no"
        lines.append(
            f"| {r.model} | {r.precision} | {r.device} | {r.runtime} | {_f(r.compile_s)} | {_f(r.infer['mean'])} "
            f"| {_f(r.infer['p50'])} | {_f(r.infer['p95'])} | {_f(r.infer['p99'])} | {_f(r.total['p50'])} "
            f"| {_f(r.total['p95'])} | {_f(1000 / r.total['mean'], 0)} | {_f(r.people)} | {_f(r.kp_diff_px)} | {fits} |")
    e2e_rows = [r for r in rows if r.e2e]
    if e2e_rows:
        lines += ["", f"## End-to-end game loop: camera {a.camera_fps:g} fps, model {a.model_fps:g} fps + gliding", "",
                  "Drives the game's own PoseScheduler (kidsar/timing.py) in real time. Per camera frame: capture "
                  "(JPEG decode), scheduler; on model slots pose + tracker; every released frame is drawn and "
                  "encoded. **threaded** = model in its own thread, as kidsar/pipeline.py does; **inline** = "
                  "model inside the loop.", "",
                  "- plan ms: glide delay (video + costumes shown this far behind live). shown p50/p95: what it "
                  "really was, frame arrival -> published.",
                  "- stalled: frames published more than one camera frame later than planned (visible hitch: "
                  "the glide waited for a slow model result). Want 0.",
                  f"- loop late: camera frames picked up over {budget_cam / 2:.0f} ms after they arrived (loop falling behind). dropped slots: model "
                  f"slots skipped because the model was busy (model can't keep {a.model_fps:g} fps).",
                  "- result age: frame arrival -> tracked result ready.",
                  "- draw + encode are a server-side stand-in (in the game the browser draws costumes and the "
                  "camera JPEG passes through), so real frames cost less than shown.", "",
                  "| model | prec | device | runtime | mode | plan ms | shown p50 | shown p95 | stalled "
                  "| result age p95 | dropped slots | loop late | inline model frame p95 | capture p50 | pose p50 "
                  "| track p50 | draw p50 | encode p50 | loop busy % |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in e2e_rows:
            for mode, e in r.e2e.items():
                s = e["stages"]
                n = max(1, e["published"])
                lines.append(
                    f"| {r.model} | {r.precision} | {r.device} | {r.runtime} | {mode} | {_f(e['glide_delay_ms'], 0)} "
                    f"| {_f(e['shown_delay']['p50'], 0)} | {_f(e['shown_delay']['p95'], 0)} "
                    f"| {e['stalled_frames']} ({100 * e['stalled_frames'] / n:.0f}%) "
                    f"| {_f(e['result_age']['p95'])} | {e['dropped_model_slots']} "
                    f"| {e['late_frames']} ({100 * e['late_frames'] / max(1, e['frames']):.0f}%) "
                    f"| {_f(e['model_frame_total']['p95'])} | {_f(s['capture']['p50'])} | {_f(s['pose']['p50'])} "
                    f"| {_f(s['track']['p50'], 2)} | {_f(s['draw']['p50'])} | {_f(s['encode']['p50'])} "
                    f"| {_f(e['busy_pct'], 0)} |")
    return "\n".join(lines) + "\n"


def write_results(out_dir: Path, info: dict, rows: list[Row], a: argparse.Namespace) -> None:
    (out_dir / "results.json").write_text(json.dumps({"system": info, "args": vars(a), "rows": [asdict(r) for r in rows]},
                                                     indent=2, default=str))
    with open(out_dir / "results.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["model", "precision", "device", "runtime", "status", "compile_s", "infer_mean", "infer_p50",
                    "infer_p95", "infer_p99", "total_p50", "total_p95", "people", "kp_diff_px",
                    "e2e_mode", "e2e_plan_delay_ms", "e2e_shown_delay_p50", "e2e_shown_delay_p95", "e2e_stalled",
                    "e2e_published", "e2e_result_age_p95", "e2e_dropped_model_slots", "e2e_loop_late", "e2e_frames"])
        for r in rows:
            g = lambda d, k: d.get(k, math.nan) if d else math.nan  # noqa: E731
            base = [r.model, r.precision, r.device, r.runtime, r.status, r.compile_s, g(r.infer, "mean"),
                    g(r.infer, "p50"), g(r.infer, "p95"), g(r.infer, "p99"), g(r.total, "p50"), g(r.total, "p95"),
                    r.people, r.kp_diff_px]
            if not r.e2e:
                w.writerow(base + [""] * 10)
            for mode, e in (r.e2e or {}).items():
                w.writerow(base + [mode, e["glide_delay_ms"], g(e["shown_delay"], "p50"), g(e["shown_delay"], "p95"),
                                   e["stalled_frames"], e["published"], g(e["result_age"], "p95"),
                                   e["dropped_model_slots"], e["late_frames"], e["frames"]])
    (out_dir / "summary.md").write_text(summary_markdown(info, rows, a))


# --------------------------------------------------------------------------- cli


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--models", nargs="+", default=DEFAULT_MODELS)
        p.add_argument("--precisions", nargs="+", default=DEFAULT_PRECISIONS, choices=["fp32", "fp16", "int8"])
        p.add_argument("--imgsz", type=int, nargs=2, default=(384, 640), metavar=("H", "W"))

    p = sub.add_parser("prepare", help="download + export the models (needs ultralytics)")
    common(p)
    p.add_argument("--calib-data", default="coco8-pose.yaml", help="INT8 calibration dataset yaml")
    p.add_argument("--no-onnx", action="store_true", help="skip the ONNX export (used by --runtimes ort)")
    p.add_argument("--force", action="store_true")

    r = sub.add_parser("run", help="benchmark every model x precision x device")
    common(r)
    r.add_argument("--devices", nargs="+", default=DEFAULT_DEVICES, help="OpenVINO device names")
    r.add_argument("--runtimes", nargs="+", default=["openvino"], choices=["openvino", "ort"],
                   help="openvino = native API; ort = onnxruntime OpenVINO EP, what the game uses today")
    r.add_argument("--clip", help="video to take frames from (default: Ultralytics bus.jpg sample)")
    r.add_argument("--start", type=float, default=0.0, help="where in the clip the measured part starts (s)")
    r.add_argument("--warmup-seconds", type=float, default=10.0, help="per setting, before measuring")
    r.add_argument("--seconds", type=float, default=20.0, help="per setting: clip length run through the game loop")
    r.add_argument("--hint", default="LATENCY", choices=["LATENCY", "THROUGHPUT"])
    r.add_argument("--no-cache", action="store_true", help="no OpenVINO model cache (measure cold compile)")
    r.add_argument("--camera-fps", type=float, default=30.0)
    r.add_argument("--model-fps", type=float, default=15.0)
    r.add_argument("--e2e-modes", nargs="+", default=["threaded"], choices=["threaded", "inline"],
                   help="threaded = how the game runs; add inline to compare (doubles the measuring time)")
    r.add_argument("--glide-delay-ms", type=float, default=None,
                   help="glide delay behind live (default: the game's, one model interval = 67 ms at 15 fps)")
    r.add_argument("--no-draw", action="store_true")
    r.add_argument("--no-encode", action="store_true")
    r.add_argument("--out", help="results folder (default bench-results/<host>-<time>)")

    a = ap.parse_args(argv)
    if a.cmd == "prepare":
        prepare(a.models, a.precisions, tuple(a.imgsz), a.calib_data, not a.no_onnx, a.force)
        return 0
    return run(a)


if __name__ == "__main__":
    raise SystemExit(main())
