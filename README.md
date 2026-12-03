# Ni-os-juegos-

AR party game for kids. Architecture: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Status: M0 skeleton (no camera, no Redis, runs anywhere)

A synthetic camera and two fake walking skeletons stream through the real pipeline and WebSocket
protocol to a display page that draws a cap on each head.

```bash
cd backend && pip install -e '.[dev]'
python -m kidsar.server            # http://127.0.0.1:8000/   (add ?debug for fps/latency/skeleton)
python -m pytest                   # backend tests
node --test frontend/tests/*.test.mjs             # frontend tests (geometry, costumes, picker)
python scripts/make_placeholder_art.py            # regenerate placeholder costume art
```

### Costumes (M2)

Five placeholder costumes: Gorra roja, Superhéroe (cape + mask), Mago, Rey y reina, Gatito.
On the TV page: **1-5** pick a costume, **→ / Space / PageDown** next, **← / PageUp** previous,
**R** random, **0** no costume. A presenter clicker works as a remote. The choice is remembered
across reloads; `?effect=mago` forces one. How to add one: [docs/ADDING_A_COSTUME.md](docs/ADDING_A_COSTUME.md).

### With the real camera (M1a)

Needs Redis and the `my_depthai` broker publishing on the same machine.

```bash
cd backend && pip install -e '.[redis]'
python ../scripts/camera_benchmark.py --camera-id camera_1 --output preview   # fps, freshness, JPEG size
KIDSAR_SOURCE=redis KIDSAR_CAMERA_ID=camera_1 KIDSAR_CAMERA_OUTPUT=preview python -m kidsar.server
```

With `KIDSAR_SOURCE=redis` the TV shows the raw camera video with no costumes until the pose model
lands (M1b). `KIDSAR_POSE=fake` overlays the stick figures for testing.

Settings are env vars (`KIDSAR_PORT`, `KIDSAR_FPS`, `KIDSAR_WIDTH`, ...); see `backend/kidsar/config.py`.
The server binds to 127.0.0.1 by default. The camera link (`my_depthai` over Redis) arrives in M1a.
The Redis message format comes from the `tep-shared` package (pinned in `backend/pyproject.toml`) and
is read only in `backend/kidsar/capture/camera_stream_codec.py`.
