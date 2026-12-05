"""Compare pose models on quality, not speed: accuracy, missed people, jitter (e.g. YOLO11n vs YOLO26n).

    python -m kidsar.tools.pose_compare coco  --models a.onnx b.onnx --coco DIR [--limit 500]
    python -m kidsar.tools.pose_compare synth --models a.onnx b.onnx --coco DIR [--clips 8] [--render DIR]
    python -m kidsar.tools.pose_compare video --models a.onnx b.onnx clip.mp4 [--render out.mp4]

Every model runs through the game's own `YoloPose` (same letterbox, decoder, thresholds), so a
model's numbers are what the game would get. Speed is `kidsar.tools.pose_bench`'s job.

- `coco`: COCO val2017 keypoints. Standard keypoint AP (OKS) plus "game view" numbers at the
  game's thresholds (score 0.35, max 6 people) on the people that look like kids in front of the
  TV (large, at least 10 labelled keypoints): how many are missed, false people per image, and
  median error per body part as % of body height. DIR holds images/val2017/*.jpg and
  annotations/person_keypoints_val2017.json.
- `synth`: clips with ground truth. Party-like COCO photos (1-4 large, fully labelled people)
  are turned into 30 fps 1280x720 clips with a slow pan/zoom, sub-pixel camera shake, sensor
  noise and JPEG, so the true keypoints are known in every frame. The model runs at
  `--pose-fps` (15, like the game). Reports missed people, mean OKS and jitter: how much each
  keypoint's error changes from one model frame to the next (what makes a costume shake on a
  kid standing still), before and after the game's tracker smoothing. The people in a photo do
  not move their limbs, so this measures stillness and camera noise, not fast motion.
- `video`: any clip, no ground truth (e.g. recorded kids). People per frame, how often the
  count flickers, and raw keypoint jitter (2nd difference) between model frames.

`--render` writes side-by-side videos (one panel per model, raw model output, held between model
frames) to check by eye.
"""

from __future__ import annotations

import argparse
import json
import math
import statistics
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

import numpy as np

from ..protocol import NUM_KEYPOINTS, Person
from ..tracking.tracker import Tracker
from ..vision.yolo_pose import YoloPose

# COCO keypoint OKS sigmas (pycocotools), COCO-17 order.
SIGMAS = np.array([.26, .25, .25, .35, .35, .79, .79, .72, .72, .62, .62, 1.07, 1.07, .87, .87, .89, .89]) / 10.0
GROUPS = {
    "head": [0, 1, 2, 3, 4], "shoulders": [5, 6], "elbows": [7, 8], "wrists": [9, 10],
    "hips": [11, 12], "knees": [13, 14], "ankles": [15, 16],
}
GAME_SCORE, GAME_MAX_PEOPLE, DRAW_CONF = 0.35, 6, 0.3
SWEEP = (0.2, 0.25, 0.3, 0.35, 0.4, 0.5)  # person score thresholds tried in the coco game view
BONES = [(5, 7), (7, 9), (6, 8), (8, 10), (5, 6), (5, 11), (6, 12), (11, 12),
         (11, 13), (13, 15), (12, 14), (14, 16), (0, 1), (0, 2), (1, 3), (2, 4)]
PANEL_COLORS = [(66, 135, 245), (245, 66, 96), (66, 200, 120), (245, 200, 66)]


# --------------------------------------------------------------------------- shared helpers

def model_name(path: Path) -> str:
    return path.stem


def load_models(paths: list[Path], score: float, max_people: int, threads: int) -> list[YoloPose]:
    return [YoloPose(p, score_threshold=score, max_people=max_people, threads=threads) for p in paths]


def kps_px(p: Person, w: int, h: int) -> np.ndarray:
    """(17, 3) x, y in pixels + confidence."""
    return np.array([[k.x * w, k.y * h, k.c] for k in p.keypoints], np.float64)


