"""Photos-only page on the home Wi-Fi (open decision Q10, option A).

A second, tiny web app on its own port (default 8001) that serves nothing but party photos by
their unguessable id. The game, the live video and the API stay on 127.0.0.1:8000 (D6). A parent
scans the QR on the TV, the phone opens http://<NUC IP>:8001/p/<id>, and they tap "Descargar".

There is deliberately no index page: you can only open a photo whose link you were shown.
"""

from __future__ import annotations

import html
import logging
import socket
import threading
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse

from ..photos import PhotoStore

log = logging.getLogger(__name__)


def lan_ip() -> str:
    """This machine's address on the local network (the interface that holds the default route).

    Connecting a UDP socket sends no packet; it only asks the kernel which source address it would
    use. Works with no internet as long as the Wi-Fi router is the default gateway."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # TEST-NET-1, never routed anywhere real
        ip = s.getsockname()[0]
    except OSError:
        ip = ""
    finally:
        s.close()
    if not ip or ip.startswith("127."):
        raise RuntimeError("no LAN address found; set KIDSAR_PHOTO_LAN_URL=http://<NUC IP>:8001")
    return ip


class LanLinker:
    """Uploader that 'uploads' nothing: the photo is already on the NUC, so the link is immediate."""

    def __init__(self, base_url: str = "", port: int = 8001):
        self._base = base_url.rstrip("/")
        self.port = port

    @property
    def base_url(self) -> str:
        # Looked up per photo (not once at start): the NUC may get its Wi-Fi address late.
        return self._base or f"http://{lan_ip()}:{self.port}"

    def upload(self, path: Path, photo_id: str) -> str:
        return f"{self.base_url}/p/{photo_id}"


_PAGE = """<!doctype html>
<html lang="es"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
 body{{margin:0;background:#12203a;color:#fff;font:18px system-ui,sans-serif;text-align:center}}
 h1{{font-size:1.3em;margin:.8em .5em .5em}}
 img{{max-width:100%;max-height:70vh;border-radius:12px;box-shadow:0 4px 24px #0008}}
 a.btn{{display:inline-block;margin:1em;padding:.8em 1.6em;border-radius:999px;background:#ffd23f;
   color:#12203a;font-weight:800;text-decoration:none}}
 p{{opacity:.75;font-size:.85em;margin:0 1em 1.5em}}
</style></head><body>
<h1>{title}</h1>
<img src="/p/{id}.jpg" alt="Foto de la fiesta">
<div><a class="btn" href="/p/{id}.jpg" download="{filename}">Descargar foto</a></div>
<p>Si el botón no funciona, mantén pulsada la foto y elige "Guardar imagen".</p>
</body></html>"""


def create_lan_app(store: PhotoStore, title: str = "¡Feliz cumpleaños Antonio y Alex!") -> FastAPI:
    """The photos-only app. No docs, no other routes."""
    app = FastAPI(title="kidsar-photos", docs_url=None, redoc_url=None, openapi_url=None)

    def find(photo_id: str):
        photo = store.get(photo_id)
        if photo is None or not photo.path.exists():
            raise HTTPException(404, "Foto no encontrada")
        return photo

    @app.get("/p/{photo_id}.jpg")
    def image(photo_id: str) -> FileResponse:
        photo = find(photo_id)
        return FileResponse(photo.path, media_type="image/jpeg", filename=f"fiesta-{photo_id}.jpg",
                            content_disposition_type="inline", headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/p/{photo_id}")
    def page(photo_id: str) -> HTMLResponse:
        find(photo_id)
        return HTMLResponse(_PAGE.format(title=html.escape(title), id=photo_id,
                                         filename=f"fiesta-{photo_id}.jpg"))

    @app.get("/")
    def root() -> PlainTextResponse:  # no gallery on purpose
        return PlainTextResponse("Escanea el código QR de la tele para ver tu foto.")

    return app


class LanServer:
    """Runs the photos-only app in a background thread next to the main server."""

    def __init__(self, store: PhotoStore, host: str, port: int):
        import uvicorn

        self.config = uvicorn.Config(create_lan_app(store), host=host, port=port,
                                     log_config=None)  # keep the main server's logging setup
        self.server = uvicorn.Server(self.config)
        # Run from a non-main thread, uvicorn leaves signal handling to the main server.
        self._thread: Optional[threading.Thread] = None

    def start(self) -> None:
        self._thread = threading.Thread(target=self.server.run, name="photo-lan", daemon=True)
        self._thread.start()
        log.info("photo page on http://%s:%d/p/<id>", self.config.host, self.config.port)

    def stop(self) -> None:
        self.server.should_exit = True
        if self._thread:
            self._thread.join(timeout=5)
