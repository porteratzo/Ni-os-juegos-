"""Install-time checks on backend/pyproject.toml (found by the NUC install dry run)."""
import re
import tomllib
from pathlib import Path

PYPROJECT = Path(__file__).resolve().parents[1] / "pyproject.toml"


def _names(reqs):
    return {re.split(r"[\s<>=!~;\[@]", r, maxsplit=1)[0].lower() for r in reqs}


def test_websocket_library_is_a_runtime_dependency():
    # Regression: websockets was only in the `dev` extra, so the NUC install (redis,pose-openvino)
    # had none and uvicorn answered 404 to /ws/stream: the TV showed no video. The tests never
    # noticed because they install `dev`.
    deps = _names(tomllib.loads(PYPROJECT.read_text())["project"]["dependencies"])
    assert deps & {"websockets", "wsproto"}, "uvicorn needs websockets or wsproto at runtime"
