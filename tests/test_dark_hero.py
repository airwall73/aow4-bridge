"""Synthetic result panels with an occupied but unclassified hero card."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image, ImageDraw
from aow4_agent.battle import _dim_hero_bar, _roster, _slot, battle_details
from aow4_agent.ocr import Frame


DARK = (7, 7, 7)
GREEN = (24, 44, 15)
RIM = (54, 51, 45)


def panel():
    return Frame(Image.new("RGB", (1902, 1233), (30, 30, 30)), lambda *args: [])


def hero(f, x=23, y=792, width=57):
    draw = ImageDraw.Draw(f.image)
    draw.line((x, y, x+111, y), fill=RIM)
    draw.line((x+2, y+1, x+108, y+1), fill=(0, 0, 0))
    draw.rectangle((x+2, y+111, x+107, y+121), fill=DARK)
    if width:
        draw.rectangle((x+3, y+112, x+2+width, y+119), fill=GREEN)


def status(f):
    return _slot(f, 23, 792, True, wide=True)


def full_result():
    f = panel()
    draw = ImageDraw.Draw(f.image)
    for y in (534, 663, 792):
        for x in (23, 136, 216, 295, 374, 453):
            width = 111 if x == 23 else 76
            if y == 534 and x in (374, 453):
                draw.line((x, y, x+width, y), fill=(81, 74, 63))
                continue
            draw.line((x, y, x+width, y), fill=(106, 52, 47))
            draw.rectangle((x+3, y+114, x+70, y+117), fill=(5, 0, 0))
            draw.rectangle((x+33, y+42, x+56, y+61), fill=(131, 40, 40))
    hero(f)
    return f


class DarkHeroTests(unittest.TestCase):
    def test_preserve_skulls_without_a_loss_total(self):
        result = battle_details(full_result(), True)
        unknown = [[1, 5], [1, 6], [3, 1]]
        skulls = [[r, c] for r in range(1, 4) for c in range(1, 7) if [r, c] not in unknown]
        self.assertEqual(result["left_units"], 18)
        self.assertEqual(result["left_partial"], {"skull_slots": skulls, "unchecked_slots": unknown})
        self.assertIsNone(result["left_losses"])
        self.assertIsNone(result["left_lost_slots"])
        self.assertIsNone(result["right_units"])

    def test_all_rows_both_sides(self):
        for x in (23, 1371):
            for y, width in zip((534, 663, 792), (48, 64, 57)):
                with self.subTest(x=x, y=y):
                    f = panel()
                    hero(f, x, y, width)
                    self.assertEqual(_slot(f, x, y, True, wide=True), "uncertain")

    def test_preview_zero_power_and_normal_card_are_unchanged(self):
        f = panel()
        hero(f)
        for finished, zero, wide in ((False, False, True), (True, True, True), (True, False, False)):
            with self.subTest(context=(finished, zero, wide)):
                self.assertEqual(_slot(f, 23, 792, finished, zero, wide), "absent")

    def test_brighter_dim_card_keeps_original_classification(self):
        f = panel()
        hero(f)
        ImageDraw.Draw(f.image).line((23, 792, 134, 792), fill=(81, 74, 63))
        self.assertEqual(status(f), "uncertain")

    def test_no_complete_bar(self):
        for width in (0, 1, 15, 102, 105):
            with self.subTest(width=width):
                f = panel()
                hero(f, width=width)
                self.assertEqual(status(f), "absent")

    def test_blank_card_with_green_terrain(self):
        f = panel()
        hero(f)
        draw = ImageDraw.Draw(f.image)
        draw.line((23, 792, 134, 792), fill=(47, 44, 43))
        draw.line((23, 793, 134, 793), fill=(30, 30, 30))
        self.assertEqual(status(f), "empty")

    def test_incomplete_header(self):
        for left, right in ((5, 68), (76, 78), (81, 107)):
            with self.subTest(span=(left, right)):
                f = panel()
                hero(f)
                ImageDraw.Draw(f.image).line((23+left, 792, 23+right, 792), fill=DARK)
                self.assertEqual(status(f), "absent")

    def test_missing_shadow(self):
        f = panel()
        hero(f)
        ImageDraw.Draw(f.image).line((23, 793, 134, 793), fill=(53, 50, 44))
        self.assertEqual(status(f), "absent")

    def test_bar_must_be_left_anchored_and_uninterrupted(self):
        for shift in (3, 18, 58):
            with self.subTest(shift=shift):
                f = panel()
                hero(f)
                ImageDraw.Draw(f.image).line((23+shift, 904, 23+shift, 911), fill=DARK)
                self.assertEqual(status(f), "absent")

    def test_patch_or_text_near_fill(self):
        for x, y in ((2, 117), (15, 111), (80, 121), (74, 118), (91, 114)):
            with self.subTest(point=(x, y)):
                f = panel()
                hero(f)
                f.image.putpixel((23+x, 792+y), GREEN)
                self.assertEqual(status(f), "absent")

    def test_too_faint_or_not_a_health_colour(self):
        for color in ((8, 19, 6), (38, 40, 11), (12, 35, 34), (52, 31, 24)):
            with self.subTest(color=color):
                f = panel()
                hero(f)
                ImageDraw.Draw(f.image).rectangle((26, 904, 82, 911), fill=color)
                self.assertFalse(_dim_hero_bar(f, 23, 792))
                self.assertEqual(status(f), "absent")

    def test_other_missing_cards_still_block_partial_roster(self):
        f = full_result()
        ImageDraw.Draw(f.image).rectangle((136, 792, 212, 914), fill=(30, 30, 30))
        detail = {}
        self.assertEqual(_roster(f, False, True, 679, detail), (None, None, None))
        self.assertFalse(detail)

    def test_foreground_obscures_the_hero(self):
        f = full_result()
        ImageDraw.Draw(f.image).rectangle((40, 770, 128, 920), fill=(32, 27, 44))
        detail = {}
        self.assertEqual(_roster(f, False, True, 679, detail), (None, None, None))
        self.assertFalse(detail)

    def test_partial_tooltip_truncates_the_bar(self):
        f = full_result()
        ImageDraw.Draw(f.image).rectangle((40, 874, 128, 920), fill=(32, 27, 44))
        self.assertEqual(status(f), "absent")
        self.assertEqual(_roster(f, False, True, 679), (None, None, None))

    def test_covering_the_middle_cannot_establish_an_outcome(self):
        f = full_result()
        ImageDraw.Draw(f.image).rectangle((40, 817, 126, 891), fill=(40, 22, 43))
        detail = {}
        self.assertEqual(_roster(f, False, True, 679, detail), (18, None, None))
        self.assertIn([3, 1], detail["unchecked_slots"])

    def test_wrong_layout(self):
        f = Frame(full_result().image.crop((0, 0, 1800, 1233)), lambda *args: [])
        self.assertEqual(_roster(f, False, True, 679), (None, None, None))


if __name__ == "__main__":
    unittest.main()
