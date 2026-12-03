# Pose benchmark: CPU vs GPU vs NPU on the NUC, and pose on the OAK camera

Two tools, both ready to run when the Lunar Lake NUC (Core Ultra 200V) arrives:

| Tool | Answers |
|---|---|
| `python -m kidsar.tools.pose_bench` | Which model, precision and device to use on the NUC, and does the game loop hold 30 fps with a 15 fps model + gliding? |
| `python -m kidsar.tools.oak_pose_bench` | Could the OAK camera run pose itself and leave the NUC idle? |

The game setting being tested is the chosen one: **camera 30 fps, model 15 fps, costumes glide between
the last two model results.** A 15 fps model gets ~66 ms per result, which is why the benchmark also
includes the bigger s and m models: on the iGPU they may fit and buy accuracy.

## 1. NUC: `pose_bench`

### Setup (once)

```bash
cd backend
pip install -e '.[bench]'                 # openvino, nncf, ultralytics (export only), opencv
pip install onnxruntime-openvino          # optional: also test the runtime the game uses today (--runtimes ort)
python -c "import openvino as ov; print(ov.Core().available_devices)"   # want ['CPU', 'GPU', 'NPU']
```

If GPU or NPU is missing from that list, the drivers are missing, not the benchmark: the iGPU needs
Intel's compute runtime (Level Zero / OpenCL, `intel-opencl-icd` and `libze1` on Ubuntu 24.04) and the
NPU needs the Intel NPU driver (github.com/intel/linux-npu-driver), and the user needs to be in the
`render` group. Missing devices are skipped and shown as "no device" in the table.

```bash
python -m kidsar.tools.pose_bench prepare
```

