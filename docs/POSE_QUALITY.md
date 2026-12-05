# Pose model quality: YOLO11n-pose vs YOLO26n-pose

`python -m kidsar.tools.pose_compare` measures how good a pose model's output is for the game:
accuracy, missed people, false people and jitter. Speed is a separate tool,
`kidsar.tools.pose_bench` (docs/POSE_BENCHMARK.md). Every model runs through the game's own
`YoloPose` code (same letterbox, decoder and thresholds), so the numbers are what the game would see.

## Setup

```bash
cd backend && pip install -e '.[pose,export,compare]'
python -m kidsar.vision.models fetch                         # models/yolo11n-pose.onnx (game default)
python -m kidsar.vision.models fetch --model yolo26n-pose    # models/yolo26n-pose.onnx (NMS-free export)
```

COCO val2017 (images + `person_keypoints_val2017.json`, ~800 MB) is on Ultralytics' GitHub
releases: `coco2017val.zip` and `coco2017labels-pose.zip` from
`https://github.com/ultralytics/assets/releases/download/v0.0.0/`. Arrange it as
`DIR/images/val2017/*.jpg` and `DIR/annotations/person_keypoints_val2017.json`.

## Commands

```bash
M="../models/yolo11n-pose.onnx ../models/yolo26n-pose.onnx"
python -m kidsar.tools.pose_compare coco  --models $M --coco DIR            # 20-40 min on a 4-core CPU
python -m kidsar.tools.pose_compare synth --models $M --coco DIR --clips 16 --seconds 6 --render out/
python -m kidsar.tools.pose_compare video --models $M kids.mp4 --render kids_side_by_side.mp4
```

- **coco**: standard COCO keypoint AP, plus a "game view" at the game's thresholds (person score
  0.35, at most 6 people) on people who look like kids in front of the TV (large in the frame, at
  least 10 labelled keypoints): % missed, false people per 100 images, median error per body part,
  and a sweep of the score threshold.
- **synth**: party-like COCO photos (1-4 large, fully labelled people) turned into 30 fps 720p
  clips with a slow pan and zoom, sub-pixel camera shake, sensor noise and JPEG, so the true
  keypoints are known in every frame. The model runs at 15 fps like the game. Jitter is how far a
  keypoint's error moves between two model frames, as % of body height, before and after the
  game's tracker smoothing. The people in a photo don't move their limbs, so this measures a kid
  standing still (the "shaking costume" case), not fast motion.
- **video**: any clip, no ground truth. People per frame, how often the count flickers, and raw
  keypoint jitter. Use it on a recording of the real kids.

## Results (2026-12-05, cloud Xeon CPU, onnxruntime, input 384x640)

`yolo26n-pose-e2e` is the NMS-free export (what `fetch --model yolo26n-pose` writes);
`yolo26n-pose-nms` is the same weights exported with `end2end=False` and NMS done in `YoloPose`.

**COCO val2017, 5,000 images**

| model | AP | AP50 | AP large | AR | missed big people % | false people /100 img | mean OKS |
|---|---|---|---|---|---|---|---|
| yolo11n-pose (game today) | 45.5 | 75.7 | 58.8 | 52.8 | 5.8 | 12.0 | 0.863 |
| yolo26n-pose-nms | 51.8 | 78.1 | 66.8 | 57.9 | 5.2 | 9.0 | 0.893 |
| yolo26n-pose-e2e | **51.9** | 77.7 | **67.0** | **58.9** | **5.0** | **7.2** | **0.893** |

Median keypoint error, % of body height (game thresholds, big people):

| model | head | shoulders | elbows | wrists | hips | knees | ankles |
|---|---|---|---|---|---|---|---|
| yolo11n-pose | 0.9 | 2.4 | 2.7 | 2.7 | 3.6 | 3.4 | 3.7 |
| yolo26n-pose-e2e | 0.8 | 1.9 | 2.1 | 2.2 | 3.1 | 2.4 | 2.4 |

Score threshold sweep, missed big people % / false people per 100 images:

| model | 0.2 | 0.25 | 0.3 | 0.35 (game) | 0.4 | 0.5 |
|---|---|---|---|---|---|---|
| yolo11n-pose | 5.4 / 23.0 | 5.5 / 18.0 | 5.6 / 14.6 | 5.8 / 12.0 | 6.0 / 9.6 | 6.9 / 6.1 |
| yolo26n-pose-e2e | 4.5 / 14.2 | 4.6 / 11.2 | 4.9 / 8.8 | 5.0 / 7.2 | 5.3 / 6.1 | 6.4 / 4.1 |

Most "missed" people are in group photos with more than 6 people (the game's cap) or heavy
overlap; with 1-4 people (below) misses are rare for both.

**Ground-truth clips, 16 clips x 6 s, model at 15 fps**

| model | missed % | mean OKS | raw jitter median / p90 | after tracker median / p90 | keypoint flicker % |
|---|---|---|---|---|---|
| yolo11n-pose | 4.4 | 0.885 | 0.38 / 1.57 | 0.24 / 0.64 | 0.1 |
| yolo26n-pose-e2e | 4.0 | 0.910 | **0.26 / 0.95** | **0.20 / 0.50** | 0.3 |

Raw jitter median by body part (% of body height):

| model | head | shoulders | elbows | wrists | hips | knees | ankles |
|---|---|---|---|---|---|---|---|
| yolo11n-pose | 0.19 | 0.31 | 0.48 | 0.60 | 0.44 | 0.57 | 0.72 |
| yolo26n-pose-e2e | 0.14 | 0.21 | 0.31 | 0.35 | 0.32 | 0.39 | 0.51 |

For a kid 500 px tall on the 720p TV image, YOLO11n's p90 raw jump between model frames is ~8 px
and YOLO26n's ~5 px; after smoothing ~3 px vs ~2.5 px.

## Reading it

- YOLO26n-pose is better on every quality measure here: +6.4 AP (close to Ultralytics' published
  +7), 20-35% less keypoint error on the body (shoulders to ankles), about a third less raw jitter (wrists and ankles most, where hats,
  gloves and shoes sit), and 40% fewer false people at the same threshold.
- Use the NMS-free (`e2e`) export: same accuracy, fewer false people, and no NMS step.
- The tracker's smoothing already hides much of YOLO11n's jitter, so the visible difference on a
  still kid is smaller than the raw numbers. Where it shows most is fast arms and legs, which these
  clips don't cover; a short clip of the kids through `pose_compare video` would settle that.
- Speed is not a cost: on the same cloud CPU (onnxruntime CPU provider, 720p frame, end to end
  in `YoloPose`) YOLO26n-e2e took 20.6 ms vs 26.5 ms for YOLO11n (p50). The NUC numbers come from
  `pose_bench`.
- Not covered: real children (COCO is mostly adults), the OAK camera's image, the living room's
  light, and speed on the NUC (run `pose_bench` with `--models yolo11n-pose yolo26n-pose`).
- Switching is one setting: `KIDSAR_POSE_MODEL=models/yolo26n-pose.onnx`. Both models are
  AGPL-3.0 (Ultralytics), so the license doesn't change.
