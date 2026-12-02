"""Pose model files: where they live and how to get them.

    python -m kidsar.vision.models fetch          # -> models/yolo11n-pose.onnx
    python -m kidsar.vision.models fetch --imgsz 320 640

The weights are Ultralytics YOLO11n-pose, AGPL-3.0, which is why this project is AGPL-3.0 too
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
DEFAULT_MODEL = MODELS_DIR / "yolo11n-pose.onnx"

PT_URL = "https://github.com/ultralytics/assets/releases/download/v8.3.0/yolo11n-pose.pt"
PT_SHA256 = "869e83fcdffdc7371fa4e34cd8e51c838cc729571d1635e5141e3075e9319dc0"


def fetch(dest: Path = DEFAULT_MODEL, imgsz: tuple[int, int] = (384, 640), force: bool = False) -> Path:
    """Download the PyTorch weights, verify them, export to ONNX at `imgsz` (h, w)."""
    if dest.exists() and not force:
        print(f"{dest} already exists (use --force to rebuild)")
        return dest
    try:
        from ultralytics import YOLO
    except ImportError:
        sys.exit("Exporting needs ultralytics: pip install -e '.[export]' (or copy a .onnx into models/)")
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        pt = Path(tmp) / "yolo11n-pose.pt"
        print(f"downloading {PT_URL}")
        urllib.request.urlretrieve(PT_URL, pt)
        digest = hashlib.sha256(pt.read_bytes()).hexdigest()
        if digest != PT_SHA256:
            sys.exit(f"checksum mismatch for {pt.name}: {digest}")
        onnx = Path(YOLO(str(pt)).export(format="onnx", imgsz=list(imgsz), opset=17, simplify=True))
        shutil.move(str(onnx), dest)
    print(f"wrote {dest}")
    return dest


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="download and export the pose model")
    f.add_argument("--dest", type=Path, default=DEFAULT_MODEL)
    f.add_argument("--imgsz", type=int, nargs=2, default=(384, 640), metavar=("H", "W"),
                   help="model input size; 384x640 fits 16:9 video (default)")
    f.add_argument("--force", action="store_true")
    a = ap.parse_args()
    if a.cmd == "fetch":
        fetch(a.dest, tuple(a.imgsz), a.force)


if __name__ == "__main__":
    main()
