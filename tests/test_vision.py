"""Synthetic UI geometry. Test images and labels contain no game captures or save data."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image, ImageDraw

from aow4_agent.ocr import Frame, Line
from aow4_agent.tactical import confirm_defense, enemy_flags, unit
from aow4_agent.tooltip import tooltip
from aow4_agent.vision import (View, campaign_rows, city_rows, fraction, notice_rows, prepared_spells,
                               priced, read_hud, read_turn_digits, research_badge, research_progress, save_rows)


def label(text, x, y):
    return Line(text, x-7, y-6, x+7, y+6)


def fake_frame(*lines, image=None):
    def reader(im, area, zoom):
        if not area:
            return list(lines)
        x0, y0, x1, y1 = area
        return [line for line in lines if x0 <= line.x < x1 and y0 <= line.y < y1]
    if image is None:
        image = Image.new("RGB", (1902, 1233), (40, 44, 50))
    return Frame(image, reader)


class VisionTest(unittest.TestCase):
    def test_recruitment_price_recheck_preserves_dimmed_and_rejects_icon_digit(self):
        from aow4_agent.vision import production_rows
        for light in (110, 190):
            f = fake_frame(image=Image.new("RGB", (1902, 1233), (light, 80, 60)))
            def reader(image, area, zoom):
                if area[0] == 465:
                    return [label("测试招募", 590, 976), Line("31", 849, 975, 874, 990)]
                if area[0] == 800:
                    return [Line("140", 830, 998, 857, 1013)]
                return [Line("3", 849, 975, 858, 990)]
            f.reader = reader
            row = production_rows(f, True)[0]
            self.assertEqual((row["turns"], row["gold"], row["dimmed"]), (3, 140, light == 110))

    def test_recruitment_conflicting_or_clipped_prices_remain_unknown(self):
        from aow4_agent.vision import production_rows
        for number, left in (("140", 800), ("40", 837)):
            f = fake_frame()
            def reader(image, area, zoom):
                if area[0] == 465:
                    return [label("测试招募", 590, 976), Line("11", 840, 975, 857, 990)]
                return [Line("140" if zoom == 3 else number, left, 998, 857, 1013)]
            f.reader = reader
            row = production_rows(f, True)[0]
            self.assertEqual((row["turns"], row["gold"]), (11, None))

    def test_trespass_overrides_selected_army_and_visible_turn(self):
        army = [label("测试军队", 951, 1021), label("12/40", 1240, 1031), label("回合23", 1722, 1158)]
        heading = label("你即将非法入侵！", 950, 553)
        body = label("你确定要进入领袖的领地吗？", 807, 653)
        controls = [label("通行", 785, 751), label("取消", 1133, 750)]
        for rows in ([heading], [body, *controls], [heading, body, *controls]):
            v = View(fake_frame(*army, *rows))
            self.assertEqual(v.scene, "trespass")
            self.assertIsNone(v.turn)
            self.assertNotIn("army", v.describe())
        self.assertIsNone(View(fake_frame(*army, *controls)).trespass)
        self.assertIsNone(View(fake_frame(label("非法入侵", 935, 640))).trespass)

    def test_enchant_and_continue_need_separate_anchors(self):
        rows = [label("单位附魔", 1570, 354), label("狂热军团", 1570, 551),
                label("全部单位维持费：8", 1570, 578), label("附魔", 1570, 1052), label("取消", 1571, 1107)]
        v = View(fake_frame(*rows))
        self.assertEqual(v.scene, "unit_enchant")
        self.assertEqual(v.enchantment["spell"], "狂热军团")
        self.assertIsNone(View(fake_frame(*rows[:-1])).enchantment)
        f = fake_frame(label("狂热军团", 950, 1049), label("继续", 951, 1115))
        self.assertIsNone(View(f).enchantment)
        for point in ((951, 901), (951, 1006), (898, 950), (1004, 950)):
            f.image.putpixel(point, (58, 58, 58))
        self.assertEqual(View(f).scene, "unit_enchant_result")
        for point in ((951, 901), (951, 1006), (898, 950), (1004, 950)):
            f.image.putpixel(point, (60, 44, 9))
        self.assertEqual(View(f).scene, "unit_enchant_result")

    def test_dark_enchantment_rim_needs_art_inside_circle(self):
        f = fake_frame(label("寻路者附魔", 951, 1049), label("继续", 951, 1115))
        for p in ((951, 901), (951, 1006), (898, 950), (1004, 950)):
            f.image.putpixel(p, (19, 19, 19))
        self.assertIsNone(View(f).enchantment)
        for p in ((951, 905), (951, 1002), (902, 950), (1000, 950)):
            f.image.putpixel(p, (188, 155, 93))
        v = View(f)
        self.assertEqual(v.scene, "unit_enchant_result")
        self.assertEqual(v.enchantment, {"stage": "result", "spell": "寻路者附魔"})

    def test_enchantment_rechecks_incomplete_title_after_both_buttons(self):
        f = fake_frame(label("单位魔", 1570, 354), label("追踪之箭", 1570, 551),
                       label("附魔", 1570, 1052), label("取消", 1571, 1107))
        self.assertIsNone(View(f).enchantment)
        def reader(image, area, zoom):
            if area == (1400, 325, 1740, 388):
                return [label("单位附魔", 1570, 354)]
            return f.reader(image, area, zoom)
        v = View(Frame(f.image, reader))
        self.assertEqual(v.scene, "unit_enchant")
        self.assertEqual(v.enchantment["spell"], "追踪之箭")

    def test_coloured_rim_needs_contrast_at_both_edges(self):
        f = fake_frame(label("追踪之箭", 951, 1049), label("继续", 951, 1115))
        for p in ((951, 901), (951, 1006), (898, 950), (1004, 950)):
            f.image.putpixel(p, (68, 18, 0))
        self.assertIsNone(View(f).enchantment)
        for p in ((951, 905), (951, 1002), (902, 950), (1000, 950)):
            f.image.putpixel(p, (130, 85, 75))
        self.assertEqual(View(f).scene, "unit_enchant_result")
        f.image.putpixel((951, 901), (34, 35, 36))
        self.assertIsNone(View(f).enchantment)

    def test_transformation_needs_anchored_title_and_both_buttons(self):
        rows = [label("种族转换", 1570, 354), label("人类掮客", 1570, 433),
                label("动物亲族", 1570, 617), label("转换", 1570, 1052), label("取消", 1571, 1107)]
        v = View(fake_frame(*rows))
        self.assertEqual(v.scene, "race_transform")
        info = v.describe()["transformation"]
        self.assertEqual((info["spell"], info["race"]), ("动物亲族", "人类掮客"))
        self.assertIsNone(View(fake_frame(*rows[:-1])).transformation)
        self.assertIsNone(View(fake_frame(*rows[1:], label("种族转换", 222, 375))).transformation)

    def test_title_during_animation_is_not_a_transformation_result(self):
        title = label("动物亲族", 973, 162)
        self.assertIsNone(View(fake_frame(title)).transformation)
        v = View(fake_frame(title, label("。一结果", 942, 900), label("目标种族", 951, 984),
                            label("关闭", 953, 1151)))
        self.assertEqual(v.scene, "race_transform_result")
        self.assertEqual(v.transformation["spell"], "动物亲族")
        self.assertIsNone(v.transformation["race"])

    def test_visible_army_row_survives_missing_numerator(self):
        from aow4_agent.vision import army_rows
        rows = [label("40/40", 187, 336), label("40/40", 187, 417),
                label("40／40", 187, 499), label("48/48", 187, 580), label("48/48", 187, 662)]
        partial = rows[:2]+[label("/40", 197, 499)]+rows[3:]
        f = fake_frame()
        f.reader = Mock(side_effect=[partial, rows, rows])
        result = army_rows(f)
        self.assertEqual([i["index"] for i in result], [1, 2, 3, 4, 5])
        self.assertEqual((result[2]["at"], result[2]["movement"]), ([182, 499], 40))

    def test_single_unit_movement_respects_left_shift_and_real_zero(self):
        for value in (0, 1, 40):
            f = fake_frame(label("测试军队", 951, 1021), label("90", 641, 1030))
            original = f.reader
            def read(im, area, zoom):
                if area and 1100 < area[0] < 1300:
                    return [label(f"{value if area[0] <= 1184 else 0}/40", 1216, 1031)]
                return original(im, area, zoom)
            f.reader = read
            self.assertEqual(View(f).army["movement"], value)

    def test_conflicting_army_fraction_stays_unreadable(self):
        f = fake_frame(label("测试军队", 951, 1021), label("90", 641, 1030))
        original = f.reader
        f.reader = lambda im, area, zoom: ([label("40/40" if zoom == 4.6 else "0/40", 1216, 1031)]
                                         if area and area[0] > 1100 else original(im, area, zoom))
        self.assertIsNone(View(f).army["movement"])

    def test_missing_or_ambiguous_army_never_renumbers_scout(self):
        from aow4_agent.vision import army_rows
        scout = label("48/48", 187, 580)
        for middle in ([], [label("／40", 194, 499)], [label("40/40", 187, 535)]):
            rows = army_rows(fake_frame(label("40/40", 187, 336), *middle, scout))
            self.assertEqual([r["index"] for r in rows], [1, 4])
        f = fake_frame()
        f.reader = lambda im, area, zoom: [label("40/40" if zoom == 3 else "0/40", 187, 499), scout]
        self.assertEqual([r["index"] for r in army_rows(f)], [4])

    def test_resource_parsing(self):
        self.assertEqual(priced("＠1２3+40"), {"stock": 123, "income": 40})
        self.assertEqual(priced("480−7"), {"stock": 480, "income": -7})
        self.assertIsNone(priced("50+1225+20"))
        self.assertIsNone(priced("12/20"))
        self.assertEqual(fraction("40／48之"), [40, 48])
        self.assertIsNone(fraction("10"))

    def test_power_fallback_trims_shield_without_choosing_a_single_number(self):
        from aow4_agent.tooltip import _power
        f = fake_frame()
        f.reader = lambda im, area, zoom: [label("606" if area[2]-area[0] == 50 else "《606", 803, 760)]
        self.assertEqual(_power(f, 803, 760), 606)
        f = fake_frame()
        f.reader = lambda im, area, zoom: [label("606" if zoom == 4 else "《606", 803, 760)]
        self.assertIsNone(_power(f, 803, 760))
    def test_resource_segments(self):
        f = fake_frame(label("63", 69, 16), label("1100+40", 155, 16), label("2507+111", 797, 16),
                       label("703+44", 900, 16), label("170+0", 1012, 16), label("50/50", 1120, 16))
        old_reader = f.reader
        f.reader = lambda image, area, zoom: (
            [label("631100+40", 142, 16)] if area and area[2] == 1175 else old_reader(image, area, zoom))
        hud = read_hud(f)
        self.assertEqual(hud["knowledge"], 63)
        self.assertEqual(hud["imperium"]["stock"], 1100)
        self.assertEqual(hud["mana"]["income"], 44)
        self.assertEqual(hud["casting"], [50, 50])

    def test_compact_hud_has_no_special_resource(self):
        f = fake_frame(label("60", 69, 16), label("240+40", 165, 16), label("265+80", 842, 16),
                       label("196+20", 955, 16), label("30/45", 1060, 16))
        draw = ImageDraw.Draw(f.image)
        draw.rectangle((788, 6, 804, 23), fill=(240, 186, 53))
        draw.rectangle((902, 6, 918, 23), fill=(60, 140, 234))
        hud = read_hud(f)
        self.assertEqual(hud["gold"], {"stock": 265, "income": 80})
        self.assertEqual(hud["mana"], {"stock": 196, "income": 20})
        self.assertEqual(hud["casting"], [30, 45])
        self.assertNotIn("special", hud)

    def test_research_progress_ignores_book_and_other_rows(self):
        f = fake_frame()
        lines = [label("剩余回合：1 (110/1500)", 155, 313), label("0", 230, 346)]
        f.reader = Mock(side_effect=[[label("1 (10/150", 143, 313)],
            [label("1 (110/150", 143, 313)], [label("1 (110/150", 143, 313)]])
        ImageDraw.Draw(f.image).rectangle((171, 307, 180, 319), fill=(220, 130, 240))
        self.assertEqual(research_progress(f, lines), [110, 150])
        f = fake_frame()
        self.assertEqual(research_progress(f, [label("剩余回合：1 (110/150", 145, 313),
                         label("0", 250, 334)]), [110, 150])
        self.assertIsNone(research_progress(f, [label("其他说明 10/80", 150, 300)]))

    def test_city_name_fallback_when_only_a_number_was_read(self):
        f = fake_frame()
        f.reader = Mock(side_effect=[[label("3", 90, 279)], [label("黄金之门", 112, 279)]])
        self.assertEqual(city_rows(f)[0]["name"], "黄金之门")

    def test_turn_context_and_fallback(self):
        self.assertEqual(View(fake_frame(label("回合３０", 1722, 1159))).turn, 30)
        self.assertEqual(View(fake_frame(label("向口30", 1722, 1159))).turn, 30)
        self.assertIsNone(View(fake_frame(label("回合99", 512, 334))).turn)
        self.assertIsNone(View(fake_frame(label("回合0", 1722, 1158))).turn)
        with patch("aow4_agent.ocr.read", return_value=[label("@å44", 1724, 1158)]) as ocr:
            self.assertEqual(read_turn_digits(fake_frame(label("回合", 1722, 1158))), 44)
            self.assertEqual(ocr.call_count, 2)
        with patch("aow4_agent.ocr.read", return_value=[label("44", 1739, 1158)]):
            self.assertIsNone(read_turn_digits(fake_frame()))

    def test_turn_fallback_requires_agreement(self):
        with patch("aow4_agent.ocr.read", side_effect=[[label("14", 1726, 1159)],
                   [label("4", 1726, 1159)], [label("99", 1726, 1159)], []]):
            self.assertIsNone(read_turn_digits(fake_frame(label("回合", 1722, 1158))))

    def test_turn_clipped_digit_or_extra_punctuation_needs_centered_support(self):
        clipped = Line("回合1", 1696, 1150, 1738, 1166)
        dropped = Line("回口8", 1696, 1150, 1747, 1166)
        good = Line("回合18", 1697, 1150, 1747, 1166)
        speck = Line("回合18·", 1697, 1150, 1760, 1166)
        f = fake_frame()
        f.reader = Mock(side_effect=[[clipped], [dropped], [good], [speck]])
        self.assertEqual(View(f).round_label, 18)
        f = fake_frame(speck)
        with patch("aow4_agent.vision.read_turn_digits", return_value=None):
            self.assertIsNone(View(f).round_label)

    def test_conflicting_centered_turns_stay_unknown(self):
        f = fake_frame()
        f.reader = lambda im, area, zoom: [label("回合18" if zoom == 4.5 else "回合19", 1722, 1158)]
        self.assertIsNone(View(f).round_label)

    def test_tactical_and_strategic_rounds_are_distinct(self):
        f = fake_frame(label("回合2", 1722, 1159), label("已保存游戏", 123, 305))
        for x in (1640, 1695, 1720, 1762, 1821):
            f.image.putpixel((x, 62), (1, 4, 2))
        for x in (1667, 1794):
            f.image.putpixel((x, 62), (95, 126, 90))
        v = View(f)
        self.assertEqual(v.scene, "tactical")
        self.assertEqual(v.round_label, 2)
        self.assertIsNone(v.turn)

    def test_unit_ap_and_hp(self):
        f = fake_frame(label("奥术师", 787, 1075))
        for x, y in ((593, 1046), (637, 1037)):
            f.image.putpixel((x, y), (251, 253, 255))
        f.image.putpixel((680, 1047), (0, 0, 0))
        with patch("aow4_agent.tactical.read", return_value=[label("41/45", 770, 1200)]):
            self.assertEqual(unit(f), {"ap": 2, "name": "奥术师", "hp": [41, 45]})
        with patch("aow4_agent.tactical.read", return_value=[label("451/45", 770, 1200)]):
            self.assertIsNone(unit(f)["hp"])

    def test_shifted_hero_uses_heart_centre_and_rejects_clipped_hp(self):
        f = fake_frame(label("领袖", 712, 1075))
        draw = ImageDraw.Draw(f.image)
        draw.rectangle((638, 1197, 662, 1208), fill=(192, 46, 16))
        for x, y in ((523, 1046), (567, 1037), (610, 1047)):
            f.image.putpixel((x, y), (243, 245, 255))
        with patch("aow4_agent.tactical.read", side_effect=[
                [label("4/8", 710, 1201)], [label("34/80", 710, 1201)]]) as ocr:
            self.assertEqual(unit(f), {"name": "领袖", "ap": 3, "hp": [34, 80]})
            self.assertEqual(ocr.call_args_list[0].args[1][0], 660)

    def test_shaded_confirmation_can_be_read_locally(self):
        f = fake_frame()
        for x in (505, 675, 1110):
            f.image.putpixel((x, 260), (16, 64, 71))
        f.reader = lambda im, area, zoom: ([label("结束回合 可以行动的单位 防御模式", 660, 320)]
                                          if area else [])
        self.assertTrue(confirm_defense(f))
        self.assertFalse(confirm_defense(fake_frame()))

    def test_flag_estimates_exclude_bottom_hud(self):
        f = fake_frame()
        pen = ImageDraw.Draw(f.image)
        pen.rectangle((240, 300, 280, 340), fill=(150, 0, 1))
        pen.rectangle((610, 1055, 650, 1095), fill=(150, 0, 1))
        flags = enemy_flags(f)
        self.assertEqual(len(flags), 1)
        self.assertLess(abs(flags[0][0]-260), 4)

    def test_calibration_anchor_and_cache(self):
        f = fake_frame(image=Image.new("RGB", (2002, 1233)))
        self.assertEqual(f.at(951, 615, "cc"), [1001, 615])
        self.assertEqual(f.at(1822, 1115, "rb"), [1922, 1115])
        self.assertEqual(f.at(64, 55), [64, 55])
        f.reader = Mock(return_value=[])
        f.crop(10, 11, 27, 29)
        f.crop(10, 11, 27, 29)
        f.reader.assert_called_once()
        self.assertFalse(research_badge(f))

    def test_story_mentions_spellbook_is_not_spellbook(self):
        story = fake_frame(label("施放世界地图法术将逐步累积", 466, 621))
        self.assertNotEqual(View(story).scene, "spells")
        self.assertEqual(View(fake_frame(label("世界地图法术", 951, 101))).scene, "spells")

    def test_tome_not_research(self):
        f = fake_frame(label("选择你的下一部魔法魔典", 950, 99), label("显示魔典图书馆", 951, 1178),
                       label("精灵魔典", 951, 510))
        self.assertEqual(View(f).scene, "tome")
        self.assertFalse(View(f).choices)
        self.assertEqual(View(f).describe()["tome"]["name"], "精灵魔典")
        self.assertEqual(View(fake_frame(label("奥术研究", 951, 425))).scene, "research")

    def test_campaign_and_save_rows(self):
        f = fake_frame(label("第一战局", 348, 326), label("回合4", 338, 357), label("第二战局", 348, 408),
                       label("回合30", 338, 438), label("战略回合4", 688, 324),
                       label("18December2607：42", 776, 356), label("游戏开始", 684, 407))
        f.image.putpixel((547, 344), (18, 42, 57))
        rows = campaign_rows(f)
        self.assertEqual([r["turn"] for r in rows], [4, 30])
        self.assertEqual([r["selected"] for r in rows], [True, False])
        self.assertEqual([r["name"] for r in save_rows(f)], ["战略回合4", "游戏开始"])

    def test_spells_need_ready_label(self):
        f = fake_frame(label("新法术", 538, 548), label("就绪", 538, 525), label("测试二", 820, 548))
        self.assertEqual([r["ready"] for r in prepared_spells(f)], [True, False])

    def test_no_unanchored_notice(self):
        self.assertFalse(notice_rows(fake_frame(label("好", 1133, 719), label("外交", 786, 719))))

    def test_probe_requires_nearby_panel_and_preserves_visible_cost(self):
        f = fake_frame(label("沃野", 650, 432), label("６上移动点数花费", 715, 462),
                       image=Image.new("RGB", (1902, 1233), (170, 145, 115)))
        self.assertFalse(tooltip(f, (590, 420))["found"])
        pen = ImageDraw.Draw(f.image)
        pen.rectangle((610, 410, 810, 485), fill=(35, 25, 55), outline=(130, 110, 78), width=2)
        result = tooltip(f, (590, 420))
        self.assertTrue(result["found"])
        self.assertEqual(result["kind"], "movement_cost")
        self.assertEqual(result["terrain"], "沃野")
        self.assertEqual(result["movement_cost"], 6)
        self.assertFalse(tooltip(f, (301, 412))["found"])

    def test_probe_forecast_and_unit_do_not_use_map_text(self):
        f = fake_frame(label("攻击营地", 730, 412), label("风险战斗", 735, 452), label("335", 624, 514),
                       label("295", 880, 514), label("600", 1301, 486))
        with patch("aow4_agent.tooltip._panels", return_value=[(500, 390, 1000, 570)]):
            info = tooltip(f, (480, 400))
        self.assertEqual((info["kind"], info["left_power"], info["right_power"]), ("attack_preview", 335, 295))
        self.assertNotIn("600", info["lines"])
        f = fake_frame(label("法师", 560, 410), label("60/60", 800, 415), label("法师单位", 595, 443))
        with patch("aow4_agent.tooltip._panels", return_value=[(500, 390, 820, 720)]):
            info = tooltip(f, (482, 386))
        self.assertEqual((info["kind"], info["hp"]), ("unit", [60,60]))

    def test_wrapped_choices_and_narrative(self):
        from aow4_agent.vision import event_rows
        f = fake_frame(label("故事", 325, 412), label("这是一段正文", 338, 544),
                       label("第一项", 353, 741), label("第二个选项的开头", 353, 789),
                       label("末尾", 343, 817), label("第三项", 355, 867))
        pen = ImageDraw.Draw(f.image)
        for y0, y1 in [(721, 761), (771, 836), (846, 886)]:
            pen.rectangle((320, y0, 1000, y1), fill=(28, 21, 13))
            pen.rectangle((353, y0 + 14, 525, y0+20), fill=(215, 172, 70))
        rows = event_rows(f)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[0]["name"], "第一项")
        self.assertIn("末尾", rows[1]["name"])
        self.assertEqual(rows[2]["index"], 3)

    def test_tactical_confirm_requires_defense_message(self):
        self.assertNotEqual(View(fake_frame(label("是否确定？", 951, 265))).scene, "tactical_confirm")
        f = fake_frame(label("是否确定？", 951, 265), label("你尚有可以行动的单位。结束回合将进入防御模式", 951, 380))
        self.assertEqual(View(f).scene, "tactical_confirm")


if __name__ == "__main__":
    unittest.main()
