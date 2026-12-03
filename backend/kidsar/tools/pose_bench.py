"""Pose model benchmark for the NUC: CPU vs GPU vs NPU, several models and precisions.

Built for the Lunar Lake NUC (Core Ultra 200V: P/E-core CPU, Arc 140V iGPU, NPU 4), but runs on
any machine with OpenVINO; devices that are not present are skipped and listed as such.

    pip install -e '.[bench]'                       # openvino + ultralytics (export) + opencv
    python -m kidsar.tools.pose_bench prepare       # once: export every model to OpenVINO FP16 + INT8
    python -m kidsar.tools.pose_bench run --clip party.mp4

What `run` measures, per model x precision x device:
- compile time (first load; the NPU and GPU compile slowly, OpenVINO caches the result)
- inference latency after warmup: mean / p50 / p95 / p99, plus pre (letterbox) and post (decode, NMS)
- people found and keypoint difference against the CPU FP16 result of the same model, in pixels of
  a 1280x720 frame (catches an INT8 or NPU build that is fast but wrong)
- end-to-end game loop (`--e2e-seconds`, default 8): a 30 fps camera, the model on every 2nd frame
  (15 fps), tracker + One-Euro smoothing, gliding between the last two results, skeleton draw and
  JPEG encode, paced in real time. Reports per-frame cost and late frames against 33.3 ms.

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
# n = what the game runs today. s and m: a 15 fps model has ~66 ms per result, so a bigger model
# may fit on the GPU and buy accuracy. COCO pose mAP50-95: 26n 57.2, 26s 63.0, 26m 68.8
# (docs.ultralytics.com/tasks/pose); 11n 50.0, 11s 58.9, 11m 64.9 (Ultralytics YOLO11 release table).
DEFAULT_MODELS = ["yolo11n-pose", "yolo26n-pose", "yolo11s-pose", "yolo26s-pose", "yolo11m-pose", "yolo26m-pose"]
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


class Glide:
    """Show the tracked people `delay` seconds in the past, interpolated between model results.

    This is the "15 fps model + gliding" setting: the model runs at 15 fps; every camera frame is
    drawn one model step late so a costume can glide from the previous result to the next one.
    A person missing from either neighbouring result is shown as-is from the one that has them.
    """

    def __init__(self, delay: float):
        self.delay = delay
        self.snaps: list[tuple[float, dict[int, Person]]] = []

    def push(self, t: float, people: list[Person]) -> None:
        self.snaps.append((t, {p.id: p for p in people}))
        cutoff = t - 2 * self.delay - 1.0
        while len(self.snaps) > 2 and self.snaps[1][0] < cutoff:
            self.snaps.pop(0)

    def at(self, t_now: float) -> list[Person]:
        t = t_now - self.delay
        if not self.snaps:
            return []
        if t <= self.snaps[0][0]:
            return list(self.snaps[0][1].values())
        for (ta, a), (tb, b) in zip(self.snaps, self.snaps[1:]):
            if ta <= t <= tb:
                f = 0.0 if tb == ta else (t - ta) / (tb - ta)
                out = []
                for pid in sorted(set(a) | set(b)):
                    if pid in a and pid in b:
                        out.append(_lerp_person(a[pid], b[pid], f))
                    else:
                        out.append(a.get(pid) or b[pid])
                return out
        return list(self.snaps[-1][1].values())


def _lerp_person(a: Person, b: Person, f: float) -> Person:
    kps = [Keypoint(ka.x + (kb.x - ka.x) * f, ka.y + (kb.y - ka.y) * f, kb.c if f >= 0.5 else ka.c)
           for ka, kb in zip(a.keypoints, b.keypoints)]
    box = tuple(x + (y - x) * f for x, y in zip(a.bbox, b.bbox))
    return Person(id=b.id, score=b.score, bbox=box, keypoints=kps)  # type: ignore[arg-type]


@dataclass
class E2EResult:
    mode: str  # inline | threaded
    camera_fps: float
    model_fps: float
    seconds: float
    glide_delay_ms: float = 0.0  # how far behind live the costumes (and video) are shown
    frames: int = 0
    late_frames: int = 0  # loop frames that missed their camera slot
    starved_frames: int = 0  # threaded: frames shown while the result to glide toward wasn't ready
    dropped_model_frames: int = 0  # threaded: model frames skipped because the model was still busy
    achieved_fps: float = 0.0
    busy_pct: float = 0.0  # loop work time / wall time (the model thread not included when threaded)
    stages: dict = field(default_factory=dict)  # stage -> summary
    model_frame_total: dict = field(default_factory=dict)  # loop time of frames that ran the model
    other_frame_total: dict = field(default_factory=dict)
    result_age: dict = field(default_factory=dict)  # threaded: frame read -> tracked result ready, ms


def run_e2e(infer_people: Callable[[np.ndarray], list[Person]], jpegs: list[bytes], seconds: float,
            camera_fps: float = 30.0, model_fps: float = 15.0, draw: bool = True, encode: bool = True,
            realtime: bool = True, mode: str = "threaded",
            glide_delay_s: Optional[float] = None) -> E2EResult:
    """Simulated game loop at `camera_fps` with the model at `model_fps` and gliding.

    Per camera frame: capture (JPEG decode, as frames arrive from Redis) -> on model frames:
    pose + tracker -> glide (one model step behind) -> draw skeletons (server-side stand-in for
    the browser's costume draw) -> JPEG encode.

    mode "inline": the model runs inside the loop, so a model frame pays for it (simplest code;
    fits only if a model frame stays under one camera slot). mode "threaded": the model runs in
    its own thread on every model frame while the loop keeps 30 fps; it fits if the model keeps
    up (no dropped model frames) and its results arrive before the glide needs them (no starved
    frames). Paced in real time; a late frame resyncs the clock (no catch-up burst).
    """
    import threading

    import cv2
    from PIL import Image

    from .pose_eval import draw as draw_people

    stride = max(1, round(camera_fps / model_fps))
    period = 1.0 / camera_fps
    step = stride * period
    # Inline, results are always ready, so one model step of delay is enough. Threaded, the model
    # result also needs time to arrive, so by default show one more camera frame of delay.
    delay = glide_delay_s if glide_delay_s is not None else (step if mode == "inline" else step + period)
    tracker, glide = Tracker(), Glide(delay=delay)
    res = E2EResult(mode, camera_fps, camera_fps / stride, seconds, glide_delay_ms=delay * 1000)
    names = ("capture", "pose", "track", "glide", "draw", "encode")
    st: dict[str, list[float]] = {k: [] for k in names}
    model_tot: list[float] = []
    other_tot: list[float] = []
    ages: list[float] = []
    lock = threading.Lock()
    job: list = []  # threaded: [(t_cam, image, t_read)] single slot
    wake, idle, stop = threading.Event(), threading.Event(), threading.Event()
    idle.set()
    latest_t = [-1.0]

    def model_step(t_cam: float, img: np.ndarray) -> None:
        a = time.perf_counter()
        people = infer_people(img)
        b = time.perf_counter()
        tracked = tracker.update(people, t_cam)
        c = time.perf_counter()
        with lock:
            glide.push(t_cam, tracked)
            latest_t[0] = t_cam
            st["pose"].append((b - a) * 1000)
            st["track"].append((c - b) * 1000)

    def worker() -> None:
        while not stop.is_set():
            if not wake.wait(0.05):
                continue
            wake.clear()
            t_cam, img, t_read = job.pop()
            model_step(t_cam, img)
            ages.append((time.perf_counter() - t_read) * 1000)
            idle.set()

    th = None
    if mode == "threaded":
        th = threading.Thread(target=worker, name="pose-bench-model", daemon=True)
        th.start()
    n = int(seconds * camera_fps)
    work = 0.0
    wall0 = time.perf_counter()
    deadline = wall0
    for i in range(n):
        t_cam = i * period
        t0 = time.perf_counter()
        img = cv2.cvtColor(cv2.imdecode(np.frombuffer(jpegs[i % len(jpegs)], np.uint8), cv2.IMREAD_COLOR),
                           cv2.COLOR_BGR2RGB)
        t1 = time.perf_counter()
        is_model = i % stride == 0
        if is_model and mode == "inline":
            model_step(t_cam, img)
        elif is_model:
            if idle.is_set():
                idle.clear()
                job.append((t_cam, img, t1))
                wake.set()
            else:
                res.dropped_model_frames += 1
        t3 = time.perf_counter()
        with lock:
            # The glide shows time t_cam - delay, between the two model results around it; the
            # later of the two must already exist, or the costume stalls (a "starved" frame).
            t_show = t_cam - glide.delay
            if mode == "threaded" and t_show > 0:
                need = math.ceil(t_show / step - 1e-9) * step
                if latest_t[0] < need - 1e-9:
                    res.starved_frames += 1
            shown = glide.at(t_cam)
        t4 = time.perf_counter()
        canvas = draw_people(img, shown) if draw else img
        t5 = time.perf_counter()
        if encode:
            buf = io.BytesIO()
            Image.fromarray(canvas).save(buf, format="JPEG", quality=80)
        t6 = time.perf_counter()
        st["capture"].append((t1 - t0) * 1000)
        st["glide"].append((t4 - t3) * 1000)
        st["draw"].append((t5 - t4) * 1000)
        st["encode"].append((t6 - t5) * 1000)
        total = (t6 - t0) * 1000
        (model_tot if is_model else other_tot).append(total)
        work += t6 - t0
        if realtime:
            deadline += period
            now = time.perf_counter()
            if now > deadline:
                res.late_frames += 1
                deadline = now
            else:
                time.sleep(deadline - now)
    wall = time.perf_counter() - wall0
    if th is not None:
        idle.wait(2.0)
        stop.set()
        th.join(timeout=2.0)
    res.frames = n
    res.achieved_fps = n / wall if wall else 0.0
    res.busy_pct = 100.0 * work / wall if wall else 0.0
    res.stages = {k: summarize(v) for k, v in st.items()}
    res.model_frame_total = summarize(model_tot)
    res.other_frame_total = summarize(other_tot)
    res.result_age = summarize(ages)
    return res


# --------------------------------------------------------------------------- inputs


def load_frames(clip: Optional[str], count: int) -> list[np.ndarray]:
    """RGB 1280x720 frames: spread through a clip, or Ultralytics' bus.jpg sample (has people)."""
    import cv2

    frames: list[np.ndarray] = []
    if clip:
        cap = cv2.VideoCapture(clip)
        total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT)) or count
        step = max(1, total // count)
        i = 0
        while len(frames) < count:
            ok, bgr = cap.read()
            if not ok:
                break
            if i % step == 0:
                frames.append(_fit(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)))
            i += 1
        cap.release()
        if not frames:
            sys.exit(f"could not read frames from {clip}")
        return frames
    try:
        from ultralytics.utils import ASSETS

        bgr = cv2.imread(str(ASSETS / "bus.jpg"))
    except ImportError:
        bgr = None
    if bgr is None:
        print("warning: no --clip and no sample image; using noise (decode/NMS cost understated)")
        rng = np.random.default_rng(0)
        return [rng.integers(0, 255, (FRAME_H, FRAME_W, 3), np.uint8)]
    return [_fit(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))]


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
    import cv2

    return [cv2.imencode(".jpg", cv2.cvtColor(f, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, quality])[1].tobytes()
            for f in frames]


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
    frames = load_frames(a.clip, a.frames)
    jpegs = to_jpegs(frames)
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
                        for i in range(a.warmup):
                            estimate(runner, dec, frames[i % len(frames)])
                        times: dict[str, list[float]] = {"pre": [], "infer": [], "post": []}
                        outs: list[list[Person]] = []
                        t_end = time.perf_counter() + a.max_seconds
                        for i in range(a.iters):
                            ppl = estimate(runner, dec, frames[i % len(frames)], times)
                            if i < len(frames):
                                outs.append(ppl)
                            if time.perf_counter() > t_end:
                                break
                        row.infer, row.pre, row.post = (summarize(times[k]) for k in ("infer", "pre", "post"))
                        row.total = summarize([p + i + q for p, i, q in zip(times["pre"], times["infer"], times["post"])])
                        row.people = statistics.fmean(len(o) for o in outs)
                        if reference is None and dev == "CPU":
                            reference = outs
                        if reference is not None:
                            diffs = [keypoint_diff_px(r, g) for r, g in zip(reference, outs)]
                            diffs = [d for d in diffs if not math.isnan(d)]
                            row.kp_diff_px = statistics.fmean(diffs) if diffs else math.nan
                        print(f"{label}: compile {row.compile_s:5.1f} s  infer p50 {row.infer['p50']:6.1f} "
                              f"p95 {row.infer['p95']:6.1f} p99 {row.infer['p99']:6.1f} ms  "
                              f"total p50 {row.total['p50']:6.1f} ms  people {row.people:.1f}  "
                              f"kp diff {row.kp_diff_px:.1f} px")
                        if a.e2e_seconds > 0:
                            row.e2e = {}
                            for mode in a.e2e_modes:
                                e = run_e2e(lambda img: estimate(runner, dec, img), jpegs, a.e2e_seconds,
                                            a.camera_fps, a.model_fps, draw=not a.no_draw, encode=not a.no_encode,
                                            mode=mode, glide_delay_s=None if a.glide_delay_ms is None
                                            else a.glide_delay_ms / 1000)
                                row.e2e[mode] = asdict(e)
                                print(f"{'':{len(label)}}  e2e {mode:8s}: frame p95 model/other "
                                      f"{e.model_frame_total['p95']:.1f}/{e.other_frame_total['p95']:.1f} ms, "
                                      f"late {e.late_frames}/{e.frames}, starved {e.starved_frames}, "
                                      f"dropped {e.dropped_model_frames}, result age p95 "
                                      f"{e.result_age.get('p95', math.nan):.1f} ms")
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
                 f"warmup {a.warmup}, up to {a.iters} timed runs, hint {a.hint}")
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
                  "Per camera frame: capture (JPEG decode) + glide + draw + encode, plus pose + tracker on model "
                  "frames. **inline**: the model runs inside the loop, so a model frame pays for it. **threaded**: "
                  "the model runs in its own thread and the loop only hands it frames.", "",
                  f"- late = loop frames that missed their {budget_cam:.1f} ms slot (stutter).",
                  "- dropped = model frames skipped because the model was still busy (model can't keep "
                  f"{a.model_fps:g} fps).",
                  "- starved = frames where the result the costume glides toward had not arrived yet (costume "
                  "stalls for a frame). Fix by a longer glide delay (`--glide-delay-ms`), at the cost of lag.",
                  "- delay = how far behind live the costumes and video are shown. result age = frame read -> "
                  "tracked result ready.",
                  "- draw + encode are a server-side stand-in: in the game the browser draws costumes and the "
                  "camera JPEG is passed through, so real frames cost less than shown here.", "",
                  "| model | prec | device | runtime | mode | delay ms | model frame p50 | p95 | other frame p95 "
                  "| result age p95 | capture p50 | pose p50 | track p50 | draw p50 | encode p50 | late | dropped "
                  "| starved | busy % |",
                  "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
        for r in e2e_rows:
            for mode, e in r.e2e.items():
                s = e["stages"]
                n = max(1, e["frames"])
                lines.append(
                    f"| {r.model} | {r.precision} | {r.device} | {r.runtime} | {mode} | {_f(e['glide_delay_ms'], 0)} "
                    f"| {_f(e['model_frame_total']['p50'])} | {_f(e['model_frame_total']['p95'])} "
                    f"| {_f(e['other_frame_total']['p95'])} | {_f(e['result_age'].get('p95', math.nan))} "
                    f"| {_f(s['capture']['p50'])} | {_f(s['pose']['p50'])} | {_f(s['track']['p50'], 2)} "
                    f"| {_f(s['draw']['p50'])} | {_f(s['encode']['p50'])} "
                    f"| {e['late_frames']} ({100 * e['late_frames'] / n:.0f}%) | {e['dropped_model_frames']} "
                    f"| {e['starved_frames']} ({100 * e['starved_frames'] / n:.0f}%) | {_f(e['busy_pct'], 0)} |")
    return "\n".join(lines) + "\n"