def oks(pred_xy: np.ndarray, gt: np.ndarray, area: float) -> float:
    """COCO object keypoint similarity. gt (17, 3) with visibility v; area = GT segment area."""
    vis = gt[:, 2] > 0
    if not vis.any():
        return 0.0
    d2 = ((pred_xy - gt[:, :2]) ** 2).sum(1)
    e = d2 / (2 * (2 * SIGMAS) ** 2 * (area + np.spacing(1)))
    return float(np.exp(-e)[vis].mean())


def match_by_oks(preds: list[np.ndarray], gts: list[tuple[np.ndarray, float]], thr: float = 0.5
                 ) -> list[tuple[int, Optional[int], float]]:
    """Greedy, best OKS first. Returns (gt index, pred index or None, oks) for every GT."""
    pairs = sorted(((oks(p[:, :2], g, a), gi, pi) for gi, (g, a) in enumerate(gts) for pi, p in enumerate(preds)),
                   reverse=True)
    used_g, used_p, out = set(), set(), {}
    for s, gi, pi in pairs:
        if s < thr:
            break
        if gi in used_g or pi in used_p:
            continue
        used_g.add(gi); used_p.add(pi); out[gi] = (pi, s)
    return [(gi, *out.get(gi, (None, 0.0))) for gi in range(len(gts))]


def pct(values, p: float) -> float:
    if not len(values):
        return float("nan")
    return float(np.percentile(np.asarray(values, np.float64), p))


def draw_people(img_bgr: np.ndarray, people: list[np.ndarray], color, conf: float = DRAW_CONF,
                thick: int = 3) -> None:
    import cv2

    for kp in people:
        pts = [(int(round(x)), int(round(y)), c) for x, y, c in kp]
        for a, b in BONES:
            if pts[a][2] >= conf and pts[b][2] >= conf:
                cv2.line(img_bgr, pts[a][:2], pts[b][:2], color, thick, cv2.LINE_AA)
        for x, y, c in pts:
            if c >= conf:
                cv2.circle(img_bgr, (x, y), thick + 1, (255, 255, 255), -1, cv2.LINE_AA)


def label(img_bgr: np.ndarray, lines: list[str]) -> None:
    import cv2

    y = 34
    for i, t in enumerate(lines):
        scale = 0.9 if i == 0 else 0.65
        cv2.putText(img_bgr, t, (14, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (0, 0, 0), 5, cv2.LINE_AA)
        cv2.putText(img_bgr, t, (14, y), cv2.FONT_HERSHEY_SIMPLEX, scale, (255, 255, 255), 2, cv2.LINE_AA)
        y += 30


class SideBySide:
    """Writes one panel per model next to each other (each panel scaled to `panel_w`)."""

    def __init__(self, path: Path, n: int, fps: float, src_w: int, src_h: int, panel_w: int = 960):
        import cv2

        self.cv2, self.n = cv2, n
        self.pw, self.ph = panel_w, int(round(src_h * panel_w / src_w / 2)) * 2
        path.parent.mkdir(parents=True, exist_ok=True)
        self.w = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"mp4v"), fps, (self.pw * n, self.ph))

    def write(self, panels: list[np.ndarray]) -> None:
        self.w.write(np.hstack([self.cv2.resize(p, (self.pw, self.ph), interpolation=self.cv2.INTER_AREA)
                                for p in panels]))

    def close(self) -> None:
        self.w.release()


def to_h264(path: Path) -> None:
    """Re-encode an OpenCV mp4v file to H.264 so it plays in browsers and phones (needs ffmpeg)."""
    import shutil
    import subprocess

    if not shutil.which("ffmpeg"):
        return
    tmp = path.with_suffix(".h264.mp4")
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(path), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                        "-crf", "23", "-preset", "veryfast", "-movflags", "+faststart", str(tmp)])
    if r.returncode == 0:
        tmp.replace(path)


# --------------------------------------------------------------------------- coco

def load_coco(coco_dir: Path) -> tuple[dict, dict, dict]:
    ann = json.loads((coco_dir / "annotations" / "person_keypoints_val2017.json").read_text())
    images = {im["id"]: im for im in ann["images"]}
    by_img: dict[int, list[dict]] = {i: [] for i in images}
    for a in ann["annotations"]:
        by_img[a["image_id"]].append(a)
    return ann, images, by_img


