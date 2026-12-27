"""The shared close icon is not enough to turn heroes into city choices."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image
from aow4_agent.ocr import Frame, Line
from aow4_agent.vision import View


HEROES = [("英雄总览", 244, 164), ("英雄", 81, 301), ("监狱", 244, 301), ("墓穴", 407, 301)]


def classify(labels, *, close=True, hud=2, scale=1, city=False):
    image = Image.new("RGB", (round(1902*scale), round(1233*scale)), (44, 42, 40))
    seen = []

    def reader(im, box, zoom):
        seen.append(box)
        if not box:
            return [Line("城邦", 210, 152, 266, 172), Line("名称", 80, 223, 130, 253)] if city else []
        if box != f.region(52, 99, 491, 328):
            return []
        return [
            Line(text, round(x*f.s)-9, round(y*f.s)-5, round(x*f.s)+9, round(y*f.s)+5)
            for text, x, y in labels]

    f = Frame(image, reader)
    view = View(f)
    view.hud = {str(i): i for i in range(hud)}
    with patch("aow4_agent.vision.red_close", side_effect=lambda f, x, y: close and (x, y)==(495, 132)):
        scene = view.scene
    return scene, f.region(52, 99, 491, 328) in seen


class HeroListTest(unittest.TestCase):
    def test_missing_global_text_needs_all_four_anchors(self):
        for scale in (1, .8):
            self.assertEqual(classify(HEROES, scale=scale), ("heroes", True))
        for i in range(4):
            self.assertEqual(classify(HEROES[:i]+HEROES[i+1:]), ("cities", True))

    def test_tabs_are_position_checked_and_names_not_used(self):
        wrong = [*HEROES[:2], ("监狱", 407, 301), ("墓穴", 244, 301)]
        self.assertEqual(classify(wrong), ("cities", True))
        self.assertEqual(classify([("英雄", 81, 301), ("某位英雄", 110, 341)]), ("cities", True))

    def test_explicit_city_or_missing_close_and_hud_are_unchanged(self):
        self.assertEqual(classify(HEROES, city=True), ("cities", False))
        self.assertEqual(classify([], city=False), ("cities", True))
        for options in (dict(close=False), dict(hud=1)):
            scene, checked = classify(HEROES, **options)
            self.assertFalse(checked)
            self.assertNotEqual(scene, "heroes")


if __name__ == "__main__":
    unittest.main()
