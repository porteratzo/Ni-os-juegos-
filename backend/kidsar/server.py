"""FastAPI app: serves the display page and the /ws/stream feed."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .art_pack import read_installed
from .capture.redis_camera import RedisCamera
from .capture.synthetic import SyntheticCamera
from .capture.video_file import VideoFile
from .config import Settings
from .photos import MAX_BYTES, PhotoStore, qr_svg
from .pipeline import Pipeline
from .sharing import build_uploader, parse_modes
from .tags.cards import build_reader
from .tags.floor import CalibrationError, FloorCalibration, calibrate
from .timing import PoseScheduler
from .tracking.reid import ReId
from .tracking.tracker import Tracker
from .vision.fake_pose import FakePose, NoPose
from .vision.models import DEFAULT_MODEL

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
# Recognisable character art, kept out of git (D12, D21): assets/private/<costume>/<file>.png
PRIVATE_ART = Path(__file__).resolve().parents[2] / "assets" / "private"
log = logging.getLogger(__name__)


def build_pipeline(s: Settings) -> Pipeline:
    if s.source == "synthetic":
        source = SyntheticCamera(s.width, s.height, s.fps)
    elif s.source == "redis":
        source = RedisCamera(s.redis_url, s.camera_stream, s.camera_id, s.camera_output)
    elif s.source == "video":
        if not s.video_path:
            raise RuntimeError("source=video needs KIDSAR_VIDEO=<path to clip>")
        source = VideoFile(s.video_path)
    else:
        raise RuntimeError(f"unknown source {s.source!r} (synthetic | redis | video)")
    model = Path(s.pose_model) if s.pose_model else DEFAULT_MODEL
    pose_name = s.pose
    if not pose_name:
        if s.source == "synthetic":
            pose_name = "fake"
        elif model.exists():
            pose_name = "yolo"
        else:
            log.warning("pose model %s not found; showing video without people "
                        "(run: python -m kidsar.vision.models fetch)", model)
            pose_name = "none"
    tracker = None
    if pose_name == "fake":
        pose = FakePose(n_people=2)
    elif pose_name == "none":
        pose = NoPose()
    elif pose_name == "yolo":
        from .vision.yolo_pose import YoloPose

        pose = YoloPose(model, threads=s.pose_threads)
        tracker = Tracker()
    else:
        raise RuntimeError(f"unknown pose {pose_name!r} (fake | yolo | none)")
    # Rate limiting only pays off for the real model; fake/no pose stays on every frame.
    scheduler = PoseScheduler(s.pose_fps, s.pose_glide) if pose_name == "yolo" else None
    reid = ReId(ttl_s=s.reid_ttl_s) if tracker is not None and s.reid_ttl_s > 0 else None
    pipe = Pipeline(source, pose, s.jpeg_quality, s.stale_after_s, tracker=tracker, scheduler=scheduler, reid=reid)
    pipe.cards = build_reader(pipe.latest_image, s.card_fps)
    return pipe


def create_app(settings: Optional[Settings] = None, pipeline: Optional[Pipeline] = None,
               photos: Optional[PhotoStore] = None, start_lan: bool = True) -> FastAPI:
    s = settings or Settings.from_env()
    pipe = pipeline or build_pipeline(s)
    share_modes = parse_modes(s.photo_share)  # fail fast on a typo in KIDSAR_PHOTO_SHARE
    photo_store = photos or PhotoStore(s.photo_dir, build_uploader(s))
    try:
        saved = FloorCalibration.load(s.floor_file)
        if saved:
            pipe.floor = saved.quad
            log.info("floor calibration loaded from %s", s.floor_file)
    except (ValueError, KeyError, OSError) as e:
        log.warning("ignoring unreadable floor calibration %s: %s", s.floor_file, e)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        pipe.start()
        lan = None
        if "lan" in share_modes and start_lan:
            from .sharing.lan import LanServer

            lan = LanServer(photo_store, s.photo_lan_host, s.photo_lan_port)
            lan.start()
        try:
            yield
        finally:
            if lan:
                lan.stop()
            pipe.stop()

    app = FastAPI(title="kidsar", lifespan=lifespan)

    @app.get("/health")
    def health() -> dict:
        return {"ok": True, "camera_offline": pipe.metrics.camera_offline}

    @app.get("/metrics")
    def metrics() -> JSONResponse:
        m = pipe.metrics
        return JSONResponse({"frames": m.frames, "fps": round(m.fps, 1),
                             "timing_ms": m.last_timing_ms, "camera_offline": m.camera_offline})

    @app.websocket("/ws/stream")
    async def stream(ws: WebSocket) -> None:
        await ws.accept()
        last_id = 0
        loop = asyncio.get_running_loop()
        try:
            while True:
                item = await loop.run_in_executor(None, pipe.wait_newer, last_id, 1.0)
                if item is None:
                    continue
                last_id, msg = item
                await ws.send_bytes(msg)
        except (WebSocketDisconnect, RuntimeError):
            return

    # --- floor calibration (D14)
    @app.get("/api/floor")
    def floor() -> dict:
        return {"calibrated": pipe.floor is not None, "quad": pipe.floor}

    @app.post("/api/floor/calibrate")
    def floor_calibrate() -> JSONResponse:
        image = pipe.latest_image()
        if image is None:
            return JSONResponse({"ok": False, "error": "no camera frame yet"}, status_code=503)
        try:
            cal = calibrate(image)
        except CalibrationError as e:
            return JSONResponse({"ok": False, "error": str(e), "found": e.found}, status_code=422)
        except ImportError:
            return JSONResponse({"ok": False, "error": "OpenCV missing: pip install -e '.[pose]'"},
                                status_code=501)
        cal.save(s.floor_file)
        pipe.floor = cal.quad
        return JSONResponse({"ok": True, "quad": cal.quad, "file": str(s.floor_file)})

    # --- party photos (D10)
    @app.post("/api/photo")
    async def photo_upload(request: Request) -> JSONResponse:
        body = await request.body()
        if len(body) > MAX_BYTES:
            raise HTTPException(413, "photo too large")
        try:
            photo = await asyncio.get_running_loop().run_in_executor(None, photo_store.save, body)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return JSONResponse(photo.to_dict(), status_code=201)

    @app.get("/api/photo/share")
    def photo_share() -> dict:
        return {"modes": share_modes, "uploader": type(photo_store.uploader).__name__ if photo_store.uploader else None}

    @app.get("/api/photo/{photo_id}")
    def photo_status(photo_id: str) -> dict:
        photo = photo_store.get(photo_id)
        if photo is None:
            raise HTTPException(404, "no such photo")
        return photo.to_dict()

    @app.get("/api/photo/{photo_id}/image.jpg")
    def photo_image(photo_id: str) -> FileResponse:
        photo = photo_store.get(photo_id)
        if photo is None or not photo.path.exists():
            raise HTTPException(404, "no such photo")
        return FileResponse(photo.path, media_type="image/jpeg")

    @app.get("/api/photo/{photo_id}/qr.svg")
    def photo_qr(photo_id: str) -> Response:
        photo = photo_store.get(photo_id)
        if photo is None or not photo.url:
            raise HTTPException(404, "photo has no share link")
        return Response(qr_svg(photo.url), media_type="image/svg+xml")

    @app.get("/")
    def display() -> FileResponse:
        return FileResponse(FRONTEND / "display" / "index.html")

    @app.get("/api/private-art")
    def private_art() -> dict:
        """Which costume files have a private replacement (so the display never probes for 404s)."""
        out: dict[str, list[str]] = {}
        if PRIVATE_ART.is_dir():
            for d in sorted(PRIVATE_ART.iterdir()):
                # PNGs replace committed art; a manifest.json replaces the costume's layout too,
                # so private art can add hands, feet or a new head piece.
                files = sorted(f.name for f in d.iterdir() if f.suffix == ".png" or f.name == "manifest.json") \
                    if d.is_dir() else []
                if files:
                    out[d.name] = files
        return {"art": out}

    @app.get("/api/art-pack")
    def art_pack() -> dict:
        """Costumes, frames and backgrounds added with scripts/import_art.py (D35)."""
        return read_installed(PRIVATE_ART)

    # check_dir=False: the folder may appear later (first import), without a restart.
    app.mount("/private-art", StaticFiles(directory=PRIVATE_ART, check_dir=False), name="private-art")
    if FRONTEND.exists():
        app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
    return app


def main() -> None:
    import uvicorn

    s = Settings.from_env()
    uvicorn.run(create_app(s), host=s.host, port=s.port, log_level="info")


if __name__ == "__main__":
    main()