def is_party_like(a: dict, img_h: int) -> bool:
    """A person like a kid in front of the TV: not a crowd, mostly labelled, large in the frame."""
    return not a["iscrowd"] and a["num_keypoints"] >= 10 and a["bbox"][3] >= 0.4 * img_h


def run_coco(a: argparse.Namespace) -> dict:
    import cv2

    ann, images, by_img = load_coco(a.coco)
    ids = sorted(images)
    if a.limit:
        # Keep the eval quick but fair: every image with a labelled person first, then the rest.
        with_people = [i for i in ids if any(x["num_keypoints"] > 0 for x in by_img[i])]
        ids = (with_people + [i for i in ids if i not in set(with_people)])[: a.limit]
    models = load_models(a.models, score=0.01, max_people=20, threads=a.threads)
    results: dict[str, dict] = {}
    dets: dict[str, list[dict]] = {model_name(p): [] for p in a.models}
    game: dict[str, dict] = {model_name(p): {"gt": 0, "missed": 0, "oks": [], "fp": 0, "err": {g: [] for g in GROUPS},
                                             "sweep": {t: [0, 0] for t in SWEEP}} for p in a.models}
    for n, iid in enumerate(ids):
        im = images[iid]
        bgr = cv2.imread(str(a.coco / "images" / "val2017" / im["file_name"]))
        rgb = np.ascontiguousarray(bgr[:, :, ::-1])
        h, w = rgb.shape[:2]
        party = [(np.array(x["keypoints"], np.float64).reshape(-1, 3), float(x["area"]), x["bbox"])
                 for x in by_img[iid] if is_party_like(x, h)]
        any_person = [x for x in by_img[iid] if x["num_keypoints"] > 0 or x["iscrowd"]]
        for path, m in zip(a.models, models):
            name = model_name(path)
            people = m.estimate(rgb, 0.0)
            for p in people:
                kp = kps_px(p, w, h)
                x0, y0, x1, y1 = p.bbox
                dets[name].append({"image_id": iid, "category_id": 1, "score": p.score,
                                   "keypoints": [round(float(v), 2) for v in kp.reshape(-1)],
                                   "bbox": [x0 * w, y0 * h, (x1 - x0) * w, (y1 - y0) * h]})
            # Game view: what the game would actually keep.
            kept = [kps_px(p, w, h) for p in people if p.score >= GAME_SCORE][:GAME_MAX_PEOPLE]
            g = game[name]
            for gi, pi, s in match_by_oks(kept, [(k, ar) for k, ar, _ in party]):
                g["gt"] += 1
                if pi is None:
                    g["missed"] += 1
                    continue
                g["oks"].append(s)
                gt, bh = party[gi][0], party[gi][2][3]
                d = np.linalg.norm(kept[pi][:, :2] - gt[:, :2], axis=1) / bh * 100
                for grp, idx in GROUPS.items():
                    g["err"][grp] += [float(d[i]) for i in idx if gt[i, 2] > 0]
            # False people: kept detections that overlap no labelled person or crowd at all.
            gt_boxes = np.array([[x["bbox"][0], x["bbox"][1], x["bbox"][0] + x["bbox"][2],
                                  x["bbox"][1] + x["bbox"][3]] for x in any_person]) if any_person else None
            for thr in SWEEP:
                sel = [p for p in people if p.score >= thr][:GAME_MAX_PEOPLE]
                ks = [kps_px(p, w, h) for p in sel]
                g["sweep"][thr][0] += sum(pi is None for _, pi, _ in match_by_oks(ks, [(k, ar) for k, ar, _ in party]))
                for p in sel:
                    box = np.array([p.bbox[0] * w, p.bbox[1] * h, p.bbox[2] * w, p.bbox[3] * h])
                    if gt_boxes is None or _iou(box, gt_boxes).max() < 0.3:
                        g["sweep"][thr][1] += 1
                        if thr == GAME_SCORE:
                            g["fp"] += 1
        if (n + 1) % 250 == 0:
            print(f"  {n + 1}/{len(ids)} images", file=sys.stderr)
    for path in a.models:
        name = model_name(path)
        ap = coco_ap(ann, ids, dets[name])
        g = game[name]
        results[name] = {
            "coco_ap": ap,
            "game_view": {
                "people": g["gt"],
                "missed_pct": 100 * g["missed"] / max(g["gt"], 1),
                "mean_oks": statistics.mean(g["oks"]) if g["oks"] else float("nan"),
                "false_people_per_100_images": 100 * g["fp"] / len(ids),
                "median_error_pct_height": {grp: pct(v, 50) for grp, v in g["err"].items()},
                "p90_error_pct_height": {grp: pct(v, 90) for grp, v in g["err"].items()},
                "threshold_sweep": {str(t): {"missed_pct": 100 * m / max(g["gt"], 1),
                                             "false_people_per_100_images": 100 * fp / len(ids)}
                                    for t, (m, fp) in g["sweep"].items()},
            },
        }
    return {"images": len(ids), "models": results}


