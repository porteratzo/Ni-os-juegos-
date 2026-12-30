"""Imports a "party pack" of extra art (ARCHITECTURE.md D35): costumes, picture frames, backgrounds.

    party-pack/
      pack.json                 {"costumes": [{"id", "name"}], "frames": [...], "backgrounds": [...]}
      costumes/<id>/            torso, head, head_back, hand, foot, thumb (.png), manifest.json, optional cape.png
      frames/<id>.png           1920x1080, open middle, blank ribbon at the top
      backgrounds/<id>.png      1920x1080, no transparency

The pack comes from somewhere else, so nothing in it is trusted: files are read into memory by name
(never unpacked to a path the pack chose), only PNG and JSON are looked at, every picture is decoded and
saved again, and a manifest may only hold the fields below (in particular no "script").

Everything lands in the git-ignored assets/private/: costumes in <id>/ like other private art, the rest
and the list of what was imported in _pack/. Command line: scripts/import_art.py.
"""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any, Callable, Optional

import numpy as np
from PIL import Image

REPO = Path(__file__).resolve().parents[2]
KINDS = ("costumes", "frames", "backgrounds")
PACK_DIR = "_pack"  # ids start with a letter, so no costume can have this name
SCREEN = (1920, 1080)
COSTUME_FILES = {"torso.png": (416, 494), "head.png": (616, 638), "head_back.png": (616, 638),
                 "hand.png": (211, 299), "foot.png": (220, 242), "thumb.png": (420, 420)}
OPTIONAL_FILES = {"cape.png": (600, 700)}
FACE_HOLE = (238, 335, 378, 435)  # x0, y0, x1, y1 in head.png: where the kid's face shows
FRAME_MIDDLE = (300, 220, 1620, 820)
RIBBON = (380, 35, 1540, 145)

MAX_FILE = 20 * 1024 * 1024
MAX_TOTAL = 1024 * 1024 * 1024
MAX_FILES = 2000
MAX_ITEMS = 40
MAX_SIDE = 4096

ID = re.compile(r"[a-z][a-z0-9-]{1,30}")
ANCHORS = ("head", "face", "shoulders", "hand", "foot")  # frontend/shared/attachments.js
NUMBERS = {"width": (0.05, 10), "width_per_head": (0.05, 10), "height_per_torso": (0.05, 10), "offset_x": (-5, 5),
           "offset_y": (-5, 5), "pivot_y": (0, 1), "rotate_scale": (0, 2)}


class PackError(Exception):
    """The pack cannot be read at all."""


@dataclass
class Report:
    errors: dict[str, list[str]] = field(default_factory=dict)  # "costumes/dragon" -> what is wrong
    warnings: list[str] = field(default_factory=list)
    installed: dict[str, list[str]] = field(default_factory=lambda: {k: [] for k in KINDS})


# ---------------------------------------------------------------- reading the folder or zip

def _clean(name: str) -> Optional[str]:
    """A safe relative name, or None for one that points outside the pack."""
    p = PurePosixPath(name.replace("\\", "/"))
    if p.is_absolute() or ".." in p.parts or ":" in name or "\0" in name:
        return None
    return str(p)


def _junk(name: str) -> bool:
    return any(part == "__MACOSX" or (part.startswith(".") and part != "..") for part in PurePosixPath(name).parts) \
        or name.endswith("Thumbs.db")


