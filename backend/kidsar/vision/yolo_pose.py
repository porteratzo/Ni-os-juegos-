"""YoloPose: multi-person COCO-17 pose with a YOLO-pose ONNX model on onnxruntime (CPU by default).

One forward pass finds every person (box + 17 keypoints), so the cost does not grow with the
number of kids. The model file comes from `python -m kidsar.vision.models fetch` (models/ is
git-ignored). Two ONNX output layouts are understood, both from Ultralytics `format=onnx` exports:

- (1, 56, N): 4 box (cx, cy, w, h in input pixels) + 1 person score + 17 x (x, y, conf), before
  NMS (YOLO11; YOLO26 exported with `end2end=False`). NMS runs here.
- (1, N, 57): x0, y0, x1, y1, score, class + 17 x (x, y, conf), already de-duplicated by the
  model (YOLO26's default NMS-free "end-to-end" head). In practice it still sometimes returns the
  same person twice (seen on the reference clip around overlapping people), which put two costumes
  and two IDs on one adult, so a pose-aware duplicate filter (`dedupe`) runs here too.

IDs are left at 0: the tracker (kidsar.tracking) assigns stable ones.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional, Sequence

import numpy as np

from ..protocol import NUM_KEYPOINTS, Keypoint, Person


class YoloPose:
    def __init__(
        self,
        model_path: str | Path,
        score_threshold: float = 0.35,
        iou_threshold: float = 0.5,
        max_people: int = 6,
        providers: Optional[Sequence[str]] = None,
        threads: int = 0,
    ):
        import onnxruntime as ort  # optional dependency: pip install -e '.[pose]'

        path = Path(model_path)
        if not path.exists():
            raise FileNotFoundError(
                f"pose model not found: {path}. Run: python -m kidsar.vision.models fetch"
            )
        opts = ort.SessionOptions()
        if threads:
            opts.intra_op_num_threads = threads
        if not providers:
            # OpenVINO (Intel CPU/iGPU, the NUC) is ~1.7x faster than the default CPU provider:
            # 16 vs 28 ms per 720p frame on a test Xeon. Used when onnxruntime-openvino is installed.
            available = ort.get_available_providers()
            providers = [p for p in ("OpenVINOExecutionProvider", "CPUExecutionProvider") if p in available]
        self.session = ort.InferenceSession(str(path), sess_options=opts, providers=list(providers))
        self.providers = self.session.get_providers()
        inp = self.session.get_inputs()[0]
        self.input_name = inp.name
        _, _, self.in_h, self.in_w = (int(d) for d in inp.shape)
        out_shape = self.session.get_outputs()[0].shape
        if out_shape[1] == 5 + 3 * NUM_KEYPOINTS:
            self.end2end = False
        elif out_shape[-1] == 6 + 3 * NUM_KEYPOINTS:
            self.end2end = True
        else:
            raise ValueError(f"unexpected pose model output {out_shape}; need (1, 56, N) or (1, N, 57)")
        self.score_threshold, self.iou_threshold, self.max_people = score_threshold, iou_threshold, max_people

    # --- PoseEstimator
    def estimate(self, image: np.ndarray, t: float) -> list[Person]:
        blob, scale, pad_x, pad_y = self._letterbox(image)
        out = self.session.run(None, {self.input_name: blob})[0][0]
        if getattr(self, "end2end", False):
            return self._decode(to_rows(out), image.shape[1], image.shape[0], scale, pad_x, pad_y, nms_needed=False)
        return self._decode(out.T, image.shape[1], image.shape[0], scale, pad_x, pad_y)  # (N, 56)

    # --- internals
    def _letterbox(self, image: np.ndarray) -> tuple[np.ndarray, float, float, float]:
        """Resize keeping aspect ratio into the model's input, pad with grey. RGB uint8 in."""
        h, w = image.shape[:2]
        scale = min(self.in_w / w, self.in_h / h)
        nw, nh = int(round(w * scale)), int(round(h * scale))
        resized = _resize(image, nw, nh)
        canvas = np.full((self.in_h, self.in_w, 3), 114, np.uint8)
        pad_x, pad_y = (self.in_w - nw) // 2, (self.in_h - nh) // 2
        canvas[pad_y : pad_y + nh, pad_x : pad_x + nw] = resized
        blob = canvas.transpose(2, 0, 1)[None].astype(np.float32) / 255.0
        return blob, scale, float(pad_x), float(pad_y)

    def _decode(self, out: np.ndarray, w: int, h: int, scale: float, pad_x: float, pad_y: float,
                nms_needed: bool = True) -> list[Person]:
        keep = out[:, 4] >= self.score_threshold
        out = out[keep]
        if not len(out):
            return []
        cx, cy, bw, bh = out[:, 0], out[:, 1], out[:, 2], out[:, 3]
        boxes = np.stack([cx - bw / 2, cy - bh / 2, cx + bw / 2, cy + bh / 2], axis=1)
        if nms_needed:
            order = nms(boxes, out[:, 4], self.iou_threshold)[: self.max_people]
        else:
            kps = out[:, 5:].reshape(-1, NUM_KEYPOINTS, 3)
            order = dedupe(boxes, out[:, 4], kps)[: self.max_people]
        people = []
        for i in order:
            x0, y0, x1, y1 = boxes[i]
            kp = out[i, 5:].reshape(NUM_KEYPOINTS, 3)
            kx = ((kp[:, 0] - pad_x) / scale) / w
            ky = ((kp[:, 1] - pad_y) / scale) / h
            bbox = (
                _clip01((x0 - pad_x) / scale / w), _clip01((y0 - pad_y) / scale / h),
                _clip01((x1 - pad_x) / scale / w), _clip01((y1 - pad_y) / scale / h),
            )
            people.append(Person(
                id=0,
                score=float(out[i, 4]),
                bbox=bbox,
                keypoints=[Keypoint(float(x), float(y), float(c)) for x, y, c in zip(kx, ky, kp[:, 2])],
            ))
        return people