def _iou(box: np.ndarray, boxes: np.ndarray) -> np.ndarray:
    x0 = np.maximum(box[0], boxes[:, 0]); y0 = np.maximum(box[1], boxes[:, 1])
    x1 = np.minimum(box[2], boxes[:, 2]); y1 = np.minimum(box[3], boxes[:, 3])
    inter = np.clip(x1 - x0, 0, None) * np.clip(y1 - y0, 0, None)
    area = (box[2] - box[0]) * (box[3] - box[1])
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    return inter / np.maximum(area + areas - inter, 1e-9)


def coco_ap(ann: dict, ids: list[int], dets: list[dict]) -> dict:
    try:
        from pycocotools.coco import COCO
        from pycocotools.cocoeval import COCOeval
    except ImportError:
        print("pycocotools not installed: skipping COCO AP (pip install pycocotools)", file=sys.stderr)
        return {}
    import contextlib
    import io

    with contextlib.redirect_stdout(io.StringIO()):
        gt = COCO()
        gt.dataset = ann
        gt.createIndex()
        if not dets:
            return {"AP": 0.0}
        dt = gt.loadRes(dets)
        ev = COCOeval(gt, dt, "keypoints")
        ev.params.imgIds = ids
        ev.evaluate(); ev.accumulate(); ev.summarize()
    names = ["AP", "AP50", "AP75", "AP_medium", "AP_large", "AR", "AR50", "AR75", "AR_medium", "AR_large"]
    return {k: round(float(v) * 100, 1) for k, v in zip(names, ev.stats)}


# --------------------------------------------------------------------------- synth

@dataclass
class SynthClip:
    image_id: int
    file_name: str
    people: list[tuple[np.ndarray, float, list]]  # (gt kps (17,3) in source px, area, bbox)
    frames: list[np.ndarray] = field(default_factory=list)  # RGB 1280x720
    warps: list[np.ndarray] = field(default_factory=list)  # 2x3 source -> frame


