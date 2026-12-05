"""Photo sharing prototypes (kidsar/sharing, open decisions Q2 and Q10). No network: Drive is a fake
service, or googleapiclient's own HttpMockSequence against its bundled Drive v3 description."""

import io
import json
import logging
import socket
import time
import urllib.request

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from kidsar.config import Settings
from kidsar.photos import PhotoStore
from kidsar.server import create_app
from kidsar.sharing import FallbackUploader, build_uploader, parse_modes
from kidsar.sharing import lan as lan_mod
from kidsar.sharing.drive import FOLDER_MIME, DriveUploader, ensure_folder
from kidsar.sharing.lan import LanLinker, LanServer, create_lan_app


def jpeg():
    buf = io.BytesIO()
    Image.new("RGB", (64, 36), (200, 30, 90)).save(buf, format="JPEG")
    return buf.getvalue()


def wait_done(store, pid, timeout=3.0):
    end = time.time() + timeout
    while store.get(pid).status == "uploading" and time.time() < end:
        time.sleep(0.01)
    return store.get(pid)


# --- switch ---------------------------------------------------------------------------------

@pytest.mark.parametrize("value,want", [("", []), ("none", []), ("drive", ["drive"]), ("lan", ["lan"]),
                                        ("Drive, LAN", ["drive", "lan"])])
def test_parse_modes(value, want):
    assert parse_modes(value) == want


@pytest.mark.parametrize("value", ["dropbox", "drive,photos", "none,lan"])
def test_parse_modes_rejects_typos(value):
    with pytest.raises(ValueError):
        parse_modes(value)


def test_build_uploader_per_mode(tmp_path, caplog):
    missing = str(tmp_path / "nope.json")
    assert build_uploader(Settings(photo_share="none")) is None
    assert isinstance(build_uploader(Settings(photo_share="lan")), LanLinker)
    # Drive not set up: logged and skipped, never a crash (the game must start anyway).
    with caplog.at_level(logging.ERROR):
        assert build_uploader(Settings(photo_share="drive", photo_drive_state=missing)) is None
    assert "drive" in caplog.text and "PHOTO_SHARING" in caplog.text
    up = build_uploader(Settings(photo_share="drive,lan", photo_drive_state=missing))
    assert isinstance(up, LanLinker)


def test_build_uploader_drive_then_lan(tmp_path):
    state = tmp_path / "drive.json"
    state.write_text(json.dumps({"token": {}, "folder_id": "F1"}))
    up = build_uploader(Settings(photo_share="drive,lan", photo_drive_state=str(state)))
    assert isinstance(up, FallbackUploader)
    assert [type(u).__name__ for u in up.uploaders] == ["DriveUploader", "LanLinker"]


class Boom:
    def upload(self, path, photo_id):
        raise RuntimeError("no internet")


class Fixed:
    def __init__(self, url): self.url = url
    def upload(self, path, photo_id): return f"{self.url}/{photo_id}"


def test_fallback_first_working_destination_wins(tmp_path):
    assert FallbackUploader([Fixed("a"), Fixed("b")]).upload(tmp_path, "x") == "a/x"
    assert FallbackUploader([Boom(), Fixed("b")]).upload(tmp_path, "x") == "b/x"
    with pytest.raises(RuntimeError, match="no internet"):
        FallbackUploader([Boom(), Boom()]).upload(tmp_path, "x")


def test_store_falls_back_to_the_nuc_page_when_drive_fails(tmp_path):
    store = PhotoStore(tmp_path, FallbackUploader([Boom(), LanLinker("http://192.168.1.50:8001")]))
    p = wait_done(store, store.save(jpeg()).id)
    assert p.status == "ready" and p.url == f"http://192.168.1.50:8001/p/{p.id}"


# --- Google Drive (mocked) --------------------------------------------------------------------

class _Call:
    def __init__(self, result): self.result = result
    def execute(self):
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


class FakeDrive:
    """Same call shape as googleapiclient's Drive v3 resource."""

    def __init__(self, link="https://drive.google.com/file/d/ABC/view?usp=drivesdk", get=None):
        self.created, self.shared, self.link, self._get = [], [], link, get

    def files(self): return self
    def permissions(self): return _Perms(self)

    def create(self, body, media_body=None, fields=None):
        self.created.append((body, media_body))
        if body.get("mimeType") == FOLDER_MIME:
            return _Call({"id": "NEWFOLDER"})
        return _Call({"id": "ABC", "webViewLink": self.link})

    def get(self, fileId, fields=None):
        return _Call(self._get if self._get is not None else {"id": fileId, "trashed": False})


class _Perms:
    def __init__(self, d): self.d = d
    def create(self, fileId, body, fields=None):
        self.d.shared.append((fileId, body))
        return _Call({"id": "perm"})


def test_drive_upload_goes_to_the_folder_and_is_link_shared(tmp_path):
    path = tmp_path / "20261205-120000_abcdefgh.jpg"
    path.write_bytes(jpeg())
    d = FakeDrive()
    url = DriveUploader(d, "FOLDER", media=lambda p: ("media", p)).upload(path, "abcdefgh")
    assert url == d.link
    body, media = d.created[0]
    assert body["parents"] == ["FOLDER"] and body["name"] == path.name and media == ("media", path)
    assert d.shared == [("ABC", {"type": "anyone", "role": "reader"})]


def test_drive_link_built_from_id_if_missing(tmp_path):
    path = tmp_path / "x.jpg"
    path.write_bytes(jpeg())
    url = DriveUploader(FakeDrive(link=None), "F", media=lambda p: p).upload(path, "x")
    assert url == "https://drive.google.com/file/d/ABC/view"


