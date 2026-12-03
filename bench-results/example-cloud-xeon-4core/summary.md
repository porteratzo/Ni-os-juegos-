# Pose benchmark, vm, 2026-12-03T15:35:29

- OpenVINO 2026.5.0-23836-f36b4c17f38-releases/2026/5; devices: CPU = Intel(R) Xeon(R) Processor @ 2.30GHz
- onnxruntime 1.24.1 ['OpenVINOExecutionProvider', 'CPUExecutionProvider']
- input 384x640 (static), frames from bus.jpg sample, 10 s warmup + 20 s measured per setting, hint LATENCY
- total = letterbox + inference + decode/NMS. Budgets: 66.7 ms per model result at 15 fps, 33.3 ms per camera frame at 30 fps.
- kp diff = mean keypoint distance from the CPU FP16 result of the same model, px at 1280x720.

## Model latency (ms)

| model | prec | device | runtime | compile s | infer mean | p50 | p95 | p99 | total p50 | total p95 | max model fps | people | kp diff px | fits 15 fps |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| yolo11n-pose | fp16 | CPU | openvino | 0.2 | 14.2 | 13.5 | 20.2 | 24.0 | 15.7 | 22.4 | 61 | 3.0 | 0.0 | yes |
| yolo11n-pose | int8 | CPU | openvino | 0.4 | 17.7 | 17.2 | 22.3 | 25.1 | 19.6 | 25.1 | 50 | 3.0 | 3.8 | yes |
| yolo11n-pose | fp32 | CPU | ort | 1.4 | 23.8 | 23.3 | 32.8 | 37.8 | 25.8 | 35.3 | 38 | 3.0 | 0.3 | yes |
| yolo26n-pose | fp16 | CPU | openvino | 0.1 | 14.9 | 14.6 | 19.1 | 22.1 | 16.8 | 21.5 | 58 | 3.0 | 0.0 | yes |
| yolo26n-pose | int8 | CPU | openvino | 0.5 | 17.5 | 16.8 | 23.8 | 26.0 | 19.1 | 26.2 | 50 | 3.0 | 3.3 | yes |
| yolo26n-pose | fp32 | CPU | ort | 0.5 | 21.3 | 20.3 | 31.7 | 35.9 | 22.6 | 34.0 | 43 | 3.0 | 0.3 | yes |
| yolo11s-pose | fp16 | CPU | openvino | 0.2 | 25.6 | 24.2 | 38.1 | 42.1 | 26.6 | 40.8 | 36 | 3.0 | 0.0 | yes |
| yolo11s-pose | int8 | CPU | openvino | 0.5 | 23.9 | 23.0 | 32.5 | 37.0 | 25.4 | 35.0 | 38 | 3.0 | 2.6 | yes |
| yolo11s-pose | fp32 | CPU | ort | 0.7 | 48.3 | 47.2 | 61.0 | 69.9 | 49.6 | 63.2 | 20 | 3.0 | 0.3 | yes |
| yolo26s-pose | fp16 | CPU | openvino | 0.2 | 23.7 | 22.9 | 32.8 | 39.3 | 25.1 | 35.2 | 39 | 3.0 | 0.0 | yes |
| yolo26s-pose | int8 | CPU | openvino | 0.6 | 24.3 | 23.4 | 33.3 | 38.9 | 25.5 | 35.8 | 38 | 3.0 | 3.9 | yes |
| yolo26s-pose | fp32 | CPU | ort | 0.4 | 48.2 | 45.4 | 69.7 | 82.0 | 47.5 | 71.9 | 20 | 3.0 | 0.2 | no |
| yolo11m-pose | fp16 | CPU | openvino | 0.2 | 42.0 | 40.4 | 58.3 | 71.8 | 42.7 | 60.7 | 23 | 4.0 | 0.0 | yes |
| yolo11m-pose | int8 | CPU | openvino | 0.5 | 39.0 | 38.4 | 46.9 | 55.9 | 40.6 | 49.0 | 24 | 4.0 | 1.9 | yes |
| yolo11m-pose | fp32 | CPU | ort | 0.6 | 119.2 | 116.5 | 154.4 | 176.4 | 119.3 | 156.7 | 8 | 4.0 | 0.4 | no |
| yolo26m-pose | fp16 | CPU | openvino | 0.2 | 44.8 | 41.8 | 72.5 | 80.3 | 44.1 | 75.2 | 21 | 4.0 | 0.0 | no |
| yolo26m-pose | int8 | CPU | openvino | 0.7 | 40.6 | 39.2 | 50.7 | 66.4 | 41.5 | 53.5 | 23 | 4.0 | 2.2 | yes |
| yolo26m-pose | fp32 | CPU | ort | 0.6 | 129.2 | 126.5 | 167.3 | 185.8 | 128.8 | 169.6 | 8 | 4.0 | 0.8 | no |

## End-to-end game loop: camera 30 fps, model 15 fps + gliding

Drives the game's own PoseScheduler (kidsar/timing.py) in real time. Per camera frame: capture (JPEG decode), scheduler; on model slots pose + tracker; every released frame is drawn and encoded. **threaded** = model in its own thread, as kidsar/pipeline.py does; **inline** = model inside the loop.

