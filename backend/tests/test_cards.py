import importlib.util
import time
from pathlib import Path

import numpy as np
import pytest

cv2 = pytest.importorskip("cv2")

from fastapi.testclient import TestClient  # noqa: E402

from kidsar.capture.base import Frame  # noqa: E402
from kidsar.config import Settings  # noqa: E402
from kidsar.pipeline import Pipeline  # noqa: E402
from kidsar.protocol import FrameHeader, decode_message, encode_message  # noqa: E402
from kidsar.server import build_pipeline, create_app  # noqa: E402
from kidsar.tags.cards import CARDS, CardReader, CardSeen, build_reader, find_cards  # noqa: E402
from kidsar.vision.fake_pose import FakePose  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("print_cards", ROOT / "scripts" / "print_cards.py")
print_cards = importlib.util.module_from_spec(spec)
spec.loader.exec_module(print_cards)


def scene(tag_id, px=47, at=(700, 300)):
    """A 720p RGB picture with one tag, `px` pixels wide (a 17 cm card at ~3.4 m)."""
    img = np.full((720, 1280, 3), 110, np.uint8)
    d = cv2.aruco.getPredefinedDictionary(cv2.aruco.DICT_4X4_50)
    x, y, b = *at, px // 5
    img[y - b:y + px + b, x - b:x + px + b] = 235
    img[y:y + px, x:x + px] = cv2.aruco.generateImageMarker(d, tag_id, px)[..., None]
    return img


def test_finds_a_card_and_where_it_is():
    (card,) = find_cards(scene(31))
    assert (card.tag, card.name) == (31, "photo")
    centre = np.mean(card.corners, axis=0)
    assert np.allclose(centre, ((700 + 23.5) / 1280, (300 + 23.5) / 720), atol=0.003)


def test_floor_and_prop_tags_are_not_commands():
    assert find_cards(scene(0)) == [] and find_cards(scene(12)) == []
    assert all(30 <= i < 50 for i in CARDS)  # 0-3 floor, 10-29 props


@pytest.mark.parametrize("tag_id,name", CARDS.items())
def test_every_printed_card_reads_back_as_its_command(tag_id, name):
    page = np.array(print_cards.card_page(tag_id, name, 17.0))
    small = cv2.resize(page, None, fx=0.2, fy=0.2, interpolation=cv2.INTER_AREA)
    img = np.full((720, 1280, 3), 110, np.uint8)
    img[100:100 + small.shape[0], 500:500 + small.shape[1]] = small
    assert [c.name for c in find_cards(img)] == [name]


def test_short_misses_are_bridged_then_the_card_is_gone():
    card = CardSeen(31, "photo", ((0, 0),) * 4)
    results = iter([[card], [], []])
    r = CardReader(lambda: np.zeros(1), find=lambda _: next(results), hold_s=0.3)
    r.read_once(10.0)
    r.read_once(10.1)
    assert r.current(10.1) == [card]
    r.read_once(10.4)
    assert r.current(10.4) == []


def test_a_frozen_picture_does_not_keep_a_card_in_view():
    img = scene(31)
    r = CardReader(lambda: img, hold_s=0.3)
    r.read_once(10.0)
    r.read_once(11.0)  # same frame again: the camera stalled
    assert r.current(10.0) and r.current(11.0) == []


def test_reader_can_be_turned_off():
    assert build_reader(lambda: None, 0) is None
    assert build_reader(lambda: None, 10) is not None


def test_the_game_reads_cards_by_default():
    assert build_pipeline(Settings()).cards is not None
    assert build_pipeline(Settings(card_fps=0)).cards is None


def test_header_carries_cards():
    cards = [{"tag": 31, "name": "photo", "corners": [[0.1, 0.2]] * 4}]
    assert decode_message(encode_message(FrameHeader(1, 0, 1, 1, cards=cards), b""))[0].cards == cards


class StillSource:
    def start(self): pass
    def stop(self): pass
    def latest(self):
        time.sleep(0.01)
        return Frame(scene(33), int(time.time() * 1000))


def test_stream_reports_the_card(tmp_path):
    s = Settings(floor_file=str(tmp_path / "f.json"), photo_dir=str(tmp_path / "p"))
    pipe = Pipeline(StillSource(), FakePose(1))
    pipe.cards = build_reader(pipe.latest_image, 10)
    with TestClient(create_app(s, pipe)) as c, c.websocket_connect("/ws/stream") as ws:
        end = time.time() + 5
        cards = []
        while not cards and time.time() < end:
            cards = decode_message(ws.receive_bytes())[0].cards
    assert [(x["tag"], x["name"]) for x in cards] == [(33, "balloons")]
