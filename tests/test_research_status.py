"""Research tooltips read from synthetic frames. No desktop access."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from aow4_agent import GameError
from aow4_agent.batch import brief
from aow4_agent.control import Controller
from aow4_agent.ocr import Frame, Line


EMPTY = Line("未设置研究", 30, 145, 123, 163)
TITLE = Line("赏金猎人令状", 30, 145, 145, 163)
PROGRESS = Line("剩余回合：1（110/150）", 30, 303, 226, 323)


def controller(lines, *, badge=True, confirmation=None, scene="map"):
    image = Image.new("RGB", (1902, 1233))
    if badge:
        image.paste("white", (48, 107, 53, 112))

    def read(_, box, zoom):
        if confirmation is not None and box == (18, 132, 186, 181):
            return confirmation
        x, y, r, b = box
        return [s for s in lines if x <= s.x < r and y <= s.y < b]

    c = Controller(SimpleNamespace(data={}), Mock())
    c._view = SimpleNamespace(scene=scene, turn=1, f=Frame(image, Mock(side_effect=read)),
                              hud={}, choices=[{"index": 1, "name": "另一项", "at": [300, 550]}])
    c.hover = Mock()
    c.park = Mock()
    c.click = Mock()
    c.mark = Mock(side_effect=AssertionError("Unexpected research selection"))
    c.overview = Mock(return_value={})
    return c


class ResearchStatusTests(unittest.TestCase):
    def test_brief_confirms_empty_title_despite_bright_book_badge(self):
        for badge in (True, False):
            with self.subTest(badge=badge):
                c = controller([EMPTY], badge=badge)
                self.assertEqual(brief(c)["research"], {"active": False, "name": None})
                c.hover.assert_called_once()
                c.park.assert_called_once()
                c.window.capture.assert_not_called()
                self.assertEqual(c.view.f.reader.call_count, 2)

    def test_empty_label_in_body_does_not_authorize_selection(self):
        body = Line("未设置研究", 30, 203, 123, 223)
        c = controller([body], badge=False, scene="research")
        self.assertEqual(c.research(1, auto=True),
                         {"changed": False, "research": {"active": None, "name": None}})
        c.click.assert_not_called()

    def test_progress_conflicts_keep_manual_and_automatic_guards(self):
        for conflict in (PROGRESS, Line("110/150", 210, 303, 315, 323), TITLE):
            with self.subTest(line=conflict.text):
                c = controller([EMPTY, conflict], badge=False, scene="research")
                self.assertIsNone(c.research_info()["active"])
                with self.assertRaises(GameError) as caught:
                    c.research(1)
                self.assertEqual(caught.exception.code, "research_active")
                self.assertFalse(c.research(1, auto=True)["changed"])
                c.click.assert_not_called()

    def test_disagreeing_or_missing_confirmation_is_unknown(self):
        for reread in ([], [TITLE]):
            with self.subTest(reread=reread):
                c = controller([EMPTY], confirmation=reread)
                self.assertEqual(c.research_info(), {"active": None, "name": None})

    def test_active_tooltip_preserves_progress_and_uses_no_extra_pass(self):
        c = controller([TITLE, PROGRESS])
        self.assertEqual(c.research_info(), {"active": True, "name": TITLE.text,
                                             "remaining": 1, "progress": [110, 150]})
        self.assertEqual(c.view.f.reader.call_count, 1)
