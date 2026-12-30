"""Settings, overridable by environment variables (KIDSAR_*)."""

from __future__ import annotations

import os
from dataclasses import dataclass


def _env(name: str, default: str) -> str:
    return os.environ.get(f"KIDSAR_{name}", default)


@dataclass(frozen=True)
class Settings:
    source: str = "synthetic"  # synthetic | redis | video
    # fake: walking stick figures; yolo: real pose model + tracker; none: no people (raw video).
    # Default: fake for synthetic, yolo for redis/video (none if the model file is missing).
    pose: str = ""
    pose_model: str = ""  # default: models/yolo26n-pose.onnx
    pose_threads: int = 0  # onnxruntime intra-op threads; 0 = runtime default
    video_path: str = ""  # for source=video
    # Model rate and costume gliding (kidsar/timing.py). 15 fps + glide was picked from side-by-side
    # renders: as smooth as every-frame pose at half the CPU, for ~67 ms extra delay. 0 = every frame.
    pose_fps: float = 15.0
    pose_glide: bool = True
    # Re-ID (kidsar/tracking/reid.py): a kid who leaves and comes back within reid_ttl_s keeps their
    # ID and costume, matched by clothing colours. 0 turns it off (tracker IDs only).
    reid_ttl_s: float = 600.0
    host: str = "127.0.0.1"  # LAN bind is an explicit choice (privacy, D6)
    port: int = 8000
    fps: int = 30
    width: int = 1280
    height: int = 720
    jpeg_quality: int = 80
    # Camera stream (ARCHITECTURE.md 2.1 / 2.3).
    redis_url: str = "redis://localhost:6379/0"
    camera_stream: str = "camera_frames"
    camera_id: str = "camera_1"
    camera_output: str = "preview"
    stale_after_s: float = 1.0
    # Floor calibration (D14), written by POST /api/floor/calibrate.
    floor_file: str = "~/.local/share/kidsar/floor.json"
    # Command cards (D28, kidsar/tags/cards.py): how many times a second to look for them. 0 = off.
    card_fps: float = 10.0
    # Party photos (D10): saved here first; nothing is uploaded until a destination is chosen (Q2).
    photo_dir: str = "~/.local/share/kidsar/photos"
    # Where photos are shared (prototypes for Q2/Q10, kidsar/sharing/, docs/PHOTO_SHARING.md):
    # none (default, local only) | drive | lan | drive,lan (Drive, else the NUC's Wi-Fi page).
    photo_share: str = "none"
    photo_drive_state: str = "~/.config/kidsar/drive.json"  # written by `python -m kidsar.sharing.drive auth`
    # The photos-only page for phones (Q10 A). Only this listener is on the LAN; the game stays on `host`.
    photo_lan_host: str = "0.0.0.0"
    photo_lan_port: int = 8001
    photo_lan_url: str = ""  # e.g. http://192.168.1.50:8001; empty = detect the NUC's LAN address

    @classmethod
    def from_env(cls) -> "Settings":
        d = cls()
        return cls(
            source=_env("SOURCE", d.source),
            pose=_env("POSE", d.pose),
            pose_model=_env("POSE_MODEL", d.pose_model),
            pose_threads=int(_env("POSE_THREADS", str(d.pose_threads))),
            video_path=_env("VIDEO", d.video_path),
            pose_fps=float(_env("POSE_FPS", str(d.pose_fps))),
            pose_glide=_env("POSE_GLIDE", "1" if d.pose_glide else "0").lower() in ("1", "true", "yes"),
            reid_ttl_s=float(_env("REID_TTL_S", str(d.reid_ttl_s))),
            host=_env("HOST", d.host),
            port=int(_env("PORT", str(d.port))),
            fps=int(_env("FPS", str(d.fps))),
            width=int(_env("WIDTH", str(d.width))),
            height=int(_env("HEIGHT", str(d.height))),
            jpeg_quality=int(_env("JPEG_QUALITY", str(d.jpeg_quality))),
            redis_url=_env("REDIS_URL", d.redis_url),
            camera_stream=_env("CAMERA_STREAM", d.camera_stream),
            camera_id=_env("CAMERA_ID", d.camera_id),
            camera_output=_env("CAMERA_OUTPUT", d.camera_output),
            stale_after_s=float(_env("STALE_AFTER_S", str(d.stale_after_s))),
            floor_file=_env("FLOOR_FILE", d.floor_file),
            card_fps=float(_env("CARD_FPS", str(d.card_fps))),
            photo_dir=_env("PHOTO_DIR", d.photo_dir),
            photo_share=_env("PHOTO_SHARE", d.photo_share),
            photo_drive_state=_env("PHOTO_DRIVE_STATE", d.photo_drive_state),
            photo_lan_host=_env("PHOTO_LAN_HOST", d.photo_lan_host),
            photo_lan_port=int(_env("PHOTO_LAN_PORT", str(d.photo_lan_port))),
            photo_lan_url=_env("PHOTO_LAN_URL", d.photo_lan_url),
        )
