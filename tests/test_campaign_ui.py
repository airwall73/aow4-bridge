"""Synthetic UI regressions. Tests never open or operate the game."""
import unittest
from PIL import Image, ImageDraw
from aow4_agent.ocr import Frame, Line
from aow4_agent.battle import battle_details, reward_offset, _starts
from aow4_agent.vision import city_rows


def labels(items):
    def reader(im, area, zoom):
        return [Line(text, x, y-6, x+55, y+6) for text,x,y in items
                if area is not None and area[0] <= x <= area[2] and area[1] <= y <= area[3]]
    return Frame(Image.new("RGB", (1902, 1233), (30, 30, 30)), reader)


class CampaignUiTests(unittest.TestCase):
    def test_city_name_with_fade_and_heading(self):
        f = labels([("芬斯特丹",124,279), ("下一组",212,330), ("莫奈港",106,365)])
        self.assertEqual([r["name"] for r in city_rows(f)], ["芬斯特丹","莫奈港"])

    def test_loot_footer_only_shifts_centre(self):
        f = labels([("胜利",905,871), ("观看录像",1087,1019), ("关闭",933,1077),
                    ("你收集的：",900,1133), ("重试",760,1018)])
        self.assertEqual(reward_offset(f), -67)
        d = battle_details(f, True)
        self.assertEqual(d["outcome"], "victory")
        self.assertEqual(len(d["buttons"]),3)
        self.assertIsNone(d["right_losses"])

    def test_loot_cannot_be_inferred_from_one_label_or_duplicate_buttons(self):
        for extra in [[], [("观看录像",1087,1019)]*2, [("观看录像",1087,1179)]]:
            f = labels([("关闭",933,1077), ("你收集的：",900,1133)] + extra)
            self.assertEqual(reward_offset(f),0)

    def test_wonder_with_and_without_a_vacancy(self):
        for count in (5,6):
            f = labels([])
            draw = ImageDraw.Draw(f.image)
            xs = (1362,1441,1520,1600,1679,1758)
            for i,x in enumerate(xs):
                edge = (124,102,80) if i < count else (47,44,43)
                draw.line((x+1,534,x+75,534),fill=edge)
                if i < count:
                    draw.rectangle((x+3,648,x+43,651),fill=(60,123,32))
            self.assertEqual(_starts(f,True,534),xs)
            self.assertEqual(battle_details(f,False)["right_units"],count)
            draw.point((1518,534),fill=(124,102,80))
            self.assertNotEqual(_starts(f,True,534),xs)
            self.assertIsNone(battle_details(f,False)["right_units"])