def to_rows(e2e: np.ndarray) -> np.ndarray:
    """End-to-end rows (N, 57) x0 y0 x1 y1 score cls kps -> the (N, 56) cx cy w h score kps layout."""
    x0, y0, x1, y1 = e2e[:, 0], e2e[:, 1], e2e[:, 2], e2e[:, 3]
    box = np.stack([(x0 + x1) / 2, (y0 + y1) / 2, x1 - x0, y1 - y0], axis=1)
    return np.concatenate([box, e2e[:, 4:5], e2e[:, 6:]], axis=1)


def nms(boxes: np.ndarray, scores: np.ndarray, iou_threshold: float) -> list[int]:
    """Greedy non-maximum suppression. boxes (N, 4) x0 y0 x1 y1; returns kept indices, best first."""
    order = list(np.argsort(-scores))
    keep: list[int] = []
    while order:
        i = order.pop(0)
        keep.append(int(i))
        if not order:
            break
        rest = np.array(order)
        ious = iou(boxes[i], boxes[rest])
        order = [int(j) for j, o in zip(rest, ious) if o < iou_threshold]
    return keep


def dedupe(boxes: np.ndarray, scores: np.ndarray, kps: np.ndarray, iou_threshold: float = 0.6,
           kp_threshold: float = 0.15, kp_conf: float = 0.5) -> list[int]:
    """Drop detections that are the same person as a better one: boxes overlap (IoU above
    iou_threshold) AND the confident keypoints sit in the same places (mean distance under
    kp_threshold x box height). Box overlap alone is not enough: a baby on a parent's lap has a box
    inside the parent's, but their keypoints are elsewhere. Returns kept indices, best first."""
    order = [int(i) for i in np.argsort(-scores)]
    keep: list[int] = []
    for i in order:
        dup = False
        for k in keep:
            if iou(boxes[k], boxes[i:i + 1])[0] <= iou_threshold:
                continue
            both = (kps[k, :, 2] >= kp_conf) & (kps[i, :, 2] >= kp_conf)
            if both.sum() < 3:
                dup = True  # boxes agree and too little pose to tell them apart
                break
            d = np.linalg.norm(kps[k, both, :2] - kps[i, both, :2], axis=1).mean()
            if d < kp_threshold * max(boxes[k, 3] - boxes[k, 1], boxes[i, 3] - boxes[i, 1], 1e-6):
                dup = True
                break
        if not dup:
            keep.append(i)
    return keep


def iou(box: np.ndarray, boxes: np.ndarray) -> np.ndarray:
    x0 = np.maximum(box[0], boxes[:, 0]); y0 = np.maximum(box[1], boxes[:, 1])
    x1 = np.minimum(box[2], boxes[:, 2]); y1 = np.minimum(box[3], boxes[:, 3])
    inter = np.clip(x1 - x0, 0, None) * np.clip(y1 - y0, 0, None)
    area = (box[2] - box[0]) * (box[3] - box[1])
    areas = (boxes[:, 2] - boxes[:, 0]) * (boxes[:, 3] - boxes[:, 1])
    return inter / np.maximum(area + areas - inter, 1e-9)


def _clip01(v: float) -> float:
    return float(min(1.0, max(0.0, v)))


def _resize(image: np.ndarray, w: int, h: int) -> np.ndarray:
    try:
        import cv2

        return cv2.resize(image, (w, h), interpolation=cv2.INTER_LINEAR)
    except ImportError:  # Pillow fallback (slower, fine for tests)
        from PIL import Image

        return np.asarray(Image.fromarray(image).resize((w, h), Image.BILINEAR))
