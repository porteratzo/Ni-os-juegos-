"""Pose model files: where they live and how to get them.

    python -m kidsar.vision.models fetch          # -> models/yolo26n-pose.onnx (the game's default, D22)
    python -m kidsar.vision.models fetch --imgsz 320 640
    python -m kidsar.vision.models fetch --model yolo11n-pose   # -> models/yolo11n-pose.onnx (the previous default)

The weights are Ultralytics YOLO26n-pose (and YOLO11n-pose), AGPL-3.0, which is why this project is AGPL-3.0 too
(see LICENSE). Swapping to a permissively licensed model only touches vision/. They are downloaded as a PyTorch
file and exported once to ONNX, which needs the `export` extra (ultralytics + torch, ~1 GB) on
whatever machine runs this; copy the resulting .onnx to the NUC if you'd rather not install torch
there. The vision service itself only needs onnxruntime.
"""

from __future__ import annotations

import argparse
import hashlib
import shutil
import sys
import tempfile
import urllib.request
from pathlib import Path

MODELS_DIR = Path(__file__).resolve().parents[3] / "models"
DEFAULT_MODEL_NAME = "yolo26n-pose"  # D22 (2026-12-05): better than YOLO11n on every measure in docs/POSE_QUALITY.md
DEFAULT_MODEL = MODELS_DIR / f"{DEFAULT_MODEL_NAME}.onnx"

# name -> (weights URL, sha256). The game's default is YOLO26n-pose (D22); YOLO11n-pose stays
# available with KIDSAR_POSE_MODEL. YOLO26's export is NMS-free ("end-to-end", output (1, 300, 57)),
# which YoloPose reads as well as YOLO11's (1, 56, N).
WEIGHTS = {
    "yolo11n-pose": ("https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n-pose.pt",
                     "869e83fcdffdc7371fa4e34cd8e51c838cc729571d1635e5141e3075e9319dc0"),
    "yolo26n-pose": ("https://github.com/ultralytics/assets/releases/download/v8.4.0/yolo26n-pose.pt",
                     "eb3bb8268828aeaf515cec23a4bfafd793944a86fe9af94ba7823609c14522a9"),
}
PT_URL, PT_SHA256 = WEIGHTS["yolo11n-pose"]


def fetch(dest: Path = DEFAULT_MODEL, imgsz: tuple[int, int] = (384, 640), force: bool = False,
          model: str = DEFAULT_MODEL_NAME) -> Path:
    """Download the PyTorch weights, verify them, export to ONNX at `imgsz` (h, w)."""
    url, sha = WEIGHTS[model]
    if dest.exists() and not force:
        print(f"{dest} already exists (use --force to rebuild)")
        return dest
    try:
        from ultralytics import YOLO
    except ImportError:
        sys.exit("Exporting needs ultralytics: pip install -e '.[export]' (or copy a .onnx into models/)")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        pt = Path(tmp) / f"{model}.pt"
        print(f"downloading {url}")
        urllib.request.urlretrieve(url, pt)
        digest = hashlib.sha256(pt.read_bytes()).hexdigest()
        if digest != sha:
            sys.exit(f"checksum mismatch for {pt.name}: {digest}")
        # YOLO26: ask for the NMS-free head explicitly (the plain ONNX export falls back to the
        # one-to-many head, which needs NMS and let through more false people in tools/pose_compare).
        extra = {"end2end": True} if model.startswith("yolo26") else {}
        onnx = Path(YOLO(str(pt)).export(format="onnx", imgsz=list(imgsz), opset=17, simplify=True, **extra))
        shutil.move(str(onnx), dest)
    print(f"wrote {dest}")
    return dest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="download and export the pose model")
    f.add_argument("--model", choices=sorted(WEIGHTS), default=DEFAULT_MODEL_NAME)
    f.add_argument("--dest", type=Path, help="default: models/<model>.onnx")
    f.add_argument("--imgsz", type=int, nargs=2, default=(384, 640), metavar=("H", "W"),
                   help="model input size; 384x640 fits 16:9 video (default)")
    f.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.cmd == "fetch":
        fetch(a.dest or MODELS_DIR / f"{a.model}.onnx", tuple(a.imgsz), a.force, a.model)


if __name__ == "__main__":
    main()
