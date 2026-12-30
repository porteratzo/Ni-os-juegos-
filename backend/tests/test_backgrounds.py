import importlib.util
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("make_backgrounds", ROOT / "scripts" / "make_backgrounds.py")
bg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bg)


def test_the_four_committed_scenes_match_the_generator(tmp_path, monkeypatch):
    monkeypatch.setattr(bg, "OUT", tmp_path)
    bg.main()
    committed = ROOT / "frontend" / "display" / "backgrounds"
    assert sorted(f.name for f in committed.glob("*.svg")) == ["beach.svg", "city.svg", "garden.svg", "space.svg"]
    for f in tmp_path.glob("*.svg"):
        assert f.read_text() == (committed / f.name).read_text(), f"{f.name}: re-run scripts/make_backgrounds.py"
        assert ET.parse(f).getroot().get("viewBox") == "0 0 1920 1080"