class PackFiles:
    """The files of a pack by relative name. Reads never go past MAX_FILE bytes."""

    def __init__(self, path: Path):
        self._read: dict[str, Callable[[], bytes]] = {}
        self._zip: Optional[zipfile.ZipFile] = None
        self.skipped: list[str] = []
        total = 0
        for name, size, read in (self._folder(path) if path.is_dir() else self._zipped(path)):
            total += size
            if len(self._read) >= MAX_FILES or total > MAX_TOTAL:
                raise PackError("the pack is too big (more than 2000 files or 1 GB)")
            self._read[name] = read
        # The zip often holds one folder with everything in it.
        roots = sorted((n for n in self._read if PurePosixPath(n).name == "pack.json"), key=lambda n: n.count("/"))
        if not roots:
            raise PackError("pack.json is missing")
        root = roots[0][: -len("pack.json")]
        self.skipped += [n for n in self._read if not n.startswith(root)]
        self._read = {n[len(root):]: r for n, r in self._read.items() if n.startswith(root)}

    def _folder(self, path: Path):
        for base, dirs, files in os.walk(path, followlinks=False):
            dirs[:] = sorted(d for d in dirs if not (Path(base) / d).is_symlink())
            for f in sorted(files):
                full = Path(base) / f
                name = full.relative_to(path).as_posix()
                if _junk(name):
                    continue
                if not stat.S_ISREG(full.lstat().st_mode):
                    self.skipped.append(name)
                    continue

                def read(full=full) -> bytes:
                    with open(full, "rb") as fh:
                        return fh.read(MAX_FILE + 1)
                yield name, full.stat().st_size, read

    def _zipped(self, path: Path):
        try:
            self._zip = zipfile.ZipFile(path)
        except (OSError, zipfile.BadZipFile) as e:
            raise PackError(f"cannot open {path.name}: {e}") from None
        for info in self._zip.infolist():
            if info.is_dir() or _junk(info.filename):
                continue
            name = _clean(info.filename)
            if name is None or stat.S_ISLNK(info.external_attr >> 16):
                self.skipped.append(info.filename)
                continue

            def read(info=info) -> bytes:
                with self._zip.open(info) as fh:
                    return fh.read(MAX_FILE + 1)  # stops here even if the zip lies about the size
            yield name, info.file_size, read

    def __contains__(self, name: str) -> bool:
        return name in self._read

    def names(self) -> list[str]:
        return list(self._read)

    def read(self, name: str) -> bytes:
        try:
            data = self._read[name]()
        except (OSError, RuntimeError, NotImplementedError, zipfile.BadZipFile, EOFError, ValueError) as e:
            raise ValueError(f"cannot be read ({e})") from None
        except Exception as e:  # zlib.error, lzma.LZMAError: a damaged zip entry
            raise ValueError(f"is damaged ({e})") from None
        if len(data) > MAX_FILE:
            raise ValueError("is bigger than 20 MB")
        return data

    def close(self) -> None:
        if self._zip:
            self._zip.close()


# ---------------------------------------------------------------- checks

def load_png(data: bytes, size: tuple[int, int], warn: Callable[[str], None]) -> Image.Image:
    """The picture as RGBA in exactly `size`. ValueError says what is wrong."""
    try:
        im = Image.open(io.BytesIO(data), formats=["PNG"])
        if max(im.size) > MAX_SIDE:
            raise ValueError(f"is {im.width}x{im.height}, must be {size[0]}x{size[1]}")
        im.load()
        im = im.convert("RGBA")
    except ValueError:
        raise
    except Exception:  # Pillow raises many types for a damaged file
        raise ValueError("is not a valid PNG picture") from None
    if im.size == size:
        return im
    same_shape = abs(im.width / im.height - size[0] / size[1]) <= 0.01 * size[0] / size[1]
    if not same_shape or im.width < size[0] or im.height < size[1]:
        raise ValueError(f"is {im.width}x{im.height}, must be {size[0]}x{size[1]}")
    warn(f"was {im.width}x{im.height}, shrunk to {size[0]}x{size[1]}")
    return im.resize(size, Image.LANCZOS)


def _alpha(im: Image.Image, box=None) -> np.ndarray:
    return np.asarray((im.crop(box) if box else im).getchannel("A"))


