import io
import time

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from kidsar.config import Settings
from kidsar.photos import PhotoStore, qr_svg
from kidsar.server import create_app


def jpeg(w=64, h=36):
    buf = io.BytesIO()
    Image.new("RGB", (w, h), (200, 30, 90)).save(buf, format="JPEG")
    return buf.getvalue()


class FakeUploader:
    def __init__(self, fail=False):
        self.fail, self.calls = fail, []
    def upload(self, path, photo_id):
        self.calls.append(path)
        if self.fail:
            raise RuntimeError("no internet")
        return f"https://example.test/p/{photo_id}"


def wait_status(store, pid, want, timeout=2.0):
    end = time.time() + timeout
    while store.get(pid).status != want and time.time() < end:
        time.sleep(0.01)
    return store.get(pid)


def test_save_keeps_a_local_copy_without_uploader(tmp_path):
    store = PhotoStore(tmp_path)
    p = store.save(jpeg())
    assert p.status == "saved" and p.url is None
    assert p.path.read_bytes() == jpeg() and p.path.parent == tmp_path
    # Found again after a restart (new store, same folder).
    assert PhotoStore(tmp_path).get(p.id).path == p.path


def test_rejects_non_jpeg_and_bad_ids(tmp_path):
    store = PhotoStore(tmp_path)
    with pytest.raises(ValueError):
        store.save(b"GIF89a....")
    assert store.get("../../etc/passwd") is None
    assert list(tmp_path.iterdir()) == []


def test_upload_gives_a_share_url(tmp_path):
    up = FakeUploader()
    store = PhotoStore(tmp_path, up)
    p = store.save(jpeg())
    p = wait_status(store, p.id, "ready")
    assert p.url.endswith(p.id) and up.calls == [p.path]


def test_failed_upload_keeps_the_photo(tmp_path):
    store = PhotoStore(tmp_path, FakeUploader(fail=True))
    p = wait_status(store, store.save(jpeg()).id, "failed")
    assert "no internet" in p.error and p.path.exists()


def test_qr_svg_is_svg():
    assert qr_svg("https://example.test/p/abc").lstrip().startswith("<svg")


def test_qr_svg_loads_as_an_image():
    # Regression: the TV draws the QR via <img src=qr.svg>; without the SVG namespace the browser
    # refuses to render it and the TV fell back to "¡Foto guardada!" even with a share link.
    import xml.etree.ElementTree as ET

    root = ET.fromstring(qr_svg("https://example.test/p/abc"))
    assert root.tag == "{http://www.w3.org/2000/svg}svg"


def test_photo_endpoints(tmp_path):
    s = Settings(width=160, height=90, floor_file=str(tmp_path / "f.json"), photo_dir=str(tmp_path))
    store = PhotoStore(tmp_path, FakeUploader())
    with TestClient(create_app(s, photos=store)) as c:
        assert c.post("/api/photo", content=b"nope").status_code == 400
        r = c.post("/api/photo", content=jpeg(), headers={"content-type": "image/jpeg"})
        assert r.status_code == 201
        pid = r.json()["id"]
        wait_status(store, pid, "ready")
        st = c.get(f"/api/photo/{pid}").json()
        assert st["status"] == "ready" and st["url"]
        assert c.get(f"/api/photo/{pid}/image.jpg").content == jpeg()
        assert c.get(f"/api/photo/{pid}/qr.svg").headers["content-type"].startswith("image/svg")
        assert c.get("/api/photo/AAAAAAAAAAAA").status_code == 404


def test_no_qr_without_a_share_link(tmp_path):
    s = Settings(width=160, height=90, floor_file=str(tmp_path / "f.json"), photo_dir=str(tmp_path))
    with TestClient(create_app(s)) as c:
        pid = c.post("/api/photo", content=jpeg()).json()["id"]
        assert c.get(f"/api/photo/{pid}").json()["status"] == "saved"
        assert c.get(f"/api/photo/{pid}/qr.svg").status_code == 404
