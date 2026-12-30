import io
import json
import zipfile

import pytest
from fastapi.testclient import TestClient
from PIL import Image, ImageDraw

import kidsar.server as srv
from kidsar import art_pack
from kidsar.art_pack import COSTUME_FILES, PackError, import_pack, read_installed, remove_pack
from kidsar.config import Settings

MANIFEST = {"name": "x", "thumbnail": "thumb.png", "attachments": [
    {"image": "torso.png", "anchor": "shoulders", "width": 1.6, "height_per_torso": 1.25, "rotate_with": "shoulders"},
    {"image": "foot.png", "anchor": "foot", "width": 1.3, "pivot_y": 0.47, "rotate_scale": 0.4},
    {"image": "head.png", "anchor": "face", "width": 3.08, "pivot_y": 0.6, "back_image": "head_back.png"},
    {"image": "hand.png", "anchor": "hand", "width": 1.2, "pivot_y": 0.67}]}


def png(size, mode="RGBA", fill=(0, 0, 0, 0), boxes=()):
    im = Image.new(mode, size, fill)
    for box, colour in boxes:
        ImageDraw.Draw(im).rectangle(box, fill=colour)
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


RED, CLEAR = (200, 30, 30, 255), (0, 0, 0, 0)


def piece(name, size):
    w, h = size
    boxes = [((w // 5, h // 10, w * 4 // 5, h * 9 // 10), RED)]
    if name == "head.png":
        boxes.append(((210, 300, 400, 470), CLEAR))
    return png(size, boxes=boxes)


def good_pack():
    f = {f"costumes/dragon/{n}": piece(n, s) for n, s in COSTUME_FILES.items()}
    f["costumes/dragon/manifest.json"] = json.dumps(MANIFEST).encode()
    f["frames/selva.png"] = png((1920, 1080), fill=RED, boxes=[((200, 170, 1720, 900), CLEAR)])
    f["backgrounds/bosque.png"] = png((1920, 1080), "RGB", (10, 120, 40))
    f["pack.json"] = json.dumps({"costumes": [{"id": "dragon", "name": "Dragón"}],
                                 "frames": [{"id": "selva", "name": "Selva"}],
                                 "backgrounds": [{"id": "bosque", "name": "Bosque"}]}).encode()
    return f


def zipped(tmp_path, files, prefix="party-pack/", name="p.zip"):
    with zipfile.ZipFile(tmp_path / name, "w") as z:
        for n, data in files.items():
            z.writestr(prefix + n, data)
    return tmp_path / name


@pytest.fixture
def private(tmp_path):
    return tmp_path / "private"


@pytest.mark.parametrize("as_zip", [True, False])
def test_a_good_pack_is_installed_from_a_zip_or_a_folder(tmp_path, private, as_zip):
    files = good_pack()
    if as_zip:
        src = zipped(tmp_path, files)
    else:
        src = tmp_path / "folder"
        for n, data in files.items():
            (src / n).parent.mkdir(parents=True, exist_ok=True)
            (src / n).write_bytes(data)
    r = import_pack(src, private)
    assert r.errors == {} and r.warnings == []
    assert r.installed == {"costumes": ["dragon"], "frames": ["selva"], "backgrounds": ["bosque"]}
    m = json.loads((private / "dragon" / "manifest.json").read_text("utf-8"))
    assert m["name"] == "Dragón" and len(m["attachments"]) == 4
    assert read_installed(private)["frames"] == [{"id": "selva", "name": "Selva"}]
    assert sorted(p.name for p in private.iterdir()) == ["_pack", "dragon"]  # no leftovers


def test_the_game_lists_and_serves_what_was_imported_without_a_restart(tmp_path, private, monkeypatch):
    monkeypatch.setattr(srv, "PRIVATE_ART", private)
    s = Settings(photo_dir=str(tmp_path / "ph"), floor_file=str(tmp_path / "f.json"))
    with TestClient(srv.create_app(s)) as c:
        assert c.get("/api/art-pack").json() == {"costumes": [], "frames": [], "backgrounds": []}
        import_pack(zipped(tmp_path, good_pack()), private)
        assert c.get("/api/art-pack").json()["costumes"] == [{"id": "dragon", "name": "Dragón"}]
        assert "head.png" in c.get("/api/private-art").json()["art"]["dragon"]
        assert "_pack" not in c.get("/api/private-art").json()["art"]
        assert c.get("/private-art/dragon/head.png").status_code == 200
        assert c.get("/private-art/_pack/frames/selva.png").status_code == 200


def bad(change, value=None):
    f = good_pack()
    if callable(value):
        value = value(f)
    if value is None:
        del f[change]
    else:
        f[change] = value
    return f


def manifest(**kw):
    m = json.loads(json.dumps(MANIFEST))
    m["attachments"][0].update(kw)
    return json.dumps(m).encode()


C = "costumes/dragon/"
@pytest.mark.parametrize("files,item,says", [
    (lambda: bad(C + "hand.png"), "costumes/dragon", "hand.png is missing"),
    (lambda: bad(C + "manifest.json"), "costumes/dragon", "manifest.json is missing"),
    (lambda: bad(C + "torso.png", piece("torso.png", (500, 500))), "costumes/dragon", "is 500x500, must be 416x494"),
    (lambda: bad(C + "torso.png", piece("torso.png", (208, 247))), "costumes/dragon", "must be 416x494"),
    (lambda: bad(C + "torso.png", png((416, 494), "RGB", (255, 255, 255))), "costumes/dragon", "no transparent background"),
    (lambda: bad(C + "torso.png", png((416, 494))), "costumes/dragon", "is empty"),
    (lambda: bad(C + "head.png", piece("x", (616, 638))), "costumes/dragon", "covers the face"),
    (lambda: bad(C + "foot.png", b"<svg onload=alert(1)>"), "costumes/dragon", "not a valid PNG"),
    (lambda: bad(C + "foot.png", piece("foot.png", (220, 242))[:300]), "costumes/dragon", "not a valid PNG"),
    (lambda: bad(C + "manifest.json", b"{"), "costumes/dragon", "not valid JSON"),
    (lambda: bad(C + "manifest.json", json.dumps({**MANIFEST, "script": "x.js"}).encode()), "costumes/dragon", "script"),
    (lambda: bad(C + "manifest.json", manifest(image="../../secret.png")), "costumes/dragon", "must be one of"),
    (lambda: bad(C + "manifest.json", manifest(anchor="tail")), "costumes/dragon", "must be one of"),
    (lambda: bad(C + "manifest.json", manifest(width=500)), "costumes/dragon", "number from"),
    (lambda: bad(C + "manifest.json", manifest(width=float("nan"))), "costumes/dragon", "number from"),
    (lambda: bad("frames/selva.png", png((1920, 1080), fill=RED)), "frames/selva", "covers the middle"),
    (lambda: bad("frames/selva.png", png((1920, 1080), boxes=[((0, 900, 1919, 1079), RED)])), "frames/selva", "no ribbon"),
    (lambda: bad("backgrounds/bosque.png", png((1920, 1080))), "backgrounds/bosque", "fully opaque"),
])
def test_a_bad_file_is_named_and_nothing_is_installed(tmp_path, private, files, item, says):
    src = zipped(tmp_path, files())
    r = import_pack(src, private)
    assert any(says in p for p in r.errors[item]), r.errors
    assert list(private.iterdir()) == []
    good = import_pack(src, private, skip_bad=True).installed  # the other two still go in
    assert sum(map(len, good.values())) == 2 and item.split("/")[1] not in good[item.split("/")[0]]


@pytest.mark.parametrize("id_", ["../x", "Dragon", "a", "_pack", "con espacio", 5, None])
def test_odd_ids_are_refused(tmp_path, private, id_):
    f = {"pack.json": json.dumps({"costumes": [{"id": id_, "name": "X"}]}).encode()}
    r = import_pack(zipped(tmp_path, f), private)
    assert len(r.errors) == 1 and list(private.iterdir()) == []


def test_built_in_art_and_hand_placed_private_art_are_never_replaced(tmp_path, private):
    files = {k.replace("dragon", "jaguar"): v for k, v in good_pack().items()}
    files["pack.json"] = files["pack.json"].replace(b"dragon", b"jaguar").replace(b"selva", b"cake")
    r = import_pack(zipped(tmp_path, files), private)
    assert "already used" in r.errors["costumes/jaguar"][0] and "already used" in r.errors["frames/cake"][0]
    (private / "dragon").mkdir()
    r = import_pack(zipped(tmp_path, good_pack()), private)
    assert "was not imported" in r.errors["costumes/dragon"][0]


def test_a_zip_cannot_write_outside_or_smuggle_links(tmp_path, private):
    src = zipped(tmp_path, good_pack())
    with zipfile.ZipFile(src, "a") as z:
        z.writestr("../../evil.png", b"x")
        z.writestr("/abs.png", b"x")
        z.writestr("party-pack/run.sh", b"x")
        link = zipfile.ZipInfo("party-pack/costumes/link.png")
        link.external_attr = 0o120777 << 16
        z.writestr(link, "/etc/passwd")
    r = import_pack(src, private)
    assert r.errors == {} and len(r.warnings) == 4
    assert not (tmp_path / "evil.png").exists() and not (tmp_path.parent / "evil.png").exists()
    assert not list(private.rglob("*.sh"))


def test_oversized_files_and_packs_are_refused(tmp_path, private, monkeypatch):
    src = zipped(tmp_path, good_pack())
    monkeypatch.setattr(art_pack, "MAX_TOTAL", 1000)
    with pytest.raises(PackError, match="too big"):
        import_pack(src, private)
    monkeypatch.undo()
    monkeypatch.setattr(art_pack, "MAX_FILE", 600)
    r = import_pack(src, private)
    assert any("bigger than" in p for v in r.errors.values() for p in v)


def test_not_a_pack(tmp_path, private):
    (tmp_path / "x.zip").write_bytes(b"nope")
    with pytest.raises(PackError, match="cannot open"):
        import_pack(tmp_path / "x.zip", private)
    with pytest.raises(PackError, match="pack.json is missing"):
        import_pack(zipped(tmp_path, {"a.png": b"x"}), private)
    with pytest.raises(PackError, match="nothing to import"):
        import_pack(zipped(tmp_path, {"pack.json": b"{}"}), private)


def test_a_bigger_picture_of_the_same_shape_is_shrunk(tmp_path, private):
    f = bad(C + "thumb.png", piece("thumb.png", (1024, 1024)))
    r = import_pack(zipped(tmp_path, f), private)
    assert r.errors == {} and "shrunk" in r.warnings[0]
    assert Image.open(private / "dragon" / "thumb.png").size == (420, 420)


def test_a_second_pack_adds_and_replaces_and_remove_takes_only_imported_art(tmp_path, private):
    import_pack(zipped(tmp_path, good_pack()), private)
    second = {k: v for k, v in good_pack().items() if k.startswith("frames/")}
    second["frames/luna.png"] = second["frames/selva.png"]
    second["pack.json"] = json.dumps({"frames": [{"id": "luna", "name": "Luna"}, {"id": "selva", "name": "Selva 2"}]}).encode()
    import_pack(zipped(tmp_path, second), private)
    now = read_installed(private)
    assert [i["id"] for i in now["costumes"]] == ["dragon"]
    assert now["frames"] == [{"id": "selva", "name": "Selva 2"}, {"id": "luna", "name": "Luna"}]
    (private / "celeste").mkdir()
    assert remove_pack(private) == 4
    assert [p.name for p in private.iterdir()] == ["celeste"]


def test_check_only_installs_nothing(tmp_path, private):
    r = import_pack(zipped(tmp_path, good_pack()), private, check_only=True)
    assert r.errors == {} and list(private.iterdir()) == []
