"""Battle previews and results use different powers. Fixtures are synthetic."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image, ImageDraw

from aow4_agent.battle import battle_details
from aow4_agent.ocr import Frame, Line


def sample(*rows, right=False, hero_rows=(534, 663, 792), right_heroes=()):
    image = Image.new("RGB", (1902, 1233), (30, 30, 30))
    draw = ImageDraw.Draw(image)
    for y, row in zip((534, 663, 792), rows):
        starts = (1405, 1485, 1564, 1643, 1722, 1801) if right else (23, 136, 216, 295, 374, 453)
        if right and y in right_heroes:
            starts = (1371, *starts[1:])
        if not right and y not in hero_rows:
            starts = (23, 102, 181, 261, 340, 419)
        for x, kind in zip(starts, row.ljust(6, "_")):
            if kind == "?":  # occluded slot
                continue
            edge = {"_": (47, 44, 43), "d": (106, 52, 47)}.get(kind, (124, 102, 80))
            width = 111 if (x == 23 and y in hero_rows) or x == 1371 else 76
            draw.line((x, y, x+width, y), fill=edge)
            if kind == "a":
                draw.rectangle((x+3, y+114, x+20, y+117), fill=(60, 123, 32))
            if kind == "d":
                draw.rectangle((x+3, y+114, x+70, y+117), fill=(4, 0, 0))
                draw.rectangle((x+25, y+42, x+56, y+61), fill=(131, 40, 40))
    return Frame(image, lambda im, area, zoom: [])


class BattleTest(unittest.TestCase):
    def test_spell_star_needs_preview_label_and_both_arms(self):
        f = sample("aaaaaa")
        draw = ImageDraw.Draw(f.image)
        cyan = (10, 251, 251)
        draw.line((851, 1034, 871, 1034), fill=cyan, width=3)
        draw.line((861, 1024, 861, 1044), fill=cyan, width=3)
        self.assertIsNone(battle_details(f, False)["allow_spells"])
        def reader(image, area, zoom):
            if area == (877, 1015, 1146, 1053):
                return [Line("允许AI在自动战斗中使用法术", 880, 1022, 1122, 1044)]
            return []
        f = Frame(f.image, reader)
        self.assertIs(battle_details(f, False)["allow_spells"], True)
        self.assertNotIn("allow_spells", battle_details(f, True))
        for fill in (cyan, (22, 23, 24)):
            draw.rectangle((847, 1020, 875, 1048), fill=fill)
            self.assertIsNone(battle_details(f, False)["allow_spells"])

    def test_preview_never_returns_losses(self):
        b = battle_details(sample("aaaaaa", "a"), False)
        self.assertEqual((b["stage"], b["left_units"]), ("preview", 7))
        self.assertIsNone(b["outcome"])
        self.assertIsNone(b["left_losses"])
        self.assertIsNone(b["left_lost_slots"])
        self.assertIsNone(b["right_units"])

    def test_result_counts_lost_slots_and_does_not_assign_player_side(self):
        b = battle_details(sample("adda"), True)
        self.assertEqual((b["left_units"], b["left_losses"]), (4, 2))
        self.assertEqual(b["left_lost_slots"], [[1, 2], [1, 3]])
        self.assertIsNone(b["right_losses"])
        b = battle_details(sample("aaaaaa", "a", "aa", right=True), True)
        self.assertEqual((b["right_units"], b["right_losses"]), (9, 0))
        self.assertEqual(b["right_lost_slots"], [])

    def test_mixed_heroes_and_short_reinforcement_cards(self):
        b = battle_details(sample("aaaaaa", "a", "ad", hero_rows=(534, 663)), True)
        self.assertEqual((b["left_units"], b["left_losses"]), (9, 1))
        self.assertEqual(b["left_lost_slots"], [[3, 2]])

    def test_partial_card_or_absent_row_never_implies_zero(self):
        for rows in (("a_a",), ("a?",), ("a", "??????", "d"), ("a", "a?"), ("a", ""), ()):
            with self.subTest(rows=rows):
                b = battle_details(sample(*rows), True)
                self.assertIsNone(b["left_units"])
                self.assertIsNone(b["left_losses"])
        # An unclassified health bar can preserve the card count without
        # asserting that this unit survived.
        b = battle_details(sample("ax"), True)
        self.assertEqual(b["left_units"], 2)
        self.assertIsNone(b["left_losses"])

    def test_background_red_patch_is_not_a_third_row(self):
        f = sample("aaaaaa", "aaa")
        draw = ImageDraw.Draw(f.image)
        # A small patch near the right end of a missing card is visible
        # through the battle overlay, with neither a rim nor a bar start.
        draw.rectangle((507, 906, 513, 907), fill=(85, 10, 10))
        b = battle_details(f, False)
        self.assertEqual(b["left_units"], 9)
        self.assertIsNone(b["left_losses"])
        # A genuine short bar under an occluded rim still blocks the count.
        draw.rectangle((456, 906, 458, 909), fill=(90, 10, 10))
        self.assertIsNone(battle_details(f, False)["left_units"])

    def test_dim_skulls_require_all_marks_and_zero_power(self):
        f = sample("ddddd", right=True)
        draw = ImageDraw.Draw(f.image)
        for x in (1405, 1485, 1564, 1643, 1722):
            draw.rectangle((x+18, 561, x+59, 612), fill=(74, 33, 30))
            draw.rectangle((x+32, 578, x+41, 583), fill=(120, 45, 40))
            for cx in (x+28, x+48):
                draw.rectangle((cx-3, 597, cx+3, 601), fill=(41, 40, 52))
        self.assertIsNone(battle_details(f, True)["right_losses"])
        draw.ellipse((1178, 988, 1186, 1000), outline=(240, 27, 18), width=2)
        b = battle_details(f, True)
        self.assertEqual((b["right_power"], b["right_units"], b["right_losses"]), (0, 5, 5))
        self.assertEqual(b["right_lost_slots"], [[1, n] for n in range(1, 6)])
        draw.rectangle((1430, 597, 1436, 601), fill=(74, 33, 30))
        self.assertIsNone(battle_details(f, True)["right_losses"])

    def test_blue_portrait_requires_skull_eye_contrast_and_zero_power(self):
        f = sample("ddddd", right=True)
        draw = ImageDraw.Draw(f.image)
        for x in (1485, 1564, 1722):
            draw.rectangle((x+18, 561, x+59, 619), fill=(126, 105, 112))
            for cx in (x+28, x+48):
                draw.rectangle((cx-3, 597, cx+3, 601), fill=(80, 93, 112))
        self.assertIsNone(battle_details(f, True)["right_losses"])
        draw.ellipse((1178, 988, 1186, 1000), outline=(240, 27, 18), width=2)
        self.assertEqual(battle_details(f, True)["right_lost_slots"], [[1, i] for i in range(1, 6)])
        draw.rectangle((1510, 597, 1516, 601), fill=(126, 105, 112))
        self.assertIsNone(battle_details(f, True)["right_losses"])

    def test_three_full_rows_on_both_sides_with_mixed_hero_widths(self):
        f = sample("aaaaaa", "aaaaad", "adaaaa", hero_rows=(534, 792))
        other = sample("aaaaad", "daaaaa", "aaadaa", right=True, right_heroes=(663, 792))
        f.image.paste(other.image.crop((1350, 530, 1902, 922)), (1350, 530))
        preview = battle_details(f, False)
        self.assertEqual((preview["left_units"], preview["right_units"]), (18, 18))
        self.assertIsNone(preview["left_losses"])
        self.assertIsNone(preview["right_losses"])
        b = battle_details(f, True)
        self.assertEqual((b["left_units"], b["right_units"]), (18, 18))
        self.assertEqual(b["left_lost_slots"], [[2, 6], [3, 2]])
        self.assertEqual(b["right_lost_slots"], [[1, 6], [2, 1], [3, 4]])

    def test_wrong_layout_returns_unknown(self):
        b = battle_details(Frame(Image.new("RGB", (951, 616)), lambda *args: []), True)
        self.assertIsNone(b["left_units"])
        self.assertIsNone(b["left_losses"])
        self.assertIsNone(b["right_power"])

    def test_lone_red_zero_requires_hollow_digit_and_consistent_losses(self):
        f = sample("a", right=True)
        draw = ImageDraw.Draw(f.image)
        draw.ellipse((1178, 988, 1186, 1000), outline=(240, 27, 18), width=2)
        b = battle_details(f, True)
        self.assertEqual(b["right_power"], 0)
        self.assertIsNone(b["right_losses"])  # conflicting surviving portrait
        draw.rectangle((1181, 992, 1183, 996), fill=(240, 27, 18))
        self.assertIsNone(battle_details(f, True)["right_power"])

    def test_two_consistent_digit_reads_required(self):
        f = sample("a")
        digits = iter(["1", "606", "606", "295", "2950", "245", "5", "乙", ""])

        def reader(im, area, zoom):
            if area and area[1] != 930:
                return []
            if area is None and (im.mode != "L" or im.width > 100):
                return []
            return [Line(next(digits), 700, 930, 737, 956)]

        f.reader = Mock(side_effect=reader)
        b = battle_details(f, False)
        self.assertEqual(b["left_power"], 606)
        self.assertIsNone(b["right_power"])


if __name__ == "__main__":
    unittest.main()
