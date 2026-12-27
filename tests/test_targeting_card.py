"""Synthetic tactical cards. No game, OS OCR or local data."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image
from aow4_agent import GameError, tactical
from aow4_agent.control import guard_for
from aow4_agent.ocr import Frame, Line
from aow4_agent.vision import View


CANCEL = ("取消", 951, 1191)
SHORT = [("星光屏障", 951, 1085), ("指定友方单位获得星光屏障，持续2回合", 951, 1131)]
TALL = [("群星之门", 951, 1035), ("在空地上召唤一个星光守卫", 951, 1081),
        ("此项召唤持续3回合", 951, 1131)]


def frame(*rows, scale=1):
    seen = []
    im = Image.new("RGB", (round(1902*scale)+80, round(1233*scale)), (40, 44, 50))

    def reader(image, area, zoom):
        seen.append(area)
        if not area:
            return []
        l, t, r, b = area
        return [row for row in lines if l <= row.x < r and t <= row.y < b]

    f = Frame(im, reader)
    lines = []
    for text, u, v in rows:
        x, y = f.at(u, v, "cb")
        lines.append(Line(text, x-12, y-6, x+12, y+6))
    for u in (1640, 1695, 1720, 1762, 1821):
        im.putpixel(tuple(f.at(u, 62, "rt")), (4, 5, 7))
    for u in (1667, 1794):
        im.putpixel(tuple(f.at(u, 62, "rt")), (155, 175, 177))
    return f, seen


class TargetingCardTest(unittest.TestCase):
    def test_low_prompt_and_valid_or_invalid_target_are_both_decisions(self):
        for scale in (1, .8):
            for text in ("按键施放法术", "无效目标！"):
                f, seen = frame(CANCEL, *SHORT, ("友方单", 948, 881), (text, 951, 925), scale=scale)
                v = View(f)
                self.assertEqual(v.scene, "tactical_targeting")
                self.assertIsNone(v.turn)
                self.assertIn("星光屏障", v.tactical["prompt"])
                self.assertEqual("无效目标" in v.tactical["prompt"], "无效目标" in text)
                self.assertEqual(len(seen), len(set(seen)))

    def test_summon_card_survives_empty_and_corrupted_field_text(self):
        for top in ("", "日定空框格", "旨定", "按旄放法术", "指定空框格"):
            v = View(frame(CANCEL, *TALL, (top, 951, 831))[0])
            self.assertEqual(v.scene, "tactical_targeting")
            self.assertEqual(v.tactical["phase"], "decision")
            self.assertEqual(v.tactical["options"], ["手动指定目标", "取消"])

    def test_guard_keeps_real_changes_but_not_field_ocr_noise(self):
        def guard(rows, revision=3):
            return guard_for(View(frame(CANCEL, *rows)[0]), "synthetic", revision)

        expected = guard(TALL)
        for text in ("指定空框格", "日定空框格", "施放法术"):
            self.assertEqual(guard([*TALL, (text, 951, 831)]), expected)
        self.assertNotEqual(guard([*TALL, ("无效目标！", 951, 875)]), expected)
        self.assertNotEqual(guard([*TALL, ("超出射程", 951, 925)]), expected)
        self.assertNotEqual(guard([TALL[0], ("召唤冰雪守卫", 951, 1081), TALL[2]]), expected)
        self.assertNotEqual(guard(SHORT), expected)
        self.assertNotEqual(guard(TALL, 4), expected)

    def test_ambiguous_or_unrelated_cards_do_not_trigger_the_fallback(self):
        for rows in [[CANCEL], SHORT, [CANCEL, SHORT[0]], [CANCEL, SHORT[1]],
                     [CANCEL, *TALL[1:]], [CANCEL, TALL[0], TALL[2]],
                     [CANCEL, TALL[0], ("生命值恢复", 951, 1081), TALL[2]],
                     [CANCEL, SHORT[0], ("持续2回合", 951, 1131)],
                     [CANCEL, *SHORT, SHORT[0]], [CANCEL, CANCEL, *SHORT],
                     [("取消", 1020, 1191), *SHORT], [("取消", 951, 1160), *SHORT],
                     [CANCEL, ("星光屏障", 870, 1085), SHORT[1]],
                     [CANCEL, ("星光屏障", 951, 1060), SHORT[1]]]:
            with self.subTest(rows=rows):
                self.assertEqual(View(frame(*rows)[0]).scene, "tactical")

    def test_normal_and_legacy_routes_do_not_pay_for_the_card_scan(self):
        for rows, expected in [([], "tactical"), ([CANCEL, ("指定目标", 951, 831)], "tactical_targeting"),
                               ([("关闭", 951, 1164), ("战斗法术", 951, 103)], "tactical_spells")]:
            f, seen = frame(*rows)
            self.assertEqual(View(f).scene, expected)
            self.assertNotIn(f.region(670, 1005, 1230, 1156, "cb"), seen)

    def test_background_orders_stop_before_any_input(self):
        for mode in ("next", "move", "end-turn", "ability", "toggle-auto"):
            c = Mock(view=View(frame(CANCEL, *SHORT, ("下一单位", 1710, 858))[0]))
            with self.assertRaises(GameError) as caught:
                tactical.act(c, SimpleNamespace(mode=mode))
            self.assertEqual(caught.exception.code, "interrupted")
            self.assertEqual(caught.exception.details["screen"], "tactical_targeting")
            self.assertFalse(c.method_calls)


if __name__ == "__main__":
    unittest.main()
