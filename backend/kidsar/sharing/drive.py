"""Google Drive photo upload (open decision Q2, option A).

Each photo becomes one file in a Drive folder owned by the party host, shared as "anyone with the
link can view". The QR on the TV holds that link, so parents need no app and no account.

Why OAuth as a person, not a service account: since 2024 service accounts have no Drive storage of
their own, so uploads must belong to a real Google account. The app asks only for the `drive.file`
scope, which reaches the files and folder this app created and nothing else in that Drive.

One-time setup on the NUC (docs/PHOTO_SHARING.md has the full steps):

    pip install -e 'backend[drive]'
    python -m kidsar.sharing.drive auth --client-secrets ~/client_secret.json

That opens a Google sign-in, creates the party folder, and writes the state file
(KIDSAR_PHOTO_DRIVE_STATE, default ~/.config/kidsar/drive.json). Then set KIDSAR_PHOTO_SHARE=drive
(or drive,lan) and restart kidsar.

The Google client libraries are imported lazily and only here, so the game runs without them;
tests pass a fake `service` (backend/tests/test_sharing.py).
"""

from __future__ import annotations

import argparse
import json
import logging
import os
from pathlib import Path
from typing import Any, Optional

log = logging.getLogger(__name__)

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
FOLDER_MIME = "application/vnd.google-apps.folder"
DEFAULT_STATE = "~/.config/kidsar/drive.json"
DEFAULT_FOLDER = "Fiesta Antonio y Alex"
TIMEOUT_S = 15  # per HTTP call; past this the photo falls back to the next destination (if any)


class DriveUploader:
    """Uploader (kidsar/photos.py) for one Drive folder.

    `service` is a googleapiclient Drive v3 resource, or any object with the same
    files().create(...).execute() / permissions().create(...).execute() shape (tests use a fake).
    `media` builds the upload body from a path; it defaults to googleapiclient's MediaFileUpload.
    """

    def __init__(self, service: Any, folder_id: str, media=None, service_factory=None):
        if not folder_id:
            raise ValueError("Drive folder id missing: run `python -m kidsar.sharing.drive auth`")
        self._service = service
        self._factory = service_factory
        self.folder_id = folder_id
        self._media = media

    @property
    def service(self) -> Any:
        # Built on first use, not at start-up: the NUC may boot before the internet is up, and a
        # failed build is simply retried with the next photo.
        if self._service is None:
            self._service = self._factory()
        return self._service

    def _media_body(self, path: Path):
        if self._media is not None:
            return self._media(path)
        from googleapiclient.http import MediaFileUpload

        return MediaFileUpload(str(path), mimetype="image/jpeg", resumable=False)

    def upload(self, path: Path, photo_id: str) -> str:
        meta = {"name": path.name, "parents": [self.folder_id], "mimeType": "image/jpeg"}
        f = self.service.files().create(body=meta, media_body=self._media_body(path),
                                        fields="id,webViewLink").execute()
        # Unlisted: only someone with the link (the QR) can open it. Not indexed, not discoverable.
        self.service.permissions().create(fileId=f["id"], body={"type": "anyone", "role": "reader"},
                                          fields="id").execute()
        return f.get("webViewLink") or f"https://drive.google.com/file/d/{f['id']}/view"

    @classmethod
    def from_state(cls, state_file: str = DEFAULT_STATE) -> "DriveUploader":
        """Build from the state file written by `auth`. Checks the setup now (file, folder, libraries)
        but makes no network call until the first photo."""
        path = Path(state_file).expanduser()
        if not path.exists():
            raise RuntimeError(f"{path} not found: run `python -m kidsar.sharing.drive auth` once")
        state = json.loads(path.read_text())
        import googleapiclient  # noqa: F401 - fail now, not at the first photo, if the extra is missing

        def factory():
            from google.oauth2.credentials import Credentials

            # AuthorizedHttp refreshes the short-lived access token itself, from the refresh token.
            return _build_service(Credentials.from_authorized_user_info(state["token"], SCOPES))

        return cls(None, state.get("folder_id", ""), service_factory=factory)


def _build_service(creds):
    import google_auth_httplib2
    import httplib2
    from googleapiclient.discovery import build

    http = google_auth_httplib2.AuthorizedHttp(creds, http=httplib2.Http(timeout=TIMEOUT_S))
    return build("drive", "v3", http=http, cache_discovery=False)


def _write_private(path: Path, data: dict) -> None:
    """Write JSON readable only by this user (it holds a refresh token)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(data, fh, indent=2)
    tmp.replace(path)


def ensure_folder(service: Any, name: str, folder_id: Optional[str] = None) -> str:
    """Reuse `folder_id` if it still exists (and is not trashed), else create a folder named `name`."""
    if folder_id:
        try:
            f = service.files().get(fileId=folder_id, fields="id,trashed").execute()
            if not f.get("trashed"):
                return f["id"]
        except Exception as e:  # noqa: BLE001 - deleted or not ours any more: make a new one
            log.info("Drive folder %s not usable (%s); creating a new one", folder_id, e)
    f = service.files().create(body={"name": name, "mimeType": FOLDER_MIME}, fields="id").execute()
    return f["id"]


def auth(client_secrets: str, state_file: str = DEFAULT_STATE, folder: str = DEFAULT_FOLDER,
         open_browser: bool = True) -> dict:
    """One-time: Google sign-in, create (or reuse) the party folder, save token + folder id."""
    from google_auth_oauthlib.flow import InstalledAppFlow

    path = Path(state_file).expanduser()
    old = json.loads(path.read_text()) if path.exists() else {}
    flow = InstalledAppFlow.from_client_secrets_file(client_secrets, SCOPES)
    creds = flow.run_local_server(port=0, open_browser=open_browser)
    folder_id = ensure_folder(_build_service(creds), folder, old.get("folder_id"))
    state = {"token": json.loads(creds.to_json()), "folder_id": folder_id, "folder_name": folder}
    _write_private(path, state)
    return state


def main(argv: Optional[list[str]] = None) -> None:
    ap = argparse.ArgumentParser(prog="python -m kidsar.sharing.drive", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("auth", help="sign in once and create the party folder")
    a.add_argument("--client-secrets", required=True, help="OAuth client JSON (Desktop app) from Google Cloud")
    a.add_argument("--state", default=os.environ.get("KIDSAR_PHOTO_DRIVE_STATE", DEFAULT_STATE))
    a.add_argument("--folder", default=DEFAULT_FOLDER, help=f"Drive folder name (default: {DEFAULT_FOLDER!r})")
    a.add_argument("--no-browser", action="store_true", help="print the sign-in URL instead of opening it")
    t = sub.add_parser("test", help="upload a small test image and print its link")
    t.add_argument("--state", default=os.environ.get("KIDSAR_PHOTO_DRIVE_STATE", DEFAULT_STATE))
    args = ap.parse_args(argv)
    if args.cmd == "auth":
        st = auth(args.client_secrets, args.state, args.folder, open_browser=not args.no_browser)
        print(f"OK: folder {st['folder_name']!r} ({st['folder_id']}), state saved to {args.state}")
    else:
        import io
        import tempfile

        from PIL import Image

        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "kidsar-drive-test.jpg"
            buf = io.BytesIO()
            Image.new("RGB", (320, 180), (255, 210, 63)).save(buf, format="JPEG")
            p.write_bytes(buf.getvalue())
            print(DriveUploader.from_state(args.state).upload(p, "test"))


if __name__ == "__main__":
    main()
