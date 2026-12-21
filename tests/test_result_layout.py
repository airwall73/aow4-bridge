"""Roster geometry and dark HP bars, using drawn placeholder cards only."""
from pathlib import Path
import sys
import unittest

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from aow4_agent.battle import _power, _slot, battle_details
from aow4_agent.ocr import Frame, Line


def mixed_ranks(preview=False):
    im = Image.new("RGB", (1902, 1233), (0, 0, 0))
    draw = ImageDraw.Draw(im)
    if preview:
        normal = (1330, 1410, 1489, 1568, 1647, 1727)
        wide = (1330, 1444, 1523, 1602, 1682, 1761)
    else:
        normal = (1371, 1451, 1530, 1609, 1688, 1768)
        wide = (1371, 1485, 1564, 1643, 1722, 1801)
    for y, starts, count in ((534, normal, 3), (663, wide, 6), (792, normal, 6)):
        for col, x in enumerate(starts, 1):
            width = 110 if starts == wide and col == 1 else 76
            if col > count:
                rim = (20, 20, 20)
            elif preview:
                rim = (126, 98, 78)
                draw.rectangle((x+3, y+114, x+47, y+117), fill=(122, 12, 12))
            elif y == 663 and col in (2, 6):
                rim = (83, 72, 61)
                draw.rectangle((x+3, y+114, x+47, y+117), fill=(58, 8, 8))
            else:
                rim = (106, 52, 47)
                draw.rectangle((x+24, y+39, x+56, y+70), fill=(144, 58, 59))
            draw.line((x, y, x+width, y), fill=rim)
    return Frame(im, lambda *args: [])


class ResultLayouts(unittest.TestCase):
    def test_short_first_row_with_hero_only_in_middle_row(self):
        for preview in (False, True):
            b = battle_details(mixed_ranks(preview), not preview)
            self.assertEqual(b["right_units"], 15)
            self.assertEqual(b["right_losses"], None if preview else 13)
            if not preview:
                self.assertNotIn([2, 2], b["right_lost_slots"])
                self.assertNotIn([2, 6], b["right_lost_slots"])
                self.assertIn([2, 1], b["right_lost_slots"])

    def test_ambiguous_dim_bar_returns_partial_not_a_claim_of_death(self):
        f = mixed_ranks()
        d = ImageDraw.Draw(f.image)
        d.rectangle((1488, 777, 1532, 780), fill=(0, 0, 0))
        d.rectangle((1490, 777, 1495, 780), fill=(60, 8, 8))
        b = battle_details(f, True)
        self.assertEqual(b["right_units"], 15)
        self.assertIsNone(b["right_losses"])
        self.assertIsNone(b["right_lost_slots"])
        self.assertEqual(b["right_partial"]["unchecked_slots"], [[2, 2]])
        self.assertEqual(len(b["right_partial"]["skull_slots"]), 13)

    def test_one_pixel_of_red_needs_all_six_rows_and_a_rim(self):
        f = mixed_ranks()
        x, y = 1451, 792
        d = ImageDraw.Draw(f.image)
        d.line((x, y, x+76, y), fill=(100, 82, 64))
        d.line((x+3, y+113, x+3, y+117), fill=(56, 4, 4))
        self.assertEqual(_slot(f, x, y, True), "uncertain")
        d.point((x+3, y+118), fill=(56, 4, 4))
        self.assertEqual(_slot(f, x, y, True), "alive")
        d.line((x, y, x+76, y), fill=(20, 20, 20))
        self.assertNotEqual(_slot(f, x, y, True), "alive")

    def test_covered_last_portrait_is_not_an_empty_slot(self):
        f = mixed_ranks()
        d = ImageDraw.Draw(f.image)
        d.line((1801, 663, 1877, 663), fill=(35, 34, 33))
        self.assertIsNone(battle_details(f, True)["right_units"])

    def test_truncated_power_is_rejected_even_on_duplicate_reads(self):
        im = Image.new("RGB", (1902, 1233))
        ImageDraw.Draw(im).rectangle((1147, 988, 1186, 1000), fill=(202, 190, 160))
        for padded, expected in (("2449", 2449), ("29", None)):
            def read(image, area, zoom):
                return [Line(padded if image.width == 82 else "29", 0, 0, 39, 13)]
            self.assertEqual(_power(Frame(im, read), True, True), expected)


if __name__ == "__main__":
    unittest.main()