def check_piece(im: Image.Image, name: str) -> None:
    a = _alpha(im)
    if (a < 30).mean() < 0.05:
        raise ValueError("has no transparent background (a white or checkerboard background is drawn in)")
    if (a > 200).mean() < 0.02:
        raise ValueError("is empty")
    if name == "head.png" and (_alpha(im, FACE_HOLE) < 30).mean() < 0.95:
        raise ValueError("covers the face: the hole around (308, 385) must be transparent")


def check_frame(im: Image.Image) -> None:
    if (_alpha(im, FRAME_MIDDLE) < 30).mean() < 0.98:
        raise ValueError("covers the middle: x 300 to 1620, y 220 to 820 must be transparent")
    if (_alpha(im, RIBBON) > 200).mean() < 0.9:
        raise ValueError("has no ribbon for the names at the top: x 380 to 1540, y 35 to 145 must be filled")


def check_background(im: Image.Image) -> None:
    if _alpha(im).min() < 250:
        raise ValueError("has transparent parts, a background must be fully opaque")


def _json(data: bytes) -> Any:
    try:
        return json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError) as e:
        raise ValueError(f"is not valid JSON ({e})") from None


def check_manifest(m: Any, images: set[str]) -> dict:
    """The manifest with only known fields, or ValueError. Same rules as validateManifest() on the TV
    page, plus limits, because a bad value there would break the costume at the party."""
    if not isinstance(m, dict):
        raise ValueError("must be a JSON object")
    extra = set(m) - {"name", "thumbnail", "attachments"}
    if extra:
        raise ValueError(f"has fields that are not allowed: {', '.join(sorted(extra))}")
    if m.get("thumbnail", "thumb.png") != "thumb.png":
        raise ValueError('"thumbnail" must be "thumb.png"')
    items = m.get("attachments")
    if not isinstance(items, list) or not 1 <= len(items) <= 12:
        raise ValueError('"attachments" must be a list of 1 to 12 pieces')
    out = []
    for i, a in enumerate(items, 1):
        where = f"piece {i}"
        if not isinstance(a, dict):
            raise ValueError(f"{where} must be a JSON object")
        limb = a.get("anchor") in ("hand", "foot")
        choices = {"anchor": ANCHORS, "align": ("top", "center", "bottom"), "side": ("both", "left", "right"),
                   "rotate_with": ("limb", "none") if limb else ("shoulders", "eyes"),
                   "image": images, "back_image": images}
        for k, v in a.items():
            if k in choices:
                if not isinstance(v, str) or v not in choices[k]:
                    raise ValueError(f'{where}: "{k}" is {v!r}, must be one of {", ".join(sorted(choices[k]))}')
            elif k in NUMBERS:
                lo, hi = NUMBERS[k]
                if isinstance(v, bool) or not isinstance(v, (int, float)) or not lo <= v <= hi:
                    raise ValueError(f'{where}: "{k}" is {v!r}, must be a number from {lo} to {hi}')
            else:
                raise ValueError(f'{where}: "{k}" is not a known field')
        if "image" not in a or "anchor" not in a:
            raise ValueError(f'{where} needs "image" and "anchor"')
        if "side" in a and not limb:
            raise ValueError(f'{where}: "side" is only for hands and feet')
        if "width" not in a and "width_per_head" not in a:
            raise ValueError(f'{where} needs "width"')
        out.append(a)
    return {"thumbnail": "thumb.png", "attachments": out}


# ---------------------------------------------------------------- import

def read_installed(private: Path) -> dict[str, list[dict[str, str]]]:
    """What has been imported so far: {"costumes": [{"id", "name"}], ...}. Never raises."""
    out: dict[str, list[dict[str, str]]] = {k: [] for k in KINDS}
    try:
        data = json.loads((private / PACK_DIR / "pack.json").read_text("utf-8"))
        for k in KINDS:
            for item in data.get(k, []):
                if ID.fullmatch(item["id"]) and isinstance(item["name"], str):
                    out[k].append({"id": item["id"], "name": item["name"]})
    except FileNotFoundError:
        pass
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return {k: [] for k in KINDS}
    return out


