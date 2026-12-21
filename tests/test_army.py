"""Synthetic selected-army bars and army list rows. No game capture required."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image, ImageDraw

from aow4_agent.ocr import Frame, Line
from aow4_agent.vision import _army_strength, army_rows, selected_army


def field(value, left=611, right=639, y=1032):
    return Line(value, left, y-7, right, y+7)


def power_frame(*reads, left=611, digits=3):
    image = Image.new("RGB", (1902, 1233), (24, 33, 36))
    draw = ImageDraw.Draw(image)
    for i in range(digits):
        x = left + 10*i
        draw.rectangle((x, 1026, x+7, 1037), (155, 219, 140))
    answers = iter(reads)
    return Frame(image, lambda im, region, zoom: next(answers, []))


def list_frame(*rows):
    image = Image.new("RGB", (1902, 1233), (9, 17, 19))
    draw = ImageDraw.Draw(image)
    movement = []
    for j, slots in enumerate(rows):
        y = round(336+81.5*j)
        movement.append(field("40/40", 165, 210, y))
        for i, status in enumerate(slots):
            x = 279 + 75*i
            if status == "h":  # highlighted empty slot has horizontal bands
                draw.rectangle((x-22, y-22, x+22, y-15), (70, 82, 81))
            if status in ("x", "?"):
                light = 195 if status == "x" else 41
                for column in range(x-20, x+19, 12):
                    draw.rectangle((column, y-21, column+5, y+22), (light, light, light))
    return Frame(image, lambda im, region, zoom: movement)


class ArmyTest(unittest.TestCase):
    def test_partial_648_read_recovered_from_two_tight_reads(self):
        for partial in (field("8", 630), field("48", 620), field("48"), field("8")):
            f = power_frame([field("648")], [field("648")])
            self.assertEqual(_army_strength(f, [partial]), 648)

    def test_partials_never_survive_as_single_or_double_digit_power(self):
        for partial in (field("8", 630), field("48", 620), field("48"), field("8")):
            f = power_frame(*([[partial]]*5))
            self.assertIsNone(_army_strength(f, [partial]))
        self.assertIsNone(_army_strength(power_frame([field("648")]), []))
        self.assertIsNone(_army_strength(power_frame([field("643")]), [field("648")]))

    def test_two_and_four_digit_bands_account_for_horizontal_shift(self):
        for left, number in ((632, "90"), (590, "1234")):
            hit = field(number, left, left+10*len(number)-2)
            frame = power_frame([hit], left=left, digits=len(number))
            self.assertEqual(_army_strength(frame, [hit]), int(number))

    def test_enemy_tooltip_cannot_supply_hidden_power(self):
        overlay = field("290", 621, 650, 994)
        self.assertIsNone(_army_strength(power_frame(digits=0), [overlay]))
        self.assertIsNone(_army_strength(power_frame([overlay], [overlay]), [overlay]))

    def test_map_banner_above_the_army_is_not_the_selected_name(self):
        broad = [field("上方城市", 896, 1008, 991), field("本方军队", 896, 1008, 1021),
                 field("648"), field("40/40", 1210, 1262)]
        frame = power_frame(broad, [broad[-1]], [broad[-1]], [field("648")])
        self.assertEqual(selected_army(frame), {"name": "本方军队", "movement": 40,
                                               "max_movement": 40, "strength": 648})

    def test_ready_rows_include_highlighted_empty_slots(self):
        rows = army_rows(list_frame("xxxxxx", "xxhhhh", "x", "x"))
        self.assertEqual([row["units_estimate"] for row in rows], [6, 2, 1, 1])

    def test_missing_entire_portrait_row_invalidates_earlier_prefix_counts(self):
        rows = army_rows(list_frame("xxx", "x", "", ""))
        self.assertEqual([row["index"] for row in rows], [1, 2, 3, 4])
        self.assertEqual([row["movement"] for row in rows], [40]*4)
        self.assertEqual([row["units_estimate"] for row in rows], [None]*4)

    def test_faint_trailing_portraits_and_holes_do_not_look_empty(self):
        rows = army_rows(list_frame("xxx???", "x?", "x x", "x"))
        self.assertEqual([row["units_estimate"] for row in rows], [None, None, None, 1])
