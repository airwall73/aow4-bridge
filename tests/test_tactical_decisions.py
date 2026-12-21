"""Tactical interruptions and battle outcomes, with synthetic screens only."""
from pathlib import Path
from types import SimpleNamespace as NS
import sys
import unittest
from unittest.mock import Mock, patch

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from aow4_agent import GameError
from aow4_agent.arguments import parse
from aow4_agent.battle import battle_details
from aow4_agent.commands import dispatch
from aow4_agent.control import Controller
from aow4_agent.ocr import Frame, Line
from aow4_agent.play import advance
from aow4_agent.tactical import confirm_defense, hit_points
from aow4_agent.vision import View


def frame(*rows, arrows=True, shaded=False):
    lines = [Line(text, x-8, y-8, x+8, y+8) for text, x, y in rows]
    image = Image.new("RGB", (1902, 1233), (40, 44, 50))
    if arrows:
        for x in (1640, 1695, 1720, 1762, 1821):
            image.putpixel((x, 62), (4, 5, 7))
        for x in (1667, 1794):
            image.putpixel((x, 62), (155, 175, 177))
    if shaded:
        for x in (505, 675, 1110):
            image.putpixel((x, 260), (8, 58, 40))

    def reader(im, area, zoom):
        if not area:
            return [] if shaded or im.size != image.size else lines
        l, t, r, b = area
        return [s for s in lines if l <= s.x < r and t <= s.y < b]

    return Frame(image, reader)


def retreat():
    return View(frame(("撤退最后一支单位会导致你输掉战斗", 957, 437),
                      ("否", 1132, 521), ("下一单位", 1720, 858),
                      ("回合2", 1722, 1159), arrows=False, shaded=True))


def overlays():
    yield "tactical_retreat", retreat()
    yield "tactical_rout", rout()
    yield "tactical_spells", View(frame(("战斗法术", 951, 106), ("关闭", 950, 1164)))
    yield "tactical_targeting", View(frame(("指定敌方单位", 951, 823), ("无效目标！", 950, 866),
                                           ("取消", 950, 1191), shaded=True))


def rout():
    return View(frame(("现在宣布胜利吗？", 945, 265),
                      ("敌人正在逃离战场。你想宣布胜利并立即赢得这场战斗吗？", 946, 380),
                      ("下一单位", 1720, 858), shaded=True))


def manual():
    return View(frame(("下一单位", 1720, 858)))


def controller(first, *after):
    c = Controller(NS(data={"id": "fixture"}, write=Mock()), Mock(size=(1902, 1233)))
    c._view = first
    pending = iter(after)

    def refresh():
        c._view = next(pending)
        return c._view

    c.refresh = Mock(side_effect=refresh)
    c.mark = Mock()
    c.receipt = Mock()
    return c


