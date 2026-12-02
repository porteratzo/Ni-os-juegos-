"""The NUC deploy templates render with every placeholder filled (scripts/setup-nuc.sh --render-only)."""

import shutil
import subprocess
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.skipif(shutil.which("bash") is None, reason="needs bash")


def test_render_only_fills_every_placeholder(tmp_path: Path) -> None:
    out = tmp_path / "out"
    subprocess.run(
        ["bash", str(REPO / "scripts/setup-nuc.sh"), "--user", "kid", "--prefix", "/opt/x",
         "--render-only", str(out)],
        check=True, capture_output=True, text=True,
    )
    names = {p.name for p in out.iterdir()}
    assert {"camera-broker.service", "kidsar.service", "kidsar-kiosk.desktop",
            "kidsar.env", "camera-broker.env", "kiosk.env"} <= names
    for p in out.iterdir():
        assert "@" not in p.read_text().replace("@...@", ""), p.name

    game = (out / "kidsar.service").read_text()
    assert "User=kid" in game
    assert "ExecStart=/opt/x/venv-game/bin/python -m kidsar.server" in game
    assert f"WorkingDirectory={REPO}/backend" in game
    broker = (out / "camera-broker.service").read_text()
    assert "/opt/x/venv-broker/bin/mydepthai-broker" in broker
    assert "TEP_PROJECT_ROOT=/opt/x/broker" in broker
    assert f"Exec={REPO}/deploy/kiosk.sh" in (out / "kidsar-kiosk.desktop").read_text()


def test_env_defaults_match_game_profile() -> None:
    broker = (REPO / "deploy/camera-broker.env").read_text()
    assert "BROKER_FPS=30" in broker and "BROKER_MAXLEN=10" in broker
    game = (REPO / "deploy/kidsar.env").read_text()
    assert "KIDSAR_SOURCE=redis" in game and "KIDSAR_HOST=127.0.0.1" in game
