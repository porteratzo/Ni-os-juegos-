"""Party photos (ARCHITECTURE.md D10): saved on the NUC first, then (optionally) uploaded.

The display composites the photo (video + costumes + birthday animation) and POSTs the JPEG. The
store writes it to `photo_dir` straight away, so a flaky connection never loses a photo. If an
`Uploader` is configured, the upload runs in the background and the photo gets a share URL, which
the display shows as a QR code.

Where photos go (Q2) and whether parents can fetch them from the NUC over the home Wi-Fi (Q10)
are still open. Both are prototyped in kidsar/sharing/ behind KIDSAR_PHOTO_SHARE (default none:
saved locally, and the display says so).
"""

from __future__ import annotations

import re
import secrets
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Protocol

MAX_BYTES = 15 * 1024 * 1024
_ID = re.compile(r"^[A-Za-z0-9_-]{8,32}$")


class Uploader(Protocol):
    def upload(self, path: Path, photo_id: str) -> str:
        """Upload the file; return a URL a parent's phone can open. Raise on failure."""
        ...


@dataclass
class Photo:
    id: str
    path: Path
    status: str = "saved"  # saved (local only) | uploading | ready | failed
    url: Optional[str] = None
    error: Optional[str] = None

    def to_dict(self) -> dict:
        return {"id": self.id, "status": self.status, "url": self.url, "error": self.error}


class PhotoStore:
    def __init__(self, directory: str | Path, uploader: Optional[Uploader] = None):
        self.dir = Path(directory).expanduser()
        self.uploader = uploader
        self._photos: dict[str, Photo] = {}
        self._lock = threading.Lock()

    @staticmethod
    def valid_id(photo_id: str) -> bool:
        return bool(_ID.match(photo_id))

    def save(self, jpeg: bytes) -> Photo:
        if len(jpeg) > MAX_BYTES:
            raise ValueError(f"photo too large ({len(jpeg)} bytes)")
        if not (jpeg[:3] == b"\xff\xd8\xff" and jpeg[-2:] == b"\xff\xd9"):
            raise ValueError("not a JPEG")
        self.dir.mkdir(parents=True, exist_ok=True)
        photo_id = secrets.token_urlsafe(9)  # unguessable: it may end up in a share link
        path = self.dir / f"{time.strftime('%Y%m%d-%H%M%S')}_{photo_id}.jpg"
        tmp = path.with_suffix(".part")
        tmp.write_bytes(jpeg)
        tmp.replace(path)
        photo = Photo(photo_id, path)
        with self._lock:
            self._photos[photo_id] = photo
        if self.uploader is not None:
            photo.status = "uploading"
            threading.Thread(target=self._upload, args=(photo,), name="photo-upload", daemon=True).start()
        return photo

    def _upload(self, photo: Photo) -> None:
        try:
            url = self.uploader.upload(photo.path, photo.id)  # type: ignore[union-attr]
            photo.url, photo.status = url, "ready"
        except Exception as e:  # keep the local copy; report why
            photo.status, photo.error = "failed", str(e)[:200]

    def get(self, photo_id: str) -> Optional[Photo]:
        if not self.valid_id(photo_id):
            return None
        with self._lock:
            photo = self._photos.get(photo_id)
        if photo is None:  # e.g. after a restart: find it on disk
            hits = list(self.dir.glob(f"*_{photo_id}.jpg")) if self.dir.exists() else []
            if hits:
                photo = Photo(photo_id, hits[0])
        return photo


def qr_svg(url: str) -> str:
    """QR code for `url` as a standalone SVG document (dark modules on white, quiet zone included).

    Standalone matters: the TV loads it with an <img>, and browsers only render an SVG image that
    declares the SVG namespace. segno's svg_inline() omits it (it is meant for pasting into HTML)."""
    import io

    import segno

    buf = io.BytesIO()
    segno.make(url, error="m").save(buf, kind="svg", scale=10, dark="#000", light="#fff", xmldecl=False)
    return buf.getvalue().decode()