def write_results(out_dir: Path, info: dict, rows: list[Row], a: argparse.Namespace) -> None:
    (out_dir / "results.json").write_text(json.dumps({"system": info, "args": vars(a), "rows": [asdict(r) for r in rows]},
                                                     indent=2, default=str))
    with open(out_dir / "results.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["model", "precision", "device", "runtime", "status", "compile_s", "infer_mean", "infer_p50",
                    "infer_p95", "infer_p99", "total_p50", "total_p95", "people", "kp_diff_px",
                    "e2e_mode", "e2e_delay_ms", "e2e_model_frame_p95", "e2e_other_frame_p95", "e2e_result_age_p95",
                    "e2e_late_frames", "e2e_dropped_model_frames", "e2e_starved_frames", "e2e_frames"])
        for r in rows:
            g = lambda d, k: d.get(k, math.nan) if d else math.nan  # noqa: E731
            base = [r.model, r.precision, r.device, r.runtime, r.status, r.compile_s, g(r.infer, "mean"),
                    g(r.infer, "p50"), g(r.infer, "p95"), g(r.infer, "p99"), g(r.total, "p50"), g(r.total, "p95"),
                    r.people, r.kp_diff_px]
            if not r.e2e:
                w.writerow(base + [""] * 9)
            for mode, e in (r.e2e or {}).items():
                w.writerow(base + [mode, e["glide_delay_ms"], g(e["model_frame_total"], "p95"),
                                   g(e["other_frame_total"], "p95"), g(e["result_age"], "p95"), e["late_frames"],
                                   e["dropped_model_frames"], e["starved_frames"], e["frames"]])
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
    r.add_argument("--frames", type=int, default=30, help="distinct frames taken from the clip")
    r.add_argument("--warmup", type=int, default=30)
    r.add_argument("--iters", type=int, default=300)
    r.add_argument("--max-seconds", type=float, default=30.0, help="cap timed runs per config")
    r.add_argument("--hint", default="LATENCY", choices=["LATENCY", "THROUGHPUT"])
    r.add_argument("--no-cache", action="store_true", help="no OpenVINO model cache (measure cold compile)")
    r.add_argument("--e2e-seconds", type=float, default=8.0, help="game-loop run per config; 0 = skip")
    r.add_argument("--camera-fps", type=float, default=30.0)
    r.add_argument("--model-fps", type=float, default=15.0)
    r.add_argument("--e2e-modes", nargs="+", default=["threaded", "inline"], choices=["threaded", "inline"])
    r.add_argument("--glide-delay-ms", type=float, default=None,
                   help="costume/video delay behind live (default: one model step inline, + one camera frame threaded)")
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
