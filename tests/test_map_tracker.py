"""Synthetic UI geometry. No game, local archive or native OCR required."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image
from aow4_agent.ocr import Frame, Line
from aow4_agent.vision import View


TITLE = ("探索任务", 100, 145)
COUNT = ("·2/5已访问地点", 103, 171)
TRACKER = [TITLE, COUNT]


def scene(lines, *, army=False, scale=1, turn=10, top=()):
    image = Image.new("RGB", (round(1902*scale), round(1233*scale)), (44, 42, 40))

    def reader(im, box, zoom):
        rows = top if not box else lines if box == f.region(52, 99, 491, 328) else ()
        return [Line(text, round(x*f.s), round((y-6)*f.s),
                     round((x+72)*f.s), round((y+6)*f.s)) for text, x, y in rows]

    f = Frame(image, reader)
    v = View(f)
    v.hud = {"mana": 25, "gold": 50}
    v.round_label = turn
    v.army = {"movement": 22} if army else None
    with patch("aow4_agent.vision.red_close", side_effect=lambda f, x, y: (x, y) == (495, 132)):
        return v.scene


class MapTrackerTest(unittest.TestCase):
    def test_tracked_progress_over_a_red_map_patch(self):
        for scale in (1, .8):
            with self.subTest(scale=scale):
                self.assertEqual(scene(TRACKER, scale=scale), "map")
                self.assertEqual(scene([TITLE, ("·0/3已开启目标", 104, 195)], army=True, scale=scale),
                                 "army")

    def test_close_fallback_remains_for_incomplete_evidence(self):
        for rows in ([], [TITLE], [COUNT], [TITLE, ("2/5已访问地点", 103, 171)],
                     [TITLE, ("·2/5已访问地点", 103, 255)], [TITLE, ("·2/5已访问地点", 140, 171)],
                     [("探索任务", 210, 145), COUNT]):
            with self.subTest(rows=rows):
                self.assertEqual(scene(rows), "cities")
        self.assertEqual(scene(TRACKER, turn=None), "cities")

    def test_visible_panel_wins(self):
        for row in (("城邦", 223, 163), ("名称", 210, 236), ("英雄总览", 208, 164)):
            self.assertEqual(scene([*TRACKER, row]), "cities")
        self.assertEqual(scene(TRACKER, top=[("城邦", 223, 163), ("名称", 210, 236)]), "cities")
        self.assertEqual(scene(TRACKER, top=[("英雄总览", 208, 164)]), "heroes")
        self.assertEqual(scene(TRACKER, top=[("正在加载", 430, 80)]), "loading")


if __name__ == "__main__":
    unittest.main()