def test_drive_service_is_built_lazily_and_retried(tmp_path):
    path = tmp_path / "x.jpg"
    path.write_bytes(jpeg())
    tries = []

    def factory():
        tries.append(1)
        if len(tries) == 1:
            raise OSError("offline at boot")
        return FakeDrive()

    up = DriveUploader(None, "F", media=lambda p: p, service_factory=factory)
    assert tries == []  # nothing at start-up
    with pytest.raises(OSError):
        up.upload(path, "x")
    assert up.upload(path, "x").startswith("https://drive.google.com/")
    assert len(tries) == 2


def test_drive_from_state_needs_the_auth_step(tmp_path):
    with pytest.raises(RuntimeError, match="auth"):
        DriveUploader.from_state(str(tmp_path / "missing.json"))
    (tmp_path / "s.json").write_text(json.dumps({"token": {}}))
    with pytest.raises(ValueError, match="folder"):
        DriveUploader.from_state(str(tmp_path / "s.json"))


def test_ensure_folder_reuses_or_creates():
    assert ensure_folder(FakeDrive(), "Fiesta", "OLD") == "OLD"
    assert ensure_folder(FakeDrive(get={"id": "OLD", "trashed": True}), "Fiesta", "OLD") == "NEWFOLDER"
    d = FakeDrive()
    assert ensure_folder(d, "Fiesta") == "NEWFOLDER"
    assert d.created[0][0] == {"name": "Fiesta", "mimeType": FOLDER_MIME}


def test_drive_upload_against_the_real_client_library(tmp_path):
    """The real googleapiclient Drive v3 resource (bundled description, no network): checks that the
    request shapes DriveUploader uses are ones the library accepts."""
    discovery = pytest.importorskip("googleapiclient.discovery")
    from googleapiclient.http import HttpMockSequence

    path = tmp_path / "x.jpg"
    path.write_bytes(jpeg())
    http = HttpMockSequence([
        ({"status": "200"}, json.dumps({"id": "F9", "webViewLink": "https://drive.google.com/file/d/F9/view"})),
        ({"status": "200"}, json.dumps({"id": "perm"})),
    ])
    service = discovery.build("drive", "v3", http=http, static_discovery=True)
    assert DriveUploader(service, "FOLDER").upload(path, "x") == "https://drive.google.com/file/d/F9/view"
    # Bad request (e.g. folder deleted) raises, so the store falls back / reports "failed".
    http = HttpMockSequence([({"status": "404"}, json.dumps({"error": {"message": "File not found"}}))])
    service = discovery.build("drive", "v3", http=http, static_discovery=True)
    with pytest.raises(Exception, match="404"):
        DriveUploader(service, "GONE").upload(path, "x")


# --- photos page on the home Wi-Fi ------------------------------------------------------------

def test_lan_page_serves_only_photos(tmp_path):
    store = PhotoStore(tmp_path)
    p = store.save(jpeg())
    c = TestClient(create_lan_app(store))
    page = c.get(f"/p/{p.id}")
    assert page.status_code == 200 and f'/p/{p.id}.jpg' in page.text and "Descargar" in page.text
    img = c.get(f"/p/{p.id}.jpg")
    assert img.status_code == 200 and img.content == jpeg()
    assert c.get("/p/doesnotexist1").status_code == 404
    assert c.get("/p/..%2F..%2Fetc%2Fpasswd").status_code == 404
    # Nothing else from the game is reachable on this port, and there is no gallery.
    for path in ("/api/photo/" + p.id, "/api/floor", "/metrics", "/ws/stream", "/docs", "/openapi.json"):
        assert c.get(path).status_code == 404, path
    assert p.id not in c.get("/").text


def test_lan_linker_url(monkeypatch):
    assert LanLinker("http://10.0.0.5:8001/").upload(None, "abc") == "http://10.0.0.5:8001/p/abc"
    monkeypatch.setattr(lan_mod, "lan_ip", lambda: "192.168.0.20")
    assert LanLinker(port=8123).upload(None, "abc") == "http://192.168.0.20:8123/p/abc"


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_lan_server_runs_in_the_background(tmp_path):
    store = PhotoStore(tmp_path)
    p = store.save(jpeg())
    port = free_port()
    srv = LanServer(store, "127.0.0.1", port)
    srv.start()
    try:
        end = time.time() + 5
        while not srv.server.started and time.time() < end:
            time.sleep(0.05)
        body = urllib.request.urlopen(f"http://127.0.0.1:{port}/p/{p.id}.jpg", timeout=2).read()
        assert body == jpeg()
    finally:
        srv.stop()


# --- wired into the game server ---------------------------------------------------------------

class FakePipe:
    floor = None
    def start(self): pass
    def stop(self): pass


def test_game_server_lan_mode_gives_a_qr(tmp_path):
    s = Settings(photo_dir=str(tmp_path), photo_share="lan", photo_lan_url="http://192.168.1.50:8001",
                 floor_file=str(tmp_path / "floor.json"))
    with TestClient(create_app(s, pipeline=FakePipe(), start_lan=False)) as c:
        assert c.get("/api/photo/share").json() == {"modes": ["lan"], "uploader": "LanLinker"}
        pid = c.post("/api/photo", content=jpeg()).json()["id"]
        end = time.time() + 2
        while (st := c.get(f"/api/photo/{pid}").json())["status"] == "uploading" and time.time() < end:
            time.sleep(0.01)
        assert st == {"id": pid, "status": "ready", "url": f"http://192.168.1.50:8001/p/{pid}", "error": None}
        assert c.get(f"/api/photo/{pid}/qr.svg").text.startswith("<svg")


def test_game_server_rejects_a_typo_in_the_switch(tmp_path):
    with pytest.raises(ValueError):
        create_app(Settings(photo_share="dirve", photo_dir=str(tmp_path)), pipeline=FakePipe())
