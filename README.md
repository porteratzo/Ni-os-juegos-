# Ni-os-juegos-

AR party game for kids. Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Status: M0 skeleton (no camera, no Redis, runs anywhere)

A synthetic camera and two fake walking skeletons stream through the real pipeline and WebSocket
protocol to a display page that draws a cap on each head.

```bash
cd backend && pip install -e '.[dev]'
python -m kidsar.server            # http://127.0.0.1:8000/   (add ?debug for fps/latency/skeleton)
python -m pytest                   # backend tests
node --test frontend/tests/attachments.test.mjs   # frontend geometry tests
python scripts/make_placeholder_art.py            # regenerate placeholder costume art
```

### With the real camera (M1a)

Needs Redis and the `my_depthai` broker publishing on the same machine.

```bash
cd backend && pip install -e '.[redis]'
python ../scripts/camera_benchmark.py --camera-id camera_1 --output preview   # fps, freshness, JPEG size
KIDSAR_SOURCE=redis KIDSAR_CAMERA_ID=camera_1 KIDSAR_CAMERA_OUTPUT=preview python -m kidsar.server
```

With `KIDSAR_SOURCE=redis` the TV shows the raw camera video with no costumes until the pose model
lands (M1b). `KIDSAR_POSE=fake` overlays the stick figures for testing.

### On the NUC (M3)

One script sets up Redis, the camera broker, boot services and the fullscreen TV page:
`sudo scripts/setup-nuc.sh --camera-ip <camera IP>`. Guide and test steps: [docs/NUC_SETUP.md](docs/NUC_SETUP.md).

Settings are env vars (`KIDSAR_PORT`, `KIDSAR_FPS`, `KIDSAR_WIDTH`, ...); see `backend/kidsar/config.py`.
The server binds to 127.0.0.1 by default. The camera link (`my_depthai` over Redis) arrives in M1a.
The Redis message format comes from the `tep-shared` package (pinned in `backend/pyproject.toml`) and
is read only in `backend/kidsar/capture/camera_stream_codec.py`.
