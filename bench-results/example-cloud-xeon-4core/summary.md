# Pose benchmark, vm, 2026-12-03T15:18:18

- OpenVINO 2026.5.0-23836-f36b4c17f38-releases/2026/5; devices: CPU = Intel(R) Xeon(R) Processor @ 2.30GHz
- onnxruntime 1.24.1 ['OpenVINOExecutionProvider', 'CPUExecutionProvider']
- input 384x640 (static), frames from bus.jpg sample, warmup 30, up to 300 timed runs, hint LATENCY
- total = letterbox + inference + decode/NMS. Budgets: 66.7 ms per model result at 15 fps, 33.3 ms per camera frame at 30 fps.
- kp diff = mean keypoint distance from the CPU FP16 result of the same model, px at 1280x720.

## Model latency (ms)

| model | prec | device | runtime | compile s | infer mean | p50 | p95 | p99 | total p50 | total p95 | max model fps | people | kp diff px | fits 15 fps |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| yolo11n-pose | fp16 | CPU | openvino | 0.2 | 9.9 | 9.5 | 12.0 | 19.7 | 11.3 | 14.2 | 85 | 3.0 | 0.0 | yes |
| yolo11n-pose | int8 | CPU | openvino | 0.4 | 12.2 | 11.7 | 15.2 | 18.9 | 13.8 | 17.8 | 70 | 3.0 | 3.6 | yes |
| yolo11n-pose | fp32 | CPU | ort | 0.3 | 16.0 | 15.6 | 22.1 | 25.4 | 17.4 | 24.2 | 56 | 3.0 | 0.3 | yes |
| yolo26n-pose | fp16 | CPU | openvino | 0.2 | 12.5 | 12.2 | 15.6 | 17.8 | 14.4 | 18.2 | 68 | 3.0 | 0.0 | yes |
| yolo26n-pose | int8 | CPU | openvino | 0.5 | 12.8 | 12.5 | 15.4 | 18.0 | 14.8 | 18.0 | 67 | 3.0 | 3.6 | yes |
| yolo26n-pose | fp32 | CPU | ort | 0.4 | 19.0 | 18.2 | 24.5 | 28.7 | 20.4 | 27.0 | 47 | 3.0 | 0.3 | yes |
| yolo11s-pose | fp16 | CPU | openvino | 0.2 | 19.0 | 18.1 | 24.6 | 31.5 | 20.5 | 27.2 | 47 | 3.0 | 0.0 | yes |
| yolo11s-pose | int8 | CPU | openvino | 0.4 | 19.9 | 19.2 | 24.8 | 29.9 | 21.6 | 27.3 | 45 | 3.0 | 1.9 | yes |
| yolo11s-pose | fp32 | CPU | ort | 0.4 | 41.9 | 41.3 | 55.7 | 58.0 | 43.7 | 57.9 | 23 | 3.0 | 0.3 | yes |
| yolo26s-pose | fp16 | CPU | openvino | 0.1 | 19.8 | 19.1 | 26.8 | 32.6 | 21.4 | 29.3 | 45 | 3.0 | 0.0 | yes |
| yolo26s-pose | int8 | CPU | openvino | 0.4 | 19.2 | 19.0 | 23.3 | 28.5 | 21.0 | 25.6 | 47 | 3.0 | 3.8 | yes |
| yolo26s-pose | fp32 | CPU | ort | 0.5 | 46.4 | 44.9 | 59.1 | 65.4 | 47.5 | 61.8 | 20 | 3.0 | 0.3 | yes |
| yolo11m-pose | fp16 | CPU | openvino | 0.1 | 37.1 | 36.0 | 54.4 | 55.8 | 38.6 | 56.9 | 25 | 4.0 | 0.0 | yes |
| yolo11m-pose | int8 | CPU | openvino | 0.5 | 35.3 | 33.7 | 50.8 | 58.3 | 36.2 | 53.5 | 27 | 4.0 | 1.9 | yes |
| yolo11m-pose | fp32 | CPU | ort | 0.7 | 115.6 | 112.7 | 158.2 | 167.2 | 115.0 | 161.4 | 8 | 4.0 | 0.3 | no |
| yolo26m-pose | fp16 | CPU | openvino | 0.2 | 33.9 | 32.9 | 45.9 | 56.8 | 35.2 | 48.2 | 28 | 4.0 | 0.0 | yes |
| yolo26m-pose | int8 | CPU | openvino | 0.6 | 35.7 | 34.5 | 47.1 | 56.2 | 36.7 | 50.1 | 26 | 4.0 | 2.7 | yes |
| yolo26m-pose | fp32 | CPU | ort | 0.5 | 112.4 | 110.3 | 155.1 | 161.0 | 112.7 | 157.1 | 9 | 4.0 | 0.2 | no |

## End-to-end game loop: camera 30 fps, model 15 fps + gliding

Drives the game's own PoseScheduler (kidsar/timing.py) in real time. Per camera frame: capture (JPEG decode), scheduler; on model slots pose + tracker; every released frame is drawn and encoded. **threaded** = model in its own thread, as kidsar/pipeline.py does; **inline** = model inside the loop.