def built_in(frontend: Path = REPO / "frontend") -> dict[str, set[str]]:
    """Ids the game already uses."""
    display = frontend / "display"
    return {"costumes": {d.name for d in (frontend / "effects").iterdir() if d.is_dir()},
            "frames": {f.stem for f in (display / "frames").glob("*.svg")} | {"off"},
            "backgrounds": {f.stem for f in (display / "backgrounds").glob("*.svg")} | {"off"}}


def _entries(pack: Any, report: Report) -> dict[str, list[tuple[str, str]]]:
    if not isinstance(pack, dict):
        raise PackError("pack.json must be a JSON object")
    out: dict[str, list[tuple[str, str]]] = {k: [] for k in KINDS}
    for k in sorted(set(pack) - set(KINDS)):
        report.warnings.append(f'pack.json: "{str(k)[:40]}" is ignored')
    for kind in KINDS:
        items = pack.get(kind, [])
        if not isinstance(items, list) or len(items) > MAX_ITEMS:
            raise PackError(f'pack.json: "{kind}" must be a list of at most {MAX_ITEMS} items')
        seen = set()
        for n, item in enumerate(items, 1):
            id_, name = (item.get("id"), item.get("name")) if isinstance(item, dict) else (None, None)
            where = f"pack.json, {kind} number {n}"
            if not isinstance(id_, str) or not ID.fullmatch(id_):
                report.errors[where] = [f"id {str(id_)[:40]!r} must be 2 to 31 lowercase letters, digits or dashes"]
            elif id_ in seen:
                report.errors[where] = [f"{id_} is listed twice"]
            elif not isinstance(name, str) or not name.strip() or len(name) > 30 or not name.isprintable():
                report.errors[where] = [f"{id_} needs a name of 1 to 30 characters"]
            else:
                seen.add(id_)
                out[kind].append((id_, name.strip()))
    if not any(out.values()) and not report.errors:
        raise PackError("pack.json lists nothing to import")
    return out


def import_pack(path: Path, private: Path = REPO / "assets" / "private", *, skip_bad: bool = False,
                check_only: bool = False, frontend: Path = REPO / "frontend") -> Report:
    """Checks the whole pack, then installs it. With a problem anywhere nothing is installed, unless
    `skip_bad`: then only the items without problems are. Importing an id again replaces it."""
    report = Report()
    files = PackFiles(Path(path))
    try:
        try:
            pack = _json(files.read("pack.json"))
        except ValueError as e:
            raise PackError(f"pack.json {e}") from None
        entries = _entries(pack, report)
        reserved, before = built_in(frontend), read_installed(private)
        mine = {i["id"] for i in before["costumes"]}
        used = {"pack.json"}
        private.mkdir(parents=True, exist_ok=True)
        # Built next to its final place, so installing is only renames.
        with tempfile.TemporaryDirectory(prefix="_import-", dir=private) as tmp:
            staged: dict[str, list[tuple[str, str]]] = {k: [] for k in KINDS}
            for kind in KINDS:
                (Path(tmp) / kind).mkdir()
                for id_, name in entries[kind]:
                    key, problems = f"{kind}/{id_}", []
                    if id_ in reserved[kind]:
                        problems.append("this id is already used by the game, choose another")
                    elif kind == "costumes" and id_ not in mine and (private / id_).exists():
                        problems.append(f"assets/private/{id_}/ already exists and was not imported from a pack")
                    if kind == "costumes":
                        problems += _stage_costume(files, id_, name, Path(tmp) / kind / id_, report, used)
                    else:
                        problems += _stage_picture(files, kind, id_, Path(tmp) / kind, report, used)
                    if problems:
                        report.errors[key] = problems
                    else:
                        staged[kind].append((id_, name))
            for n in sorted(files.skipped)[:20]:
                report.warnings.append(f"{n[:120]!r} skipped (outside the pack folder, or a link)")
            for n in sorted(set(files.names()) - used)[:20]:
                report.warnings.append(f"{n[:120]!r} is not used (not in pack.json, or not a file the game knows)")
            if check_only or (report.errors and not skip_bad):
                return report
            _install(Path(tmp), staged, before, private)
            report.installed = {k: [i for i, _ in staged[k]] for k in KINDS}
        return report
    finally:
        files.close()


