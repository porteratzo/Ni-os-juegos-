# Ni-os-juegos-

AR party game for kids. Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md). Backlog: [docs/BACKLOG.md](docs/BACKLOG.md). Party day: [docs/PARTY_RUNBOOK.md](docs/PARTY_RUNBOOK.md). Working rules for Claude: [CLAUDE.md](CLAUDE.md).

## Status: M0 skeleton (no camera, no Redis, runs anywhere)

A synthetic camera and two fake walking skeletons stream through the real pipeline and WebSocket
protocol to a display page that draws a cap on each head.

```bash
cd backend && pip install -e '.[dev]'
python -m kidsar.server            # http://127.0.0.1:8000/   (add ?debug for fps/latency/skeleton)
python -m pytest                   # backend tests
node --test frontend/tests/*.test.mjs             # frontend tests (geometry, costumes, picker, games)
python scripts/make_placeholder_art.py            # regenerate placeholder costume art
```

CI (`.github/workflows/tests.yml`) runs both suites on every pull request and on pushes to `main`.

### Costumes (M2)

Five placeholder costumes: Gorra roja, Superhéroe (cape + mask), Mago, Rey y reina, Gatito.
On the TV page: **1-5** pick a costume, **→ / Space / PageDown** next, **← / PageUp** previous,
**R** a new random costume for each person, **0** no costume. A presenter clicker works as a remote.
At start everyone in view gets a random costume, each one different while there are enough (the 12
party costumes, `random_costumes` in `party.json`); `?effect=mago` starts everyone on one instead. How to add one: [docs/ADDING_A_COSTUME.md](docs/ADDING_A_COSTUME.md).

### With the real camera (M1a)

Needs Redis and the `my_depthai` broker publishing on the same machine.

```bash
cd backend && pip install -e '.[redis]'
python ../scripts/camera_benchmark.py --camera-id camera_1 --output preview   # fps, freshness, JPEG size
KIDSAR_SOURCE=redis KIDSAR_CAMERA_ID=camera_1 KIDSAR_CAMERA_OUTPUT=preview python -m kidsar.server
```

With `KIDSAR_SOURCE=redis` the TV shows the raw camera video with no costumes until the pose model
lands (M1b). `KIDSAR_POSE=fake` overlays the stick figures for testing.

### Pose and tracking (M1b)

Multi-person pose is YOLO26n-pose (ONNX, D22; YOLO11n-pose still works via `KIDSAR_POSE_MODEL`); the tracker gives each kid a stable ID and smooths jitter.

```bash
cd backend && pip install -e '.[pose-openvino]'   # on the NUC (Intel); elsewhere '.[pose]'
pip install -e '.[export]' && python -m kidsar.vision.models fetch   # once: downloads + exports models/yolo26n-pose.onnx
python -m kidsar.tools.pose_eval clip.mp4 --out review.mp4           # speed + ID stability on any video
python -m kidsar.tools.pose_compare video --models A.onnx B.onnx clip.mp4 --render cmp.mp4   # model quality, see docs/POSE_QUALITY.md
KIDSAR_SOURCE=video KIDSAR_VIDEO=clip.mp4 python -m kidsar.server   # whole stack on a recorded clip
```

By default the model runs 15 times a second and the costumes glide between its results while the
video plays at 30 fps (`KIDSAR_POSE_FPS=15`, `KIDSAR_POSE_GLIDE=1`; see D8 in the architecture doc).
`KIDSAR_POSE_FPS=0` runs it on every frame; `KIDSAR_POSE_GLIDE=0` removes the ~67 ms glide delay.

The `export` extra pulls in PyTorch (~1 GB) only to build the .onnx; you can run `fetch` on another
machine and copy `models/yolo26n-pose.onnx` to the NUC instead. With the model present, `source=redis`
and `source=video` use it automatically.

### Party show: floor costume picker, birthday animation, photo (M5-M7)

Keys (D19, on by default; `?keys=off` turns them off): `C` floor costume pick (`Space` flips the page
while it runs), `B` birthday, `P` photo with a 3-2-1 countdown, `J` next game, `G` balloons, `O` poses, `E` stars, `N` next picture frame, `L` frame off / on,
`F` calibrate the floor, `Esc` back, `H` shows every command on the TV until pressed again. Keys live in one table, `frontend/display/keymap.js`. Also
`?demo=pick`, `?demo=birthday` or `?demo=photo`, or `kidsar.show.pick()` etc. in the browser console.

- **Floor costume picker:** a 5-second countdown with 6 costume tiles on the floor; each kid gets the
  tile they stand on. A keyboard costume change dresses everyone the same again.
- **Birthday:** countdown 3-2-1, "¡Feliz cumpleaños Antonio y Alex!" with confetti, balloons and
  fireworks, and a photo 5 s in. Text and timings: `frontend/display/show/party.json`.
