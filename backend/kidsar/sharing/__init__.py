"""Where party photos are shared (ARCHITECTURE.md D10; open decisions Q2 and Q10).

Both candidate destinations are built behind one switch, KIDSAR_PHOTO_SHARE, so the PM can pick
without more code:

    none        today's behavior: saved on the NUC only, the TV says "¡Foto guardada!" (default)
    drive       Google Drive folder, one "anyone with the link" file per photo (Q2 option A)
    lan         a photos-only page served by the NUC on the home Wi-Fi (Q10 option A)
    drive,lan   Drive first; if the upload fails (no internet), the QR points to the NUC (D10)

Every destination is an `Uploader` (kidsar/photos.py): given the saved file, return a URL a
parent's phone can open, or raise. Setup steps: docs/PHOTO_SHARING.md.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Sequence

from ..photos import Uploader

log = logging.getLogger(__name__)

MODES = ("none", "drive", "lan")


class FallbackUploader:
    """Try each uploader in order; the first URL wins. Raises only if all of them fail."""

    def __init__(self, uploaders: Sequence[Uploader]):
        if not uploaders:
            raise ValueError("FallbackUploader needs at least one uploader")
        self.uploaders = list(uploaders)

    def upload(self, path: Path, photo_id: str) -> str:
        errors = []
        for up in self.uploaders:
            try:
                return up.upload(path, photo_id)
            except Exception as e:  # noqa: BLE001 - any failure means "try the next one"
                log.warning("photo %s: %s failed: %s", photo_id, type(up).__name__, e)
                errors.append(f"{type(up).__name__}: {e}")
        raise RuntimeError("; ".join(errors))


def parse_modes(value: str) -> list[str]:
    """'drive,lan' -> ['drive', 'lan']; '' or 'none' -> []. Unknown names raise ValueError."""
    modes = [m.strip().lower() for m in value.split(",") if m.strip()]
    bad = [m for m in modes if m not in MODES]
    if bad:
        raise ValueError(f"unknown KIDSAR_PHOTO_SHARE value(s) {bad}; use none, drive, lan or drive,lan")
    if "none" in modes and len(modes) > 1:
        raise ValueError("KIDSAR_PHOTO_SHARE: 'none' cannot be combined with other destinations")
    return [m for m in modes if m != "none"]


def build_uploader(settings) -> Uploader | None:
    """The uploader for settings.photo_share, or None (local only).

    A destination that cannot start (e.g. Drive not set up yet) is logged and skipped, so a missing
    sign-in never stops the game; photos are still saved on the NUC."""
    ups: list[Uploader] = []
    for mode in parse_modes(settings.photo_share):
        try:
            if mode == "drive":
                from .drive import DriveUploader

                ups.append(DriveUploader.from_state(settings.photo_drive_state))
            elif mode == "lan":
                from .lan import LanLinker

                ups.append(LanLinker(settings.photo_lan_url, settings.photo_lan_port))
        except Exception as e:  # noqa: BLE001
            log.error("photo destination %r disabled: %s (see docs/PHOTO_SHARING.md)", mode, e)
    if not ups:
        return None
    return ups[0] if len(ups) == 1 else FallbackUploader(ups)