def _stage_costume(files: PackFiles, id_: str, name: str, out: Path, report: Report, used: set[str]) -> list[str]:
    problems, base = [], f"costumes/{id_}/"
    out.mkdir()
    present = {f: s for f, s in OPTIONAL_FILES.items() if base + f in files}
    for f, size in {**COSTUME_FILES, **present}.items():
        used.add(base + f)
        if base + f not in files:
            problems.append(f"{f} is missing")
            continue
        try:
            im = load_png(files.read(base + f), size, lambda w, f=f: report.warnings.append(f"{base}{f} {w}"))
            check_piece(im, f)
            im.save(out / f)
        except ValueError as e:
            problems.append(f"{f} {e}")
    used.add(base + "manifest.json")
    if base + "manifest.json" not in files:
        return problems + ["manifest.json is missing"]
    try:
        m = check_manifest(_json(files.read(base + "manifest.json")), set(COSTUME_FILES) | set(present))
    except ValueError as e:
        return problems + [f"manifest.json {e}"]
    shown = {a[k] for a in m["attachments"] for k in ("image", "back_image") if k in a}
    for f in sorted((set(COSTUME_FILES) | set(present)) - shown - {"thumb.png"}):
        report.warnings.append(f"{base}{f} is not in manifest.json, so it will not be shown")
    (out / "manifest.json").write_text(json.dumps({"name": name, **m}, ensure_ascii=False, indent=2), "utf-8")
    return problems


def _stage_picture(files: PackFiles, kind: str, id_: str, out: Path, report: Report, used: set[str]) -> list[str]:
    f = f"{kind}/{id_}.png"
    used.add(f)
    if f not in files:
        return [f"{f} is missing"]
    try:
        im = load_png(files.read(f), SCREEN, lambda w: report.warnings.append(f"{f} {w}"))
        (check_frame if kind == "frames" else check_background)(im)
        (im if kind == "frames" else im.convert("RGB")).save(out / f"{id_}.png")
    except ValueError as e:
        return [f"{id_}.png {e}"]
    return []


def _install(tmp: Path, staged, before, private: Path) -> None:
    pack = private / PACK_DIR
    for kind in KINDS:
        if kind != "costumes":
            (pack / kind).mkdir(parents=True, exist_ok=True)
        for id_, _ in staged[kind]:
            if kind == "costumes":
                if (private / id_).exists():
                    shutil.rmtree(private / id_)
                os.replace(tmp / kind / id_, private / id_)
            else:
                os.replace(tmp / kind / f"{id_}.png", pack / kind / f"{id_}.png")
    merged = {}
    for kind in KINDS:
        items = {i["id"]: i["name"] for i in before[kind]}
        items.update(staged[kind])
        merged[kind] = [{"id": i, "name": n} for i, n in items.items()]
    # Last and in one step: the game only shows what this list names.
    (tmp / "pack.json").write_text(json.dumps(merged, ensure_ascii=False, indent=2), "utf-8")
    os.replace(tmp / "pack.json", pack / "pack.json")


def remove_pack(private: Path = REPO / "assets" / "private") -> int:
    """Deletes everything that was imported (and nothing else). Returns how many items."""
    items = read_installed(private)
    for i in items["costumes"]:
        shutil.rmtree(private / i["id"], ignore_errors=True)
    if (private / PACK_DIR).is_dir():
        shutil.rmtree(private / PACK_DIR)
    return sum(len(v) for v in items.values())
