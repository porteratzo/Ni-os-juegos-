#!/usr/bin/env bash
# Build models/yolo26n-pose.onnx once, in a throwaway venv, without touching the game's venv.
#
#     scripts/build-pose-model.sh          # as your normal user, no sudo; about 2 minutes
#
# Why a separate venv: the export needs ultralytics + PyTorch. From plain PyPI that pulls the CUDA
# build of PyTorch (~5 GB) into whatever venv you install it in. Here we use the CPU-only build
# (~1 GB) in /tmp, so the game's venv (/opt/kidsar/venv-game) stays small and its OpenVINO
# runtime is not disturbed. Afterwards: sudo systemctl restart kidsar
set -euo pipefail
REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
VENV="${KIDSAR_EXPORT_VENV:-/tmp/kidsar-export-venv}"
OUT="$REPO/models/yolo26n-pose.onnx"

if [ -f "$OUT" ]; then echo "$OUT already exists; delete it first to rebuild."; exit 0; fi
[ -x "$VENV/bin/python" ] || python3 -m venv "$VENV"
"$VENV/bin/pip" install -q --upgrade pip
"$VENV/bin/pip" install -q torch torchvision --index-url https://download.pytorch.org/whl/cpu \
    || echo "warning: CPU-only PyTorch not reachable; using the default (bigger) build from PyPI"
"$VENV/bin/pip" install -q -e "$REPO/backend[export]"
(cd "$REPO/backend" && "$VENV/bin/python" -m kidsar.vision.models fetch)
[ -f "$OUT" ] || { echo "ERROR: export finished but $OUT is missing" >&2; exit 1; }
echo "Built $OUT. Now: sudo systemctl restart kidsar   (you can delete $VENV)"