- plan ms: glide delay (video + costumes shown this far behind live). shown p50/p95: what it really was, frame arrival -> published.
- stalled: frames published more than one camera frame later than planned (visible hitch: the glide waited for a slow model result). Want 0.
- loop late: camera frames picked up over 17 ms after they arrived (loop falling behind). dropped slots: model slots skipped because the model was busy (model can't keep 15 fps).
- result age: frame arrival -> tracked result ready.
- draw + encode are a server-side stand-in (in the game the browser draws costumes and the camera JPEG passes through), so real frames cost less than shown.

| model | prec | device | runtime | mode | plan ms | shown p50 | shown p95 | stalled | result age p95 | dropped slots | loop late | inline model frame p95 | capture p50 | pose p50 | track p50 | draw p50 | encode p50 | loop busy % |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| yolo11n-pose | fp16 | CPU | openvino | threaded | 67 | 76 | 80 | 0 (0%) | 27.0 | 0 | 1 (0%) | – | 3.3 | 16.5 | 0.53 | 3.6 | 3.6 | 34 |
| yolo11n-pose | fp16 | CPU | openvino | inline | 67 | 77 | 95 | 1 (0%) | 23.1 | 0 | 1 (0%) | 33.3 | 3.3 | 14.0 | 0.48 | 3.6 | 3.4 | 57 |
| yolo11n-pose | int8 | CPU | openvino | threaded | 67 | 76 | 80 | 0 (0%) | 29.5 | 0 | 0 (0%) | – | 3.2 | 17.4 | 0.46 | 3.6 | 3.6 | 34 |
| yolo11n-pose | int8 | CPU | openvino | inline | 67 | 77 | 97 | 0 (0%) | 23.7 | 0 | 0 (0%) | 32.4 | 3.8 | 15.9 | 0.65 | 4.5 | 4.1 | 62 |
| yolo11n-pose | fp32 | CPU | ort | threaded | 67 | 76 | 83 | 0 (0%) | 35.2 | 0 | 0 (0%) | – | 3.2 | 21.7 | 0.50 | 3.4 | 3.6 | 33 |
| yolo11n-pose | fp32 | CPU | ort | inline | 67 | 80 | 107 | 36 (15%) | 36.7 | 0 | 19 (8%) | 47.3 | 4.1 | 25.3 | 0.63 | 5.2 | 4.5 | 79 |
| yolo26n-pose | fp16 | CPU | openvino | threaded | 67 | 77 | 95 | 2 (1%) | 29.0 | 0 | 0 (0%) | – | 3.4 | 15.1 | 0.53 | 3.8 | 3.8 | 36 |
| yolo26n-pose | fp16 | CPU | openvino | inline | 67 | 78 | 99 | 1 (0%) | 22.6 | 0 | 1 (0%) | 33.5 | 4.1 | 15.8 | 0.65 | 5.0 | 4.4 | 64 |
| yolo26n-pose | int8 | CPU | openvino | threaded | 67 | 76 | 83 | 1 (0%) | 30.2 | 0 | 0 (0%) | – | 3.3 | 18.5 | 0.52 | 3.5 | 3.6 | 34 |
| yolo26n-pose | int8 | CPU | openvino | inline | 67 | 77 | 97 | 6 (2%) | 25.8 | 0 | 1 (0%) | 36.9 | 3.4 | 16.7 | 0.54 | 3.8 | 3.7 | 62 |
| yolo26n-pose | fp32 | CPU | ort | threaded | 67 | 77 | 86 | 1 (0%) | 42.0 | 0 | 0 (0%) | – | 3.4 | 25.2 | 0.52 | 3.6 | 3.8 | 35 |
| yolo26n-pose | fp32 | CPU | ort | inline | 67 | 79 | 104 | 25 (10%) | 35.7 | 0 | 10 (4%) | 42.2 | 3.4 | 21.8 | 0.53 | 3.6 | 3.7 | 70 |
| yolo11s-pose | fp16 | CPU | openvino | threaded | 67 | 77 | 86 | 1 (0%) | 42.9 | 0 | 1 (0%) | – | 3.5 | 25.4 | 0.54 | 3.7 | 3.9 | 37 |
| yolo11s-pose | fp16 | CPU | openvino | inline | 67 | 81 | 109 | 46 (19%) | 41.4 | 0 | 18 (8%) | 53.5 | 3.5 | 23.9 | 0.55 | 3.7 | 3.7 | 74 |
| yolo11s-pose | int8 | CPU | openvino | threaded | 67 | 78 | 91 | 1 (0%) | 46.1 | 0 | 0 (0%) | – | 3.9 | 28.4 | 0.70 | 4.4 | 4.1 | 38 |
| yolo11s-pose | int8 | CPU | openvino | inline | 67 | 79 | 106 | 30 (12%) | 34.0 | 0 | 21 (9%) | 47.7 | 3.4 | 23.2 | 0.53 | 3.9 | 3.7 | 72 |
| yolo11s-pose | fp32 | CPU | ort | threaded | 67 | 95 | 136 | 88 (37%) | 72.7 | 10 | 1 (0%) | – | 3.8 | 51.5 | 0.66 | 4.2 | 4.3 | 37 |
| yolo11s-pose | fp32 | CPU | ort | inline | 67 | 122 | 144 | 167 (70%) | 66.5 | 0 | 234 (98%) | 87.4 | 3.4 | 47.4 | 0.55 | 3.5 | 3.9 | 135 |
| yolo26s-pose | fp16 | CPU | openvino | threaded | 67 | 76 | 82 | 0 (0%) | 39.1 | 0 | 0 (0%) | – | 3.3 | 22.7 | 0.53 | 3.7 | 3.7 | 35 |
| yolo26s-pose | fp16 | CPU | openvino | inline | 67 | 78 | 105 | 25 (10%) | 37.2 | 0 | 19 (8%) | 49.7 | 3.2 | 22.1 | 0.51 | 3.5 | 3.5 | 70 |
| yolo26s-pose | int8 | CPU | openvino | threaded | 67 | 78 | 89 | 5 (2%) | 42.1 | 0 | 0 (0%) | – | 3.9 | 29.2 | 0.64 | 4.4 | 4.2 | 37 |
| yolo26s-pose | int8 | CPU | openvino | inline | 67 | 81 | 112 | 52 (22%) | 39.7 | 0 | 22 (9%) | 52.4 | 4.0 | 25.8 | 0.64 | 4.5 | 4.1 | 79 |
| yolo26s-pose | fp32 | CPU | ort | threaded | 67 | 97 | 144 | 110 (46%) | 75.8 | 13 | 4 (2%) | – | 3.3 | 54.2 | 0.54 | 3.5 | 3.7 | 36 |
| yolo26s-pose | fp32 | CPU | ort | inline | 67 | 117 | 142 | 152 (63%) | 61.1 | 0 | 234 (98%) | 76.0 | 3.2 | 45.6 | 0.51 | 3.4 | 3.6 | 109 |
| yolo11m-pose | fp16 | CPU | openvino | threaded | 67 | 87 | 113 | 33 (14%) | 64.4 | 4 | 0 (0%) | – | 3.3 | 45.3 | 0.66 | 3.5 | 3.6 | 34 |
| yolo11m-pose | fp16 | CPU | openvino | inline | 67 | 98 | 135 | 106 (44%) | 56.6 | 0 | 178 (74%) | 70.8 | 3.4 | 38.2 | 0.64 | 3.6 | 3.5 | 93 |
| yolo11m-pose | int8 | CPU | openvino | threaded | 67 | 83 | 104 | 21 (9%) | 58.2 | 0 | 0 (0%) | – | 3.5 | 41.7 | 0.75 | 3.6 | 3.7 | 35 |
| yolo11m-pose | int8 | CPU | openvino | inline | 67 | 88 | 140 | 96 (40%) | 66.0 | 0 | 154 (64%) | 77.0 | 3.3 | 37.6 | 0.59 | 3.5 | 3.6 | 98 |
| yolo11m-pose | fp32 | CPU | ort | threaded | 67 | 223 | 316 | 239 (100%) | 145.3 | 69 | 29 (12%) | – | 3.2 | 118.5 | 0.66 | 3.4 | 3.1 | 32 |
| yolo11m-pose | fp32 | CPU | ort | inline | 67 | 129 | 169 | 217 (90%) | 160.1 | 0 | 239 (100%) | 168.9 | 3.1 | 116.5 | 0.66 | 3.7 | 3.8 | 391 |
| yolo26m-pose | fp16 | CPU | openvino | threaded | 67 | 86 | 115 | 36 (15%) | 65.7 | 4 | 0 (0%) | – | 3.4 | 44.6 | 0.68 | 3.6 | 3.8 | 35 |
| yolo26m-pose | fp16 | CPU | openvino | inline | 67 | 83 | 126 | 77 (32%) | 52.9 | 0 | 110 (46%) | 68.1 | 3.3 | 36.9 | 0.62 | 3.5 | 3.5 | 92 |
| yolo26m-pose | int8 | CPU | openvino | threaded | 67 | 82 | 104 | 16 (7%) | 60.4 | 1 | 0 (0%) | – | 3.4 | 42.1 | 0.63 | 3.5 | 3.7 | 34 |
| yolo26m-pose | int8 | CPU | openvino | inline | 67 | 96 | 135 | 108 (45%) | 59.0 | 0 | 174 (72%) | 73.9 | 3.2 | 36.7 | 0.60 | 3.4 | 3.4 | 92 |
| yolo26m-pose | fp32 | CPU | ort | threaded | 67 | 223 | 346 | 238 (100%) | 179.9 | 70 | 24 (10%) | – | 3.2 | 119.0 | 0.57 | 3.3 | 3.1 | 31 |
| yolo26m-pose | fp32 | CPU | ort | inline | 67 | 120 | 159 | 208 (87%) | 150.9 | 0 | 239 (100%) | 158.9 | 3.0 | 108.2 | 0.60 | 3.5 | 3.6 | 367 |