Downloads YOLO26 pose in n/s/m sizes (add `--models yolo11n-pose ...` for YOLO11) and exports each one with a **fixed 384x640 input**
(static shapes: the NPU requires them, and that is the game's input size) to:

- OpenVINO IR FP16
- OpenVINO IR INT8 (post-training quantization with NNCF; calibration set `--calib-data`, default
  `coco8-pose.yaml`, which is only a handful of images: see the kp diff column, and recalibrate with
  frames from the party room if INT8 looks off)
- ONNX FP32 (for `--runtimes ort`)

Files go to `models/bench/` (git-ignored). Prepare can run on any machine; copy `models/bench/` over.
YOLO26 is exported with its default one-to-many head, so its output is the same (1, 56, N) as YOLO11
and both go through the game's own decode/NMS code.

### Run

```bash
python -m kidsar.tools.pose_bench run --clip party.mp4
```

Use a clip with kids in it (people affect decode/NMS time and the accuracy check); without `--clip` it
uses Ultralytics' bus.jpg sample. `--start 12` picks where in the clip the 20 s begin.

Each setting gets a 10 s warmup (`--warmup-seconds`) and then 20 s of the clip through the game loop
(`--seconds`), about 32 s with compiling. The default is YOLO26 n/s/m x FP16/INT8 x CPU/GPU/NPU = 18
settings, **about 10 minutes**; the tool prints its estimate at the start. Narrow or widen it with e.g.
`--models yolo26n-pose yolo26s-pose --devices GPU NPU --precisions int8` (2 settings, ~1 min), add YOLO11
with `--models yolo11n-pose yolo26n-pose ...`, or add `--e2e-modes threaded inline` to also time the
model inside the loop (doubles the measuring part).

Results: `bench-results/<host>-<time>/summary.md` (tables below), `results.csv`, `results.json`.
Commit the summary if you want it next to the code.

### What the tables mean

**Model latency** (one row per model x precision x device):

- compile s: first load. The GPU and NPU compile slowly the first time; OpenVINO caches the result in
  `models/bench/_cache` (use `--no-cache` to measure a cold start, which is what a boot costs).
- infer mean / p50 / p95 / p99: the model alone, every inference of the 20 s game-loop run (~300 at
  15 fps), so it is measured under the game's real load, not back-to-back. total: + letterbox (pre) + decode/NMS (post), i.e.
  what one pose result costs the game.
- max model fps: 1000 / total mean.
- people, kp diff px: people found, and mean keypoint distance from the CPU FP16 result of the same
  model in pixels of a 1280x720 frame. FP16 on GPU/NPU should be ~0-1 px; INT8 a few px. A large
  number means that build is fast but wrong.
- fits 15 fps: total p95 under 66.7 ms.

**End-to-end game loop** (the same 20 s run: 30 fps camera, 15 fps model + gliding). It drives the game's own
`PoseScheduler` (`kidsar/timing.py`) in real time: per camera frame, capture (JPEG decode, as frames
arrive from Redis) -> scheduler; on model slots pose + tracker; every frame the scheduler releases is
drawn and JPEG-encoded.

- **threaded**: the model runs in its own thread, exactly like `kidsar/pipeline.py` does at a lower
  model rate. This is the row that matters. **inline**: the model inside the loop, for comparison (only with `--e2e-modes threaded inline`).
- plan ms: the glide delay (video and costumes shown this far behind live; the game's default is one
  model interval, 67 ms at 15 fps). shown p50/p95: the delay that really happened.
- **stalled**: frames that went out more than one camera frame later than planned. The glide waits for
  the next model result, so a slow result shows up as a hitch of the whole picture. Want 0. If a
  device stalls, try a longer `--glide-delay-ms` (more lag, no hitches) or a smaller model.
- dropped slots: model slots skipped because the model was still busy (it can't keep 15 fps).
- result age p95: frame arrival -> tracked result ready. For a stall-free glide at the default delay,
  this needs to stay under about 67 ms + 33 ms.
- loop late: camera frames the loop picked up more than half a frame (17 ms) after they arrived,
  i.e. the loop itself is falling behind.
- draw and encode are a server-side stand-in (skeletons drawn with OpenCV, frame re-encoded); in the
  game the browser draws costumes and the camera JPEG passes through, so real frames are cheaper.

### What to expect (published numbers, not ours)

From the research doc ([Pose models on Lunar Lake](https://claude.ai/artifact/UcMXPSH43GMp5MsM8rhQ7p)):
Ultralytics' Core Ultra 7 258V numbers for YOLO26n *detection* put the Arc iGPU at ~3.3 ms, the CPU
~17 ms and the NPU ~24 ms. Pose costs about the same as detection. On the 4-core cloud Xeon used for
development (full table: [bench-results/example-cloud-xeon-4core](../bench-results/example-cloud-xeon-4core/summary.md)),
measured inside the game loop, the n models take ~14-15 ms per inference on CPU with native OpenVINO,
s ~23-25 ms, m ~39-45 ms; onnxruntime's OpenVINO provider (today's game path) is 1.4-3x slower than
native OpenVINO for the same model. n and s hold the 15 fps glide with almost no stalls there; m
stalls on 3-19% of frames, so m is a GPU-only option. That run (18 settings) took 9.3 minutes.

Accuracy of the candidates (COCO keypoints mAP50-95 at 640, Ultralytics): YOLO26n 57.2, YOLO26s 63.0,
YOLO26m 68.8 ([docs.ultralytics.com/tasks/pose](https://docs.ultralytics.com/tasks/pose)); YOLO11n 50.0,
YOLO11s 58.9, YOLO11m 64.9.

### Switching the game to the winner

Today the game runs ONNX on onnxruntime's OpenVINO provider, which defaults to the CPU. Using the GPU
or NPU means passing `device_type` (the `ort` runtime rows show exactly that path), or moving to the
native OpenVINO API (the `openvino` rows). Pick from the table, then change `kidsar/vision/`.

## 2. OAK camera: can it run pose itself?

**Yes.** Our camera is an OAK with an RVC2 (Myriad X) chip, PoE. Luxonis ships ready-made YOLO pose
models for RVC2 in their model zoo, run fully on the camera, multi-person, 17 COCO keypoints:

| Model (Luxonis zoo) | Input | RVC2 (FP16) | RVC4 | Source |
|---|---|---|---|---|
| YOLO26n pose | 512x288 | 29.8 inf/s | 488 inf/s (FP16) | [model page](https://models.luxonis.com/luxonis/yolo26-nano-pose-estimation/aim_X5J1AsFjTrjBo8H9v7ATpi) |
| YOLO26n pose | 512x384 | 24.0 inf/s | 434 inf/s (FP16) | same |
| YOLOv8n pose | 512x288 | 33.2 inf/s | 596 inf/s (INT8) | [model page](https://models.luxonis.com/luxonis/yolov8-nano-pose-estimation/12acd8d7-25c0-4a07-9dff-ab8c5fcae7b1) |

These are Luxonis' throughput numbers (DepthAI v3, 2 inference threads), not latency. They are
AGPL-3.0, like the weights we already use. 512x288 is exactly 16:9, the same shape as our 720p video,
so keypoints map straight onto the video frame.

**Converting our own model** (e.g. YOLO26s-pose, or a fine-tuned one): Luxonis HubAI converts YOLO `.pt`
files, including pose, for RVC2 and RVC4 (`hubai convert RVC2 --path yolo26s-pose.pt`, or the Python
SDK), producing an NN archive the tool above loads with `--models path/to/model.tar.xz`
([HubAI conversion](https://docs.luxonis.com/software-v3/ai-inference/conversion/rvc-conversion/online/hubai)).
The older web converter (tools.luxonis.com) covers YOLOv5 to v11 for RVC2/RVC3 and is marked legacy
([docs](https://docs.luxonis.com/software-v3/ai-inference/conversion/rvc-conversion/online/yolo)); blobconverter is legacy too.
Under the hood RVC2 runs OpenVINO IR compiled to a blob, so this is the same model family as on the NUC.
Bigger models will be much slower on the Myriad X: an s model has ~3x the compute of n, so expect
roughly 8-10 inf/s on RVC2 (our estimate, not measured), below the 15 fps target.

### How it would fit Juegos

- The model at 15 fps is well inside RVC2's ~24-30 inf/s, and the NUC would only run the tracker and
  gliding (~0.5 ms per frame).
- The `my_depthai` broker would need to add the NN node and publish people + keypoints next to each
  frame in Redis, stamped with the frame's capture timestamp, so the game can pair them. That is a
  wire-format addition in tep-shared and a new `PoseEstimator` in Juegos that reads them instead of
  running a model. The tracker, gliding and costumes stay as they are.
- Things to check with `oak_pose_bench`: the latency (capture to result on the host), and whether the
  720p game video still holds 30 fps with the model running (`--with-video`), since the same chip
  also drives the video stream.
- Trade-off: we'd be limited to n-size models at 512x288/384 (lower accuracy than the NUC GPU could
  afford), in exchange for an idle NUC.

### Run

```bash
pip install -e '.[oak]'          # depthai v3 + depthai-nodes
# stop my_depthai first: only one host can drive the camera at a time
python -m kidsar.tools.oak_pose_bench --ip <camera ip> --fps 30 --with-video
python -m kidsar.tools.oak_pose_bench --ip <camera ip> --fps 15 --with-video --models luxonis/yolo26-nano-pose-estimation:coco-512x288
```

`--fps 30` finds the model's ceiling; `--fps 15` is the game setting. Results go to
`bench-results/oak-<time>/`. Not tested against real hardware yet (no camera in the dev environment).