def pick_party_images(images: dict, by_img: dict, n: int, seed: int) -> list[int]:
    good = []
    for iid, anns in by_img.items():
        im = images[iid]
        persons = [x for x in anns]
        if not 1 <= len(persons) <= 4:
            continue
        # Every person in the photo is labelled and large, so a miss or false person is real.
        if all(is_party_like(x, im["height"]) and x["num_keypoints"] >= 12 for x in persons):
            good.append(iid)
    rng = np.random.default_rng(seed)
    good.sort()
    multi = [i for i in good if len(by_img[i]) >= 2]
    single = [i for i in good if len(by_img[i]) == 1]
    # Favour photos with several people (kids play in groups).
    k_multi = min(len(multi), (n * 3 + 3) // 4)
    pick = list(rng.choice(multi, k_multi, replace=False)) + list(rng.choice(single, min(len(single), n - k_multi), replace=False))
    return [int(i) for i in pick]


def make_clip(src_rgb: np.ndarray, seconds: float, fps: float, rng: np.random.Generator,
              out_w: int = 1280, out_h: int = 720, shake_px: float = 0.6, noise: float = 3.0,
              jpeg_q: int = 80) -> tuple[list[np.ndarray], list[np.ndarray]]:
    """Slow pan/zoom of a still photo with camera shake, sensor noise and JPEG, plus the warps."""
    import cv2

    h, w = src_rgb.shape[:2]
    base = min(out_w / w, out_h / h)  # whole photo visible
    phase = rng.uniform(0, 2 * math.pi, 3)
    frames, warps = [], []
    for i in range(int(seconds * fps)):
        t = i / fps
        s = base * (1.0 + 0.08 * (1 - math.cos(2 * math.pi * t / seconds)) / 2 + 0.01 * math.sin(phase[0] + t))
        dx = 40 * math.sin(2 * math.pi * t / seconds + phase[1]) + rng.normal(0, shake_px)
        dy = 15 * math.sin(2 * math.pi * t / seconds * 0.7 + phase[2]) + rng.normal(0, shake_px)
        tx = (out_w - w * s) / 2 + dx
        ty = (out_h - h * s) / 2 + dy
        m = np.array([[s, 0, tx], [0, s, ty]], np.float64)
        img = cv2.warpAffine(src_rgb, m, (out_w, out_h), flags=cv2.INTER_LINEAR, borderValue=(40, 40, 40))
        img = np.clip(img.astype(np.float32) + rng.normal(0, noise, img.shape), 0, 255).astype(np.uint8)
        ok, buf = cv2.imencode(".jpg", img[:, :, ::-1], [cv2.IMWRITE_JPEG_QUALITY, jpeg_q])
        frames.append(np.ascontiguousarray(cv2.imdecode(buf, cv2.IMREAD_COLOR)[:, :, ::-1]))
        warps.append(m)
    return frames, warps


def to_source(xy: np.ndarray, m: np.ndarray) -> np.ndarray:
    """Frame pixels -> source photo pixels for the warp m (scale + translation)."""
    return (xy - m[:, 2]) / m[0, 0]


def run_synth(a: argparse.Namespace) -> dict:
    import cv2

    _, images, by_img = load_coco(a.coco)
    ids = pick_party_images(images, by_img, a.clips, a.seed)
    models = load_models(a.models, score=GAME_SCORE, max_people=GAME_MAX_PEOPLE, threads=a.threads)
    names = [model_name(p) for p in a.models]
    step = max(1, int(round(a.camera_fps / a.pose_fps)))
    acc = {n: {"gt": 0, "missed": 0, "oks": [], "jit_raw": [], "jit_smooth": [], "flicker": [0, 0],
               "jit_raw_grp": {g: [] for g in GROUPS}} for n in names}
    per_clip = []
    for ci, iid in enumerate(ids):
        im = images[iid]
        src = np.ascontiguousarray(cv2.imread(str(a.coco / "images" / "val2017" / im["file_name"]))[:, :, ::-1])
        people = [(np.array(x["keypoints"], np.float64).reshape(-1, 3), float(x["area"]), x["bbox"])
                  for x in by_img[iid]]
        rng = np.random.default_rng(a.seed + iid)
        frames, warps = make_clip(src, a.seconds, a.camera_fps, rng)
        H, W = frames[0].shape[:2]
        writer = SideBySide(a.render / f"synth_{ci + 1:02d}_coco{iid}.mp4", len(names), a.camera_fps, W, H) \
            if a.render else None
        clip_stats = {"clip": ci + 1, "coco_image": iid, "people": len(people)}
        held = {n: [] for n in names}
        state = {n: {"prev_err": {}, "prev_err_s": {}, "prev_vis": {}, "tracker": Tracker()} for n in names}
        for fi, (frame, m) in enumerate(zip(frames, warps)):
            run_model = fi % step == 0
            for n, model in zip(names, models):
                if not run_model:
                    continue
                t = fi / a.camera_fps
                raw = model.estimate(frame, t)
                held[n] = [kps_px(p, W, H) for p in raw]
                smooth = state[n]["tracker"].update(raw, t)
                # Ground truth in frame coordinates for matching.
                gts = [(np.column_stack([k[:, :2] * m[0, 0] + m[:, 2], k[:, 2]]), ar * m[0, 0] ** 2) for k, ar, _ in people]
                for kind, dets in (("raw", held[n]), ("smooth", [kps_px(p, W, H) for p in smooth])):
                    matches = match_by_oks(dets, gts)
                    st, key = acc[n], "prev_err" if kind == "raw" else "prev_err_s"
                    for gi, pi, s in matches:
                        gt, _, bbox = people[gi]
                        if kind == "raw":
                            st["gt"] += 1
                            if pi is None:
                                st["missed"] += 1
                            else:
                                st["oks"].append(s)
                        if pi is None:
                            state[n][key].pop(gi, None)
                            continue
                        pred_src = to_source(dets[pi][:, :2], m)
                        err = pred_src - gt[:, :2]  # source px
                        ok = (gt[:, 2] > 0) & (dets[pi][:, 2] >= 0.5)
                        prev = state[n][key].get(gi)
                        if prev is not None:
                            pe, pok = prev
                            both = ok & pok
                            jump = np.linalg.norm(err - pe, axis=1) / bbox[3] * 100  # % body height
                            st["jit_raw" if kind == "raw" else "jit_smooth"] += [float(v) for v in jump[both]]
                            if kind == "raw":
                                for grp, idx in GROUPS.items():
                                    st["jit_raw_grp"][grp] += [float(jump[i]) for i in idx if both[i]]
                        state[n][key][gi] = (err, ok)
                        if kind == "raw":
                            vis = dets[pi][:, 2] >= DRAW_CONF
                            pv = state[n]["prev_vis"].get(gi)
                            if pv is not None:
                                lab = gt[:, 2] > 0
                                st["flicker"][0] += int((vis != pv)[lab].sum())
                                st["flicker"][1] += int(lab.sum())
                            state[n]["prev_vis"][gi] = vis
            if writer:
                panels = []
                for i, n in enumerate(names):
                    p = frame[:, :, ::-1].copy()
                    draw_people(p, held[n], PANEL_COLORS[i % len(PANEL_COLORS)])
                    label(p, [n, f"raw model output at {a.pose_fps:g} fps", f"people found: {len(held[n])}/{len(people)}"])
                    panels.append(p)
                writer.write(panels)
        if writer:
            writer.close()
            to_h264(writer_path(a.render, ci, iid))
        per_clip.append(clip_stats)
        print(f"  clip {ci + 1}/{len(ids)} done (COCO {iid}, {len(people)} people)", file=sys.stderr)
    out = {"clips": len(ids), "coco_images": ids, "seconds": a.seconds, "pose_fps": a.pose_fps, "models": {}}
    for n in names:
        st = acc[n]
        out["models"][n] = {
            "person_frames": st["gt"],
            "missed_pct": 100 * st["missed"] / max(st["gt"], 1),
            "mean_oks": statistics.mean(st["oks"]) if st["oks"] else float("nan"),
            "jitter_raw_pct_height": {"median": pct(st["jit_raw"], 50), "p90": pct(st["jit_raw"], 90),
                                      "mean": float(np.mean(st["jit_raw"])) if st["jit_raw"] else float("nan")},
            "jitter_smoothed_pct_height": {"median": pct(st["jit_smooth"], 50), "p90": pct(st["jit_smooth"], 90),
                                           "mean": float(np.mean(st["jit_smooth"])) if st["jit_smooth"] else float("nan")},
            "jitter_raw_median_by_part": {g: pct(v, 50) for g, v in st["jit_raw_grp"].items()},
            "keypoint_flicker_pct": 100 * st["flicker"][0] / max(st["flicker"][1], 1),
        }
    return out


def writer_path(render: Path, ci: int, iid: int) -> Path:
    return render / f"synth_{ci + 1:02d}_coco{iid}.mp4"


# --------------------------------------------------------------------------- video

def run_video(a: argparse.Namespace) -> dict:
    import cv2

    cap = cv2.VideoCapture(a.clip)
    fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
    models = load_models(a.models, score=GAME_SCORE, max_people=GAME_MAX_PEOPLE, threads=a.threads)
    names = [model_name(p) for p in a.models]
    step = max(1, int(round(fps / a.pose_fps)))
    hist = {n: [] for n in names}  # per model frame: list of (17,3) px
    writer = None
    fi = 0
    held = {n: [] for n in names}
    while True:
        ok, bgr = cap.read()
        if not ok or (a.max_frames and fi >= a.max_frames):
            break
        rgb = np.ascontiguousarray(bgr[:, :, ::-1])
        H, W = rgb.shape[:2]
        if fi % step == 0:
            for n, m in zip(names, models):
                held[n] = [kps_px(p, W, H) for p in m.estimate(rgb, fi / fps)]
                hist[n].append(held[n])
        if a.render:
            if writer is None:
                writer = SideBySide(a.render, len(names), fps, W, H)
            panels = []
            for i, n in enumerate(names):
                p = bgr.copy()
                draw_people(p, held[n], PANEL_COLORS[i % len(PANEL_COLORS)])
                label(p, [n, f"raw model output at {fps / step:g} fps", f"people: {len(held[n])}"])
                panels.append(p)
            writer.write(panels)
        fi += 1
    cap.release()
    if writer:
        writer.close()
        to_h264(a.render)
    out = {"clip": str(a.clip), "frames": fi, "pose_fps": fps / step, "models": {}}
    for n in names:
        counts = [len(f) for f in hist[n]]
        changes = sum(1 for x, y in zip(counts, counts[1:]) if x != y)
        acc2 = []
        for f0, f1, f2 in zip(hist[n], hist[n][1:], hist[n][2:]):
            for k1 in f1:
                k0, k2 = _nearest(k1, f0), _nearest(k1, f2)
                if k0 is None or k2 is None:
                    continue
                hgt = max(k1[:, 1].max() - k1[:, 1].min(), 1.0)
                ok = (k0[:, 2] >= 0.5) & (k1[:, 2] >= 0.5) & (k2[:, 2] >= 0.5)
                d2 = np.linalg.norm(k2[:, :2] - 2 * k1[:, :2] + k0[:, :2], axis=1) / hgt * 100
                acc2 += [float(v) for v in d2[ok]]
        out["models"][n] = {
            "model_frames": len(counts),
            "people_per_frame": statistics.mean(counts) if counts else 0.0,
            "count_changes_per_10s": 10 * changes / max(len(counts) / (fps / step), 1e-9),
            "accel_jitter_pct_height": {"median": pct(acc2, 50), "p90": pct(acc2, 90)},
        }
    return out


def _nearest(k: np.ndarray, others: list[np.ndarray]) -> Optional[np.ndarray]:
    if not others:
        return None
    c = k[:, :2].mean(0)
    d = [np.linalg.norm(o[:, :2].mean(0) - c) for o in others]
    i = int(np.argmin(d))
    hgt = max(k[:, 1].max() - k[:, 1].min(), 1.0)
    return others[i] if d[i] < 0.5 * hgt else None


# --------------------------------------------------------------------------- report

def print_report(kind: str, res: dict) -> None:
    f = lambda v, nd=1: "n/a" if v != v else f"{v:.{nd}f}"  # noqa: E731 (NaN-safe)
    names = list(res["models"])
    if kind == "coco":
        print(f"\nCOCO val2017 keypoints, {res['images']} images, game decoder")
        print("| model | AP | AP50 | AP_large | AR | missed big people % | false people /100 img | mean OKS |")
        print("|---|---|---|---|---|---|---|---|")
        for n in names:
            r = res["models"][n]; ap, g = r["coco_ap"], r["game_view"]
            print(f"| {n} | {ap.get('AP', 'n/a')} | {ap.get('AP50', 'n/a')} | {ap.get('AP_large', 'n/a')} | "
                  f"{ap.get('AR', 'n/a')} | {f(g['missed_pct'])} | {f(g['false_people_per_100_images'])} | "
                  f"{f(g['mean_oks'], 3)} |")
        print("\nMedian keypoint error, % of body height (game thresholds, big people)")
        print("| model | " + " | ".join(GROUPS) + " |")
        print("|---|" + "---|" * len(GROUPS))
        for n in names:
            e = res["models"][n]["game_view"]["median_error_pct_height"]
            print(f"| {n} | " + " | ".join(f(e[g]) for g in GROUPS) + " |")
        print("\nPerson score threshold sweep: missed big people % / false people per 100 images (game uses 0.35)")
        print("| model | " + " | ".join(str(t) for t in SWEEP) + " |")
        print("|---|" + "---|" * len(SWEEP))
        for n in names:
            sw = res["models"][n]["game_view"]["threshold_sweep"]
            print(f"| {n} | " + " | ".join(f"{f(sw[str(t)]['missed_pct'])} / {f(sw[str(t)]['false_people_per_100_images'])}"
                                         for t in SWEEP) + " |")
    elif kind == "synth":
        print(f"\nSynthetic clips with ground truth: {res['clips']} clips x {res['seconds']:g} s, model at {res['pose_fps']:g} fps")
        print("| model | missed % | mean OKS | jitter raw median / p90 (% height) | after tracker median / p90 | keypoint flicker % |")
        print("|---|---|---|---|---|---|")
        for n in names:
            r = res["models"][n]; jr, js = r["jitter_raw_pct_height"], r["jitter_smoothed_pct_height"]
            print(f"| {n} | {f(r['missed_pct'])} | {f(r['mean_oks'], 3)} | {f(jr['median'], 2)} / {f(jr['p90'], 2)} | "
                  f"{f(js['median'], 2)} / {f(js['p90'], 2)} | {f(r['keypoint_flicker_pct'])} |")
        print("\nRaw jitter median by body part, % of body height")
        print("| model | " + " | ".join(GROUPS) + " |")
        print("|---|" + "---|" * len(GROUPS))
        for n in names:
            e = res["models"][n]["jitter_raw_median_by_part"]
            print(f"| {n} | " + " | ".join(f(e[g], 2) for g in GROUPS) + " |")
    else:
        print(f"\n{res['clip']}: {res['frames']} frames, model at {res['pose_fps']:g} fps")
        print("| model | people/frame | count changes per 10 s | accel jitter median / p90 (% height) |")
        print("|---|---|---|---|")
        for n in names:
            r = res["models"][n]; j = r["accel_jitter_pct_height"]
            print(f"| {n} | {f(r['people_per_frame'], 2)} | {f(r['count_changes_per_10s'])} | {f(j['median'], 2)} / {f(j['p90'], 2)} |")


def main(argv: Optional[list[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--models", type=Path, nargs="+", required=True, help="pose .onnx files to compare")
        p.add_argument("--threads", type=int, default=0)
        p.add_argument("--json", type=Path, help="also write the results here")

    c = sub.add_parser("coco", help="COCO val2017 keypoint accuracy")
    common(c)
    c.add_argument("--coco", type=Path, required=True, help="dir with images/val2017 and annotations/")
    c.add_argument("--limit", type=int, default=0, help="only this many images (images with people first)")

    s = sub.add_parser("synth", help="party-like clips with ground truth: misses and jitter")
    common(s)
    s.add_argument("--coco", type=Path, required=True)
    s.add_argument("--clips", type=int, default=8)
    s.add_argument("--seconds", type=float, default=4.0)
    s.add_argument("--camera-fps", type=float, default=30.0)
    s.add_argument("--pose-fps", type=float, default=15.0)
    s.add_argument("--seed", type=int, default=7)
    s.add_argument("--render", type=Path, help="write side-by-side videos into this directory")

    v = sub.add_parser("video", help="any clip, no ground truth")
    common(v)
    v.add_argument("clip")
    v.add_argument("--pose-fps", type=float, default=15.0)
    v.add_argument("--max-frames", type=int, default=0)
    v.add_argument("--render", type=Path, help="write a side-by-side video (.mp4)")

    a = ap.parse_args(argv)
    res = {"coco": run_coco, "synth": run_synth, "video": run_video}[a.cmd](a)
    print_report(a.cmd, res)
    if a.json:
        a.json.parent.mkdir(parents=True, exist_ok=True)
        a.json.write_text(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