class TacticalDecisionTests(unittest.TestCase):
    def setUp(self):
        sleep = patch("aow4_agent.control.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def test_retreat_outranks_end_round_and_background_controls(self):
        f = frame(("结束回合 可以行动的单位 防御模式", 950, 350),
                  ("移动到撤退区域会使其溃败并离开战场！", 940, 306))
        self.assertFalse(confirm_defense(f))
        self.assertEqual(View(f).scene, "tactical_retreat")
        self.assertEqual(View(frame(("撤退", 1720, 858))).scene, "tactical")

    def test_decision_states_have_options_and_no_strategic_turn(self):
        for expected, v in overlays():
            with self.subTest(screen=expected):
                c = controller(v)
                state = c.describe()
                self.assertEqual(state["screen"], expected)
                self.assertIsNone(state["turn"])
                self.assertEqual(state["tactical"]["phase"], "decision")
                self.assertEqual(len(state["tactical"]["options"]), 2)
                self.assertFalse(any(s.startswith("tactical ") for s in state["suggest"]))
                self.assertEqual(advance(c, 2, 1, auto_combat=True)["reason"], expected)
                self.assertFalse(c.sent)

    def test_overlays_block_tactical_and_unguarded_raw_orders(self):
        for expected, v in overlays():
            c = controller(v)
            for command in ("tactical end-turn", "tactical move 320 350", "tactical toggle-auto",
                            "tactical next", "tactical ability 3", "click 770 521", "key enter",
                            "choose 是", "back", "key enter --if-screen " + expected):
                with self.subTest(screen=expected, command=command):
                    with self.assertRaises(GameError) as caught:
                        dispatch(c, parse(command.split()))
                    self.assertEqual(caught.exception.code, "interrupted")
                    self.assertEqual(caught.exception.details["screen"], expected)
                    self.assertTrue(caught.exception.details["decision"]["options"])
                    self.assertFalse(c.sent)
                    c.window.click.assert_not_called()
                    c.window.press.assert_not_called()

    def test_retreat_can_be_cancelled_by_explicit_label_only_once(self):
        c = controller(retreat())
        dispatch(c, parse("choose 否 --if-screen tactical_retreat".split()))
        c.window.click.assert_called_once_with(1132, 521, right=False)
        c.window.press.assert_not_called()

    def test_rout_wins_over_end_round_and_never_guesses_a_label(self):
        f = frame(("结束回合 可以行动的单位 防御模式", 950, 350),
                  ("现在宣布胜利吗？", 945, 265), ("是", 920, 290))
        self.assertFalse(confirm_defense(f))
        c = controller(View(f))
        self.assertEqual(c.view.scene, "tactical_rout")
        with self.assertRaises(GameError) as caught:
            dispatch(c, parse("choose 是 --if-screen tactical_rout".split()))
        self.assertEqual(caught.exception.code, "not_found")
        c.window.click.assert_not_called()
        self.assertEqual(View(frame(("获得胜利", 950, 358))).scene, "tactical")

    def test_rout_cannot_be_accepted_in_an_end_round_command(self):
        for views in ((rout(),), (manual(), rout())):
            c = controller(manual(), *views)
            with self.assertRaises(GameError) as caught:
                dispatch(c, parse(["tactical", "end-turn"]))
            self.assertEqual(caught.exception.details["screen"], "tactical_rout")
            self.assertEqual(c.window.press.call_count, len(views)-1)
            c.window.click.assert_not_called()
            c.receipt.assert_not_called()

    def test_rout_only_explicit_guarded_label_clicks(self):
        def dialog(*labels):
            return View(frame(("现在宣布胜利吗？", 945, 265),
                              ("敌人正在逃离战场。", 946, 380), *labels))
        both = (("是", 769, 488), ("否", 1132, 488))
        for choice, x, y in both:
            c = controller(dialog(*both), manual())
            dispatch(c, parse(["choose", choice, "--if-screen", "tactical_rout"]))
            c.window.click.assert_called_once_with(x, y, right=False)
            c.window.press.assert_not_called()
        for bad in [both[:1], (("是", 1132, 488), ("否", 769, 488)), (*both, *both)]:
            c = controller(dialog(*bad))
            with self.assertRaises(GameError):
                dispatch(c, parse(["choose", "是", "--if-screen", "tactical_rout"]))
            c.window.click.assert_not_called()

    def test_batch_stops_at_edge_before_waiting_for_movement_receipt(self):
        c = controller(manual(), retreat())
        args = parse(["batch", "--step", "tactical move 300 450 --if-screen tactical",
                      "--step", "tactical end-turn --if-screen tactical"])
        with patch("aow4_agent.tactical.unit", return_value={"name": "使者", "ap": 1, "hp": [65, 65]}):
            with self.assertRaises(GameError) as caught:
                dispatch(c, args)
        self.assertEqual(caught.exception.code, "interrupted")
        self.assertEqual(caught.exception.details["step"], 1)
        self.assertEqual(caught.exception.details["screen"], "tactical_retreat")
        self.assertEqual(caught.exception.details["decision"]["options"], ["是", "否"])
        c.window.click.assert_called_once_with(300, 450, right=True)
        c.window.press.assert_not_called()
        c.receipt.assert_not_called()

    def test_end_turn_cannot_answer_a_new_retreat_prompt(self):
        for views in ((retreat(),), (manual(), retreat())):
            c = controller(manual(), *views)
            with self.assertRaises(GameError) as caught:
                dispatch(c, parse(["tactical", "end-turn"]))
            self.assertEqual(caught.exception.details["screen"], "tactical_retreat")
            self.assertEqual(c.window.press.call_count, len(views)-1)
            c.window.click.assert_not_called()
            c.receipt.assert_not_called()

    def test_unknown_phase_never_sends_blind_commands(self):
        c = controller(View(frame()))
        with self.assertRaises(GameError) as caught:
            dispatch(c, parse(["tactical", "toggle-auto"]))
        self.assertEqual(caught.exception.code, "unknown_phase")
        self.assertFalse(c.sent)

    def test_defeat_title_is_read_from_original_or_red_channel(self):
        label = Line("战败", 898, 914, 1004, 964)
        for channel in (False, True):
            f = frame(*([] if channel else [("战败", 951, 939)]), arrows=False)
            old = f.reader
            f.reader = lambda im, area, z: ([label] if channel and im.mode == "L" and im.size == (266, 110)
                                            else old(im, area, z) if area is None else [])
            b = battle_details(f, True)
            self.assertEqual((b["caption"], b["outcome"]), ("战败", "defeat"))
        self.assertIsNone(battle_details(frame(("战败", 88, 420)), True)["outcome"])

    def test_three_digit_hp_requires_a_readable_slash(self):
        bad = Line("1101110", 750, 1198, 809, 1215)
        ok = Line("110/110", 750, 1198, 809, 1215)
        with patch("aow4_agent.tactical.read", side_effect=[[bad], [], [ok]]):
            self.assertEqual(hit_points(frame(), 0), [110, 110])
        with patch("aow4_agent.tactical.read", return_value=[bad]):
            self.assertIsNone(hit_points(frame(), 0))
