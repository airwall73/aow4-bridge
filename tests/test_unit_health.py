"""Life totals must come from the unit header or the selected tactical panel."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from aow4_agent.arguments import parse
from aow4_agent.commands import dispatch
from aow4_agent.health_text import plain_health
from aow4_agent.ocr import Frame, Line
from aow4_agent.tactical import hit_points, unit
from aow4_agent.tooltip import tooltip


def line(text, x=770, y=1205):
    return Line(text, x-8, y-8, x+8, y+8)


def tactical():
    image = Image.new("RGB", (1902, 1233))
    image.putpixel((593, 1046), (245, 245, 245))
    return Frame(image, lambda *args: [line("雇工", 786, 1090)])


def card(readings, heart=True):
    im = Image.new("RGB", (1902, 1233))
    if heart:
        ImageDraw.Draw(im).rectangle((1242, 620, 1258, 623), fill=(180, 47, 22))
    answers = iter(readings)
    def reader(image, area, zoom):
        if area == (1158, 611, 1235, 647):
            return [line(next(answers), 1210, 628)]
        return [line("雇工", 974, 628), line("1/65等", 1220, 628),
                line("远程里位", 997, 654), line("5/80", 1190, 710),
                line("陆地移动10/40", 1058, 926)]
    return Frame(im, reader)


class TacticalHealthTests(unittest.TestCase):
    def fraction_area(self, displayed=3):
        f = tactical()
        d = ImageDraw.Draw(f.image)
        x, y = 741, 1195
        split = 13 + 9*displayed
        d.rectangle((x+9, y+5, x+9*displayed+8, y+19), fill=(220,)*3)
        d.line((x+split+4, y+4, x+split+1, y+20), fill=(232,)*3)
        d.rectangle((x+split+7, y+8, x+split+26, y+18), fill=(201,)*3)
        return f

    def test_slash_position_rejects_clipped_current_hp(self):
        f = self.fraction_area()
        with patch("aow4_agent.tactical.read", return_value=[line("5/205")]):
            self.assertIsNone(hit_points(f, 0))
        with patch("aow4_agent.tactical.read", return_value=[line("205/205")]) as reader:
            self.assertEqual(hit_points(f, 0), [205, 205])
            self.assertEqual(reader.call_count, 2)
        with patch("aow4_agent.tactical.read", return_value=[line("5/205")]):
            self.assertEqual(hit_points(self.fraction_area(1), 0), [5, 205])

    def test_layout_agrees_but_ocr_disagrees(self):
        f = self.fraction_area(2)
        with patch("aow4_agent.tactical.read", side_effect=[[line("53/105")], [line("93/105")]]):
            self.assertIsNone(hit_points(f, 0))
        with patch("aow4_agent.tactical.read", return_value=[line("93/15")]):
            self.assertIsNone(hit_points(f, 0))

    def test_stroke_read_requires_two_contrast_levels_and_valid_numbers(self):
        crop = self.fraction_area().image.crop((740, 1185, 842, 1224))
        with patch("aow4_agent.health_text._digit", side_effect=[2, 0, 5, 2, 0, 5]*2):
            self.assertEqual(plain_health(crop), ((3, 3), [205, 205]))
        with patch("aow4_agent.health_text._digit", side_effect=[2, 0, 5, 2, 0, 5, 1, 0, 5, 2, 0, 5]):
            self.assertEqual(plain_health(crop), ((3, 3), None))
        with patch("aow4_agent.health_text._digit", side_effect=[2, 0, 5, 1, 0, 5]):
            self.assertEqual(plain_health(crop), ((3, 3), None))
        self.assertEqual(plain_health(Image.new("RGB", (102, 39))), (None, None))
        self.assertEqual(plain_health(Image.new("L", (102, 39))), (None, None))

    def test_low_hp_retry_after_invalid_fraction(self):
        bad = [line("91/45")]
        with patch("aow4_agent.tactical.read", side_effect=[bad]*7+[[line("9/45")]]):
            self.assertEqual(hit_points(tactical(), 0), [9, 45])

    def test_temporary_hp_separate_from_displayed_total(self):
        f = tactical()
        ImageDraw.Draw(f.image).rectangle((772, 1201, 795, 1211), fill=(3, 148, 152))
        with patch("aow4_agent.tactical.read", return_value=[line("15（+14）/55")]):
            self.assertEqual(unit(f), {"name": "雇工", "hp": [15, 55], "temporary_hp": 14, "ap": 1})
        for text in ("15(+14)/", "14/55", "15(+14)/53", "15(+16)/55"):
            with patch("aow4_agent.tactical.read", side_effect=[[line("15(+14)/55")], [line(text)]]):
                self.assertIsNone(hit_points(f, 0))


@patch("aow4_agent.tooltip._panels", return_value=[(947, 607, 1268, 984)])
class CardHealthTests(unittest.TestCase):
    def test_card_hover_keeps_raw_text_and_reads_header(self, _):
        f = card(["1/65", "1/65"])
        c = Mock(view=SimpleNamespace(f=f))
        result = dispatch(c, parse(["army", "unit", "4"]))
        c.hover.assert_called_once_with([949, 1127], delay=1.1)
        self.assertIn("5/80", result["tooltip_region"])
        self.assertEqual(result["tooltip"]["kind"], "unit")
        self.assertEqual(result["tooltip"]["hp"], [1, 65])

    def test_general_probe_does_not_inherit_card_distance(self, _):
        f = card(["1/65", "1/65"])
        self.assertFalse(tooltip(f, (949, 1127))["found"])
        self.assertFalse(tooltip(f, (850, 1127), army_card=True)["found"])
        self.assertEqual(tooltip(f, (973, 1000))["hp"], [1, 65])

    def test_no_heart_or_conflicting_numbers_cannot_supply_hp(self, _):
        self.assertNotIn("hp", tooltip(card([], heart=False), (973, 1000)))
        for readings in (["1/65", "1/66", ""], ["1/6", "1/6", "1/6"], ["", "", ""]):
            self.assertNotIn("hp", tooltip(card(readings), (973, 1000)))
