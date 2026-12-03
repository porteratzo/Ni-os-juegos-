"""FastAPI app: serves the display page and the /ws/stream feed."""

from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .capture.redis_camera import RedisCamera
from .capture.synthetic import SyntheticCamera
from .capture.video_file import VideoFile
from .config import Settings
from .pipeline import Pipeline
from .timing import PoseScheduler
from .tracking.tracker import Tracker
from .vision.fake_pose import FakePose, NoPose
from .vision.models import DEFAULT_MODEL

FRONTEND = Path(__file__).resolve().parents[2] / "frontend"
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
    return Pipeline(source, pose, s.jpeg_quality, s.stale_after_s, tracker=tracker, scheduler=scheduler)


def create_app(settings: Optional[Settings] = None, pipeline: Optional[Pipeline] = None) -> FastAPI:
    s = settings or Settings.from_env()
    pipe = pipeline or build_pipeline(s)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        pipe.start()
        try:
            yield
        finally:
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

    @app.get("/")
    def display() -> FileResponse:
        return FileResponse(FRONTEND / "display" / "index.html")

    if FRONTEND.exists():
        app.mount("/static", StaticFiles(directory=FRONTEND), name="static")
    return app


def main() -> None:
    import uvicorn

    s = Settings.from_env()
    uvicorn.run(create_app(s), host=s.host, port=s.port, log_level="info")


if __name__ == "__main__":
    main()
