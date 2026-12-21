"""Synthetic city panels. Neither game assets nor Windows OCR are required."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image, ImageDraw

from aow4_agent.ocr import Frame, Line
from aow4_agent.vision import View, city_panel


def line(text, x, y, width, height=16):
    return Line(text, x-width//2, y-height//2, x+width//2, y+height//2)


def panel(*, raw=None, strips=None, marks=(), pop_width=12):
    image = Image.new("RGB", (1902, 1233), (15, 12, 15))
    draw = ImageDraw.Draw(image)
    if pop_width:
        draw.rectangle((232-pop_width//2, 574, 231+pop_width//2, 592), (173, 240, 138))
    for y in marks:
        for x in (358, 364, 369):
            image.putpixel((x, y), (214, 204, 170))
    if raw is None:
        raw = [line("工坊", 364, 754, 30), line("生产口粮", 364, 903, 60)]
    if strips is None:
        strips = [[line("试验城", 175, 24, 92, 28), line("4444", 175, 68, 62),
                   line("工坊", 175, 110, 30), line("生产口粮", 175, 156, 60)]] * 2
    calls = []

    def reader(im, area, zoom):
        if im.size == (350, 188):
            calls.append(zoom)
            return strips[len(calls)-1]
        if area is None:
            return [line("3/4", 156, 1096, 28)]
        if area == (0, 640, 460, 942):
            return raw
        return []

    return Frame(image, reader), calls


class CityTest(unittest.TestCase):
    def test_all_city_views_keep_legacy_rows_and_cache_strips(self):
        for scene in ("city", "construction", "recruitment"):
            f, calls = panel(marks=(846,))
            v = View(f)
            v.scene, v.turn, v.hud, v.choices, v.prompt = scene, 12, {}, [], ""
            expected = {"name": "试验城", "building": "工坊", "unit": "生产口粮",
                        "population": 4, "queues": ["工坊", "生产口粮"], "province": "3/4"}
            self.assertEqual(v.describe()["city"], expected)
            self.assertEqual(v.describe()["city"], expected)
            self.assertEqual(len(calls), 2)

    def test_city_title_must_be_complete_centered_and_repeated(self):
        title = line("试验城", 175, 24, 92, 28)
        for other in (line("实验城", 175, 24, 92, 28), line("试验", 175, 24, 92, 28),
                      line("试验城", 205, 24, 92, 28), line("试验城", 175, 9, 92, 28)):
            f, _ = panel(strips=[[title], [other]])
            self.assertIsNone(city_panel(f)["name"])
        f, _ = panel(strips=[[title, title], [title]])
        self.assertIsNone(city_panel(f)["name"])

    def test_scaled_title_must_survive_a_softer_stroke_mask(self):
        def reader(im, area, zoom):
            if im.size != (350, 188):
                return []
            # A dim stroke lost in both high-threshold passes used to turn
            # two readings of the same damaged glyph into a false match.
            title = "黄金之门" if im.getpixel((167, 24)) else "虽金之门"
            return [line(title, 175, 24, 124, 28)]

        f = Frame(Image.new("RGB", (1617, 1048), (0, 0, 0)), reader)
        pen = ImageDraw.Draw(f.image)
        region = f.region(219, 322, 231, 334)
        pen.rectangle(region, (203, 201, 175))
        self.assertIsNone(city_panel(f)["name"])
        pen.rectangle(region, (249, 247, 219))
        self.assertEqual(city_panel(f)["name"], "黄金之门")

    def test_idle_requires_correct_text_and_infinity_mark_on_its_own_row(self):
        rows = [line("生产货品", 175, 110, 60), line("生产口粮", 175, 156, 60)]
        for marks, expected in (((), (None, None)), ((697,), ("生产货品", None)),
                                ((846,), (None, "生产口粮")),
                                ((697, 846), ("生产货品", "生产口粮"))):
            f, _ = panel(raw=[], strips=[rows, rows], marks=marks)
            got = city_panel(f)
            self.assertEqual((got["building"], got["unit"]), expected)
        swapped = [line("生产口粮", 175, 110, 60), line("生产货品", 175, 156, 60)]
        f, _ = panel(raw=[], strips=[swapped, swapped], marks=(697, 846))
        got = city_panel(f)
        self.assertEqual((got["building"], got["unit"]), (None, None))
        f, _ = panel(marks=(697, 846))
        self.assertIsNone(city_panel(f)["building"])

    def test_missing_job_never_promotes_the_next_slot_or_other_row(self):
        raw = [line("铁匠铺", 270, 754, 46), line("闪电符文蟹", 364, 903, 76)]
        rows = [line("铁匠铺", 86, 110, 46), line("闪电符文蟹", 175, 156, 76)]
        f, _ = panel(raw=raw, strips=[rows, rows])
        result = city_panel(f)
        self.assertEqual(result["queues"], ["铁匠铺", "闪电符文蟹"])
        self.assertEqual((result["building"], result["unit"]), (None, "闪电符文蟹"))

    def test_scaled_idle_icon_still_needs_two_dark_holes(self):
        from aow4_agent.city import _infinite
        f = Frame(Image.new("RGB", (1617, 1048), (0, 0, 0)))
        for x in (358, 364, 369):
            f.image.putpixel(tuple(f.at(x, 697)), (130, 125, 107))
        self.assertTrue(_infinite(f, 697))
        f.image.putpixel(tuple(f.at(367, 697)), (90, 86, 78))
        self.assertFalse(_infinite(f, 697))

    def test_disagreement_or_clipping_stays_unknown(self):
        raw = [line("酒馆", 364, 754, 30), line("闪电符文", 364, 903, 76)]
        rows = [line("神坛", 175, 110, 30), line("闪电符文", 175, 156, 76)]
        f, _ = panel(raw=raw, strips=[rows, rows])
        result = city_panel(f)
        self.assertEqual((result["building"], result["unit"]), (None, None))

    def test_tier_is_normalized_only_for_city_hall(self):
        for label, expected in (("11阶市政厅：商人会堂", "II阶市政厅：商人会堂"),
                                ("111阶市政厅：行会大厅", "III阶市政厅：行会大厅"),
                                ("Ⅱ阶市政厅：商人会堂", "II阶市政厅：商人会堂"),
                                ("11个其他建筑", None)):
            rows = [line(label, 175, 110, 154)]
            f, _ = panel(raw=[], strips=[rows, rows])
            self.assertEqual(city_panel(f)["building"], expected)

    def test_population_repeats_the_whole_number_and_checks_width(self):
        for a, b, width, expected in (("12121212", "12121212", 26, 12),
                                      ("7777", "7777", 26, None),
                                      ("7777", "7777", 36, None),
                                      ("5555", "5553", 12, None),
                                      ("4444", "5555", 12, None)):
            rows = [[line(value, 175, 68, 62)] for value in (a, b)]
            f, _ = panel(strips=rows, pop_width=width)
            self.assertEqual(city_panel(f)["population"], expected)

    def test_free_city_without_production_controls(self):
        partial = [line("前航镇", 175, 8, 92, 18)]
        f, _ = panel(raw=[line("臣道：12", 89, 660, 62)], strips=[partial, partial],
                     pop_width=0)
        result = city_panel(f)
        self.assertEqual(result["queues"], ["臣道：12"])
        for field in ("name", "population", "building", "unit"):
            self.assertIsNone(result[field])
