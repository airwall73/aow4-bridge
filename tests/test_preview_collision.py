"""Synthetic colours and Chinese labels only. No game, OCR engine or save needed."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image, ImageDraw
from aow4_agent.ocr import Frame, Line
from aow4_agent.tactical import is_tactical
from aow4_agent.vision import View, preview_check


def collision(*labels, arrows=2, number=True, shaded=False):
    image = Image.new("RGB", (1902, 1233), (40, 44, 50))
    draw = ImageDraw.Draw(image)
    draw.rectangle((132, 1094, 156, 1118), (15, 160, 20))
    draw.rectangle((440, 1094, 464, 1118), (175, 35, 25))
    for x in (1640, 1695, 1720, 1762, 1821):
        image.putpixel((x, 62), (4, 5, 7))
    for x in (1667, 1794)[:arrows]:
        image.putpixel((x, 62), (155, 175, 177))
    image.putpixel((1856, 62), (160, 160, 160))
    if shaded:
        for x in (505, 675, 1110):
            image.putpixel((x, 260), (8, 58, 40))
    lines = [Line(text, x-15, y-8, x+15, y+8) for text, x, y in labels]
    if number:
        lines.append(Line("回合4", 1705, 1151, 1739, 1167))

    def reader(im, area, zoom):
        if not area:
            return [] if shaded else lines
        l, t, r, b = area
        return [s for s in lines if l <= s.x < r and t <= s.y < b]

    return Frame(image, reader)


class PreviewCollisionTest(unittest.TestCase):
    def test_unselected_unit_and_nonmanual_phases(self):
        for prompt, phase in [("下一单位", "manual"), ("结束回合", "manual"),
                              ("自动战斗", "auto"), ("不是你的回合", "opponent"),
                              ("模糊", "unknown")]:
            with self.subTest(prompt=prompt):
                f = collision((prompt, 1720, 858))
                self.assertTrue(preview_check(f))
                v = View(f)
                self.assertEqual(v.scene, "tactical")
                self.assertIsNone(v.turn)
                self.assertEqual(v.tactical["round"], 4)
                self.assertEqual(v.tactical["phase"], phase)
                self.assertIsNone(v.tactical["unit"])

    def test_preview_without_both_independent_anchors_is_preserved(self):
        weak = collision(("下一单位", 1720, 858), arrows=1)
        self.assertTrue(is_tactical(weak))
        for f in (weak, collision(number=False), collision(arrows=0, number=False)):
            self.assertTrue(preview_check(f))
            self.assertEqual(View(f).scene, "faction_preview")

    def test_shaded_warnings_override_colour_even_without_playback(self):
        for text, expected in [("撤退最后一支单位会输掉战斗", "tactical_retreat"),
                               ("现在宣布胜利吗？", "tactical_rout"),
                               ("结束回合 可以行动的单位 防御模式", "tactical_confirm")]:
            f = collision((text, 950, 350), arrows=0, number=False, shaded=True)
            self.assertEqual(View(f).scene, expected)

    def test_normal_scene_priority_is_retained(self):
        cases = [
            ("pause", [("返回游戏", 950, 490)]),
            ("battle_result", [("战斗结果", 950, 170)]),
            ("tactical_spells", [("关闭", 950, 1184), ("战斗法术", 950, 100)]),
            ("tactical_targeting", [("取消", 950, 1191), ("指定目标", 950, 820)]),
        ]
        for expected, labels in cases:
            with self.subTest(expected=expected):
                f = collision(*labels, number=not expected.startswith("tactical"))
                self.assertEqual(View(f).scene, expected)


if __name__ == "__main__":
    unittest.main()