- **Birthday picture frames** (D33, D34): `puppies`, `heroes`, `cake`. `N` goes through them and then off, `L`
  turns the current one off and on, and each has its own card (show it again to turn it off). Photos show
  whatever is on. The game starts with `frame` in `party.json` (or `off`); `?frame=heroes` tries another. The
  ribbon says the birthday title and names, or `frame_text` if set. Art: `python scripts/make_party_art.py`.
- **Photos** are saved on the NUC in `KIDSAR_PHOTO_DIR` (default `~/.local/share/kidsar/photos`).
  They go to Google Drive with a QR on the TV (D17, `KIDSAR_PHOTO_SHARE=drive` on the NUC) once
  the one-time sign-in is done; redo it the week before the party. No Wi-Fi downloads (D18). Setup: `docs/PHOTO_SHARING.md`.

### More art

`python scripts/import_art.py party-pack.zip` checks and imports extra costumes, picture frames and backgrounds.
Layout and rules: `docs/ART_PACK.md`.

### Command cards (D28, D31)

```bash
python scripts/print_cards.py        # command_cards.pdf: one A4 page per card, print at 100%, matte paper
```

Hold a card up for 1 second: a ring fills on the TV and the command starts (costumes, photo, stop, one per
game, one per picture frame). It must leave the picture before it works again, and only the stop card works during
a countdown or a game. The costume card shows the pups page first and the other page the next time. The photo card counts down 5 s. `KIDSAR_CARD_FPS=0` turns card reading off. Needs OpenCV, like the floor tags.

### Games (M9 prototype)

Three cooperative games with placeholder art. `J` starts the next one (balloons, poses, stars),
`Esc` stops it (D24). Also
`http://localhost:8000/?demo=balloons`, `?demo=poses` or `?demo=stars`, or run
`kidsar.games.start("balloons")` / `kidsar.games.stop()` in the browser console.

- **¡Revienta los globos!** pop rising balloons with your hands.
- **¡Copia la pose!** copy the stick figure (arms up, star, one hand up, hands on head, on hips).
- **¡Pisa las estrellas!** step on the stars on the floor (uses the floor calibration if present).

Each round: 3-2-1, 60 s with a shared score, then "¡Bravo!". Details: ARCHITECTURE.md §5.7.

### Floor calibration (ArUco tags)

```bash
python scripts/print_tags.py                          # floor_tags.pdf: print at 100%, matte paper
# lay the 4 tags at the corners of the play area (any order), camera running, then:
curl -X POST http://localhost:8000/api/floor/calibrate
```

The play area is saved to `KIDSAR_FLOOR_FILE` (default `~/.local/share/kidsar/floor.json`), so the
tags can be picked up. Recalibrate if the camera moves. Without a calibration the picker uses the
bottom 35% of the picture. Needs OpenCV (`pip install -e '.[pose]'` or `'.[video]'`).

### On the NUC (M3)

One script sets up Redis, the camera broker, boot services and the fullscreen TV page:
`sudo scripts/setup-nuc.sh --camera-ip <camera IP>`. Guide and test steps: [docs/NUC_SETUP.md](docs/NUC_SETUP.md).

Settings are env vars (`KIDSAR_PORT`, `KIDSAR_FPS`, `KIDSAR_WIDTH`, ...); see `backend/kidsar/config.py`.
The server binds to 127.0.0.1 by default. The camera link (`my_depthai` over Redis) arrives in M1a.
The Redis message format comes from the `tep-shared` package (pinned in `backend/pyproject.toml`) and
is read only in `backend/kidsar/capture/camera_stream_codec.py`.

### Pose speed on the NUC: CPU vs GPU vs NPU (and on the OAK camera)

Benchmarks YOLO26 pose (n/s/m; YOLO11 optional) at FP16 and INT8 on each OpenVINO device: per setting
a 10 s warmup, then 20 s of your clip through the game loop (30 fps camera, 15 fps model + gliding). Full guide and the OAK
findings: [docs/POSE_BENCHMARK.md](docs/POSE_BENCHMARK.md).

```bash
cd backend && pip install -e '.[bench]'
python -m kidsar.tools.pose_bench prepare                 # once: export the models (~2 min)
python -m kidsar.tools.pose_bench run --clip party.mp4    # ~10 min (18 settings); table in bench-results/<host>-<time>/summary.md
python -m kidsar.tools.oak_pose_bench --ip <camera ip>    # pose on the camera itself (stop my_depthai first)
```

## License

AGPL-3.0, see [LICENSE](LICENSE). Chosen because the pose model weights (Ultralytics YOLO26n-pose and YOLO11n-pose) are AGPL-3.0.