- plan ms: glide delay (video + costumes shown this far behind live). shown p50/p95: what it really was, frame arrival -> published.
- stalled: frames published more than one camera frame later than planned (visible hitch: the glide waited for a slow model result). Want 0.
- loop late: camera frames picked up over 17 ms after they arrived (loop falling behind). dropped slots: model slots skipped because the model was busy (model can't keep 15 fps).
- result age: frame arrival -> tracked result ready.
- draw + encode are a server-side stand-in (in the game the browser draws costumes and the camera JPEG passes through), so real frames cost less than shown.

| model | prec | device | runtime | mode | plan ms | shown p50 | shown p95 | stalled | result age p95 | dropped slots | loop late | inline model frame p95 | capture p50 | pose p50 | track p50 | draw p50 | encode p50 | loop busy % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| yolo11n-pose | fp16 | CPU | openvino | threaded | 67 | 76 | 81 | 0 (0%) | 28.1 | 0 | 0 (0%) | – | 3.4 | 15.7 | 0.54 | 3.6 | 3.6 | 35 |
| yolo11n-pose | int8 | CPU | openvino | threaded | 67 | 77 | 83 | 0 (0%) | 30.6 | 0 | 0 (0%) | – | 3.5 | 19.6 | 0.62 | 3.9 | 4.0 | 37 |
| yolo11n-pose | fp32 | CPU | ort | threaded | 67 | 78 | 101 | 32 (5%) | 40.6 | 0 | 2 (0%) | – | 3.9 | 25.8 | 0.70 | 4.3 | 4.1 | 37 |
| yolo26n-pose | fp16 | CPU | openvino | threaded | 67 | 77 | 82 | 0 (0%) | 26.3 | 0 | 0 (0%) | – | 3.7 | 16.8 | 0.55 | 4.0 | 4.0 | 37 |
| yolo26n-pose | int8 | CPU | openvino | threaded | 67 | 77 | 88 | 3 (0%) | 31.0 | 0 | 2 (0%) | – | 3.5 | 19.1 | 0.62 | 3.8 | 3.9 | 36 |
| yolo26n-pose | fp32 | CPU | ort | threaded | 67 | 76 | 81 | 0 (0%) | 38.2 | 0 | 1 (0%) | – | 3.2 | 22.6 | 0.52 | 3.4 | 3.6 | 33 |
| yolo11s-pose | fp16 | CPU | openvino | threaded | 67 | 77 | 88 | 1 (0%) | 45.7 | 0 | 1 (0%) | – | 3.5 | 26.6 | 0.58 | 3.8 | 4.0 | 37 |
| yolo11s-pose | int8 | CPU | openvino | threaded | 67 | 76 | 84 | 1 (0%) | 40.5 | 0 | 1 (0%) | – | 3.2 | 25.4 | 0.60 | 3.5 | 3.6 | 34 |
| yolo11s-pose | fp32 | CPU | ort | threaded | 67 | 90 | 126 | 148 (25%) | 67.6 | 16 | 0 (0%) | – | 3.3 | 49.6 | 0.58 | 3.5 | 3.7 | 35 |
| yolo26s-pose | fp16 | CPU | openvino | threaded | 67 | 77 | 85 | 3 (1%) | 39.7 | 0 | 0 (0%) | – | 3.4 | 25.1 | 0.57 | 3.6 | 3.7 | 36 |
| yolo26s-pose | int8 | CPU | openvino | threaded | 67 | 77 | 84 | 0 (0%) | 40.2 | 0 | 1 (0%) | – | 3.4 | 25.5 | 0.51 | 3.5 | 3.6 | 35 |
| yolo26s-pose | fp32 | CPU | ort | threaded | 67 | 89 | 141 | 131 (22%) | 77.1 | 20 | 5 (1%) | – | 3.2 | 47.6 | 0.50 | 3.3 | 3.5 | 32 |
| yolo11m-pose | fp16 | CPU | openvino | threaded | 67 | 83 | 111 | 54 (9%) | 65.0 | 6 | 1 (0%) | – | 3.3 | 42.7 | 0.75 | 3.5 | 3.6 | 34 |
| yolo11m-pose | int8 | CPU | openvino | threaded | 67 | 80 | 99 | 20 (3%) | 54.1 | 1 | 0 (0%) | – | 3.3 | 40.6 | 0.60 | 3.5 | 3.6 | 34 |
| yolo11m-pose | fp32 | CPU | ort | threaded | 67 | 226 | 324 | 597 (100%) | 161.7 | 173 | 84 (14%) | – | 3.2 | 119.3 | 0.66 | 3.4 | 3.1 | 33 |
| yolo26m-pose | fp16 | CPU | openvino | threaded | 67 | 87 | 141 | 112 (19%) | 81.0 | 16 | 6 (1%) | – | 3.4 | 44.2 | 0.82 | 3.6 | 3.7 | 36 |
| yolo26m-pose | int8 | CPU | openvino | threaded | 67 | 82 | 105 | 46 (8%) | 58.5 | 5 | 2 (0%) | – | 3.4 | 41.5 | 0.71 | 3.5 | 3.6 | 35 |
| yolo26m-pose | fp32 | CPU | ort | threaded | 67 | 246 | 355 | 599 (100%) | 175.0 | 182 | 83 (14%) | – | 3.2 | 128.8 | 0.64 | 3.4 | 3.0 | 32 |
