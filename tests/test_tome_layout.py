"""Tome paging must preserve the layout and visibly change the title."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from aow4_agent import GameError
from aow4_agent.control import Controller, _tome_arrows
from aow4_agent.ocr import Frame, Line


def screen(name, setup=True, arrows=None):
    image = Image.new("RGB", (1902, 1233), (36, 30, 63))
    draw = ImageDraw.Draw(image)
    if arrows is None:
        arrows = (730, 1172) if setup else (704, 1198)
    for x in arrows:
        color = (176, 145, 112) if x < 951 else (255, 255, 237)
        draw.rectangle((x-7, 1153, x+7, 1157), fill=color)

    def reader(im, box, zoom):
        if box == (610, 55, 1280, 138):
            title = "选择你的第一部魔法魔典" if setup else "选择你的下一部魔法魔典"
            return [Line(title, 752, 87, 1150, 113)]
        if box == (555, 461, 1315, 638):
            return [Line(name, 865, 490, 1040, 515)]
        return []
    return SimpleNamespace(scene="tome", turn=None, f=Frame(image, reader))


def controller(first, *after):
    c = Controller(SimpleNamespace(data={"id": "test"}, write=Mock()), Mock())
    c._view = first
    pending = iter(after)

    def refresh():
        c._view = next(pending)
        return c._view
    c.refresh = Mock(side_effect=refresh)
    c.mark = Mock()
    return c


class TomeLayoutTests(unittest.TestCase):
    @patch("aow4_agent.control.time.sleep")
    def test_both_directions_and_layouts_require_title_change(self, _):
        for setup, left, right in ((True, 730, 1172), (False, 704, 1198)):
            for mode, x in (("next", right), ("previous", left)):
                first = screen("岩石魔典", setup)
                c = controller(first, first, screen("附魔魔典", not setup), screen("附魔魔典", setup))
                result = c.tome(mode)
                self.assertEqual(result["previous"], "岩石魔典")
                self.assertEqual(result["current"], "附魔魔典")
                self.assertEqual(result["layout"], "setup" if setup else "research")
                self.assertEqual(c.refresh.call_count, 3)
                c.window.click.assert_called_once_with(x, 1155, right=False)
                c.mark.assert_not_called()

    def test_missing_ambiguous_or_wrong_pair_stops_before_input(self):
        for arrows in ((), (730,), (704, 1172), (704, 1198), (704, 730, 1172, 1198)):
            v = screen("岩石魔典", arrows=arrows)
            self.assertIsNone(_tome_arrows(v.f))
            c = controller(v)
            with self.assertRaises(GameError):
                c.tome("next")
            c.window.click.assert_not_called()

    @patch("aow4_agent.control.time.sleep")
    @patch("aow4_agent.control.time.monotonic", side_effect=[0, 9])
    def test_timeout_does_not_click_twice(self, *_):
        first = screen("岩石魔典")
        c = controller(first, first)
        with self.assertRaises(GameError) as caught:
            c.tome("next")
        self.assertEqual(caught.exception.code, "timeout")
        c.window.click.assert_called_once_with(1172, 1155, right=False)
