import importlib.util
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("make_party_art", ROOT / "scripts" / "make_party_art.py")
art = importlib.util.module_from_spec(spec)
spec.loader.exec_module(art)


def test_the_committed_art_matches_the_generator(tmp_path):
    art.main(tmp_path)
    made = sorted(f.relative_to(tmp_path) for f in tmp_path.rglob("*.svg"))
    assert len(made) == 7
    for f in made:
        committed = ROOT / "frontend" / "display" / f
        assert (tmp_path / f).read_text() == committed.read_text(), f"{f}: re-run scripts/make_party_art.py"
        assert ET.parse(committed).getroot().get("viewBox") == "0 0 1920 1080"
