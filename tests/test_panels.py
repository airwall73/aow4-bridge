"""Synthetic menu, map banner and army overview anchors."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image, ImageDraw

from aow4_agent.ocr import Frame, Line
from aow4_agent.vision import View, army_list_visible, settings_visible


def label(name, x, y):
    return Line(name, x-12, y-6, x+12, y+6)


def make_frame(*lines, close=False, blank=False):
    image = Image.new("RGB", (1902, 1233))
    if close:
        ImageDraw.Draw(image).rectangle((708, 128, 718, 138), fill=(150, 25, 20))

    def reader(im, area, zoom):
        if not area:
            return [] if blank else list(lines)
        l, t, r, b = area
        return [s for s in lines if l <= s.x < r and t <= s.y < b]

    return Frame(image, reader)


class PanelTests(unittest.TestCase):
    def test_red_terrain_does_not_hide_selected_army(self):
        for positions in (((495, 132), (470, 123)), ((470, 123), (903, 122))):
            frame = make_frame(label("不羁克拉肯", 144, 145))
            draw = ImageDraw.Draw(frame.image)
            for x, y in positions:
                draw.rectangle((x-12, y-9, x+11, y+11), fill=(126, 90, 65))
                draw.rectangle((x-5, y-5, x+5, y+5), fill=(180, 60, 30))
            v = View(frame)
            v.hud, v.round_label = {"gold": {}, "mana": {}}, 29
            v.army = {"name": "测试军队", "strength": 473}
            self.assertEqual(v.scene, "army")

    def test_close_on_dark_panel_keeps_cities_priority(self):
        frame = make_frame()
        ImageDraw.Draw(frame.image).rectangle((490, 127, 500, 137), fill=(180, 60, 30))
        v = View(frame)
        v.hud, v.army = {"gold": {}, "mana": {}}, {"name": "测试军队", "strength": 473}
        self.assertEqual(v.scene, "cities")

    def test_world_event_banner_on_map_and_selected_army(self):
        banner = [label("不羁克拉肯", 144, 145), label("军队可能遭到它们的伏击", 190, 197)]
        for selected in (None, {"name": "测试军队", "strength": 300}):
            v = View(make_frame(*banner))
            v.hud, v.round_label, v.army = {"gold": {}, "mana": {}}, 25, selected
            self.assertEqual(v.scene, "army" if selected else "map")
            self.assertEqual(v.turn, 25)

    def test_a_single_clue_does_not_make_an_army_panel(self):
        self.assertFalse(army_list_visible(make_frame(close=True)))
        self.assertFalse(army_list_visible(make_frame(label("军队", 355, 162))))
        self.assertFalse(army_list_visible(make_frame(label("军队", 160, 196), close=True)))

    def test_army_tabs_and_local_read_when_whole_frame_is_blank(self):
        title, tab, column = label("军队", 355, 162), label("开启", 177, 243), label("单位", 477, 278)
        self.assertTrue(army_list_visible(make_frame(title, tab)))
        self.assertTrue(army_list_visible(make_frame(tab, column, close=True)))
        self.assertTrue(army_list_visible(make_frame(title, tab, close=True, blank=True)))

    def test_settings_needs_all_footer_buttons_and_a_title_or_tabs(self):
        title = label("设置", 951, 206)
        tabs = [label("主要", 456, 270), label("界面", 704, 270), label("音频", 1200, 270)]
        footer = [label("恢复默认", 599, 1008), label("取消", 951, 1008), label("应用", 1302, 1008)]
        self.assertTrue(settings_visible(make_frame(title, *footer, blank=True)))
        self.assertTrue(settings_visible(make_frame(*tabs, *footer)))
        self.assertFalse(settings_visible(make_frame(title, *tabs, *footer[:-1])))
        self.assertFalse(settings_visible(make_frame(*footer)))
        self.assertFalse(settings_visible(make_frame(title, *footer[:-1], label("应用", 620, 995))))
