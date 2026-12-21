"""Controller and bounded policy tests using deterministic virtual frames."""
from pathlib import Path
from types import SimpleNamespace as NS
import sys
import unittest
from unittest.mock import Mock, patch, call

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from aow4_agent import GameError
from aow4_agent.arguments import parse
from aow4_agent.commands import dispatch
from aow4_agent.control import Controller, guard_for
from aow4_agent.game_log import Cursor
from aow4_agent.play import advance


def view(scene="map", turn=5, choices=None, **kwargs):
    f = NS(image=NS(size=(1902, 1233)), s=1., w=1902, h=1233)
    return NS(f=f, scene=scene, turn=turn, choices=choices or [], prompt="需要下令", hud={}, **kwargs)


def controller(current=None):
    c = Controller(NS(data={"id": "one"}, write=Mock(), player=1, log=None), Mock(size=(1902, 1233)))
    c._view = current or view()
    return c


def frame_sequence(c, *frames):
    pending = iter(frames)
    def refresh():
        c._view = next(pending)
        return c._view
    c.refresh = Mock(side_effect=refresh)


class ControlsTest(unittest.TestCase):
    def setUp(self):
        sleep = patch("aow4_agent.control.time.sleep")
        sleep.start()
        self.addCleanup(sleep.stop)

    def test_guard_depends_on_session_revision_and_decision(self):
        v = view()
        a = guard_for(v, "s", 2)
        self.assertEqual(a, guard_for(view(), "s", 2))
        self.assertNotEqual(a, guard_for(v, "another", 2))
        self.assertNotEqual(a, guard_for(v, "s", 3))
        self.assertNotEqual(a, guard_for(view(turn=6), "s", 2))
        first = guard_for(view("event", None, [{"name": "A"}]), "s", 2)
        second = guard_for(view("event", None, [{"name": "B"}]), "s", 2)
        self.assertNotEqual(first, second)

    def test_guard_tracks_tactical_round_and_selected_army(self):
        t = view("tactical", None, tactical={"round": 1, "phase": "manual", "unit": None})
        a = guard_for(t, "s", 1)
        t.tactical["round"] = 2
        self.assertNotEqual(a, guard_for(t, "s", 1))
        v = view("army", 6, army={"name": "A", "movement": 10})
        before = guard_for(v, "s", 2)
        v.army["movement"] = 5
        self.assertNotEqual(before, guard_for(v, "s", 2))

    def test_guard_checked_before_input(self):
        c = controller()
        c.check(c.guard, 5, "map")
        for options in ({"guard": "old"}, {"turn": 9}, {"screen": "battle"}):
            with self.assertRaises(GameError):
                c.check(**options)
        self.assertFalse(c.sent)
        c.window.press.assert_not_called()
        c.window.click.assert_not_called()
        c.session.write.assert_not_called()

    def test_missing_army_index_cannot_select_the_next_scout(self):
        scout = {"index": 4, "movement": 48, "max_movement": 48, "at": [182, 580]}
        c = controller(view("armies", 21, [scout]))
        frame_sequence(c, c.view)  # The row is still missing after the fade-in retry.
        before = c.guard
        with self.assertRaises(GameError) as ctx:
            c.select("armies", 3)
        self.assertEqual(ctx.exception.code, "not_found")
        c.refresh.assert_called_once_with()
        self.assertFalse(c.sent)
        c.window.click.assert_not_called()
        scout["index"] = 3
        self.assertNotEqual(c.guard, before)

    def test_mutation_invalidates_old_guard(self):
        c = controller()
        token = c.guard
        c.key("n")
        c._view = view()
        self.assertNotEqual(c.guard, token)
        self.assertEqual(c.session.data["revision"], 1)
        self.assertTrue(c.sent)
        c.window.press.assert_called_once()

    def test_unknown_never_starts_or_selects(self):
        for cmd in ("new-game", "city open 1", "research pick 1", "tactical move 10 10", "event 1",
                    "army move 1 2", "ack", "combat auto", "contact leave", "tome select",
                    "end-turn", "save", "spell launch 20 20", "empire 30 30"):
            c = controller(view("unknown", None))
            with self.subTest(cmd=cmd):
                with self.assertRaises(GameError):
                    dispatch(c, parse(cmd.split()))
                self.assertFalse(c.sent)
                c.window.press.assert_not_called()
                c.window.click.assert_not_called()

    def test_trespass_blocks_orders_and_unguarded_raw_input(self):
        for cmd in ("army move 908 411", "army confirm", "next", "end-turn",
                    "click 908 411", "click 908 411 --right", "click 908 411 --right --if-screen trespass",
                    "key enter", "choose 通行", "scroll 400 400 1"):
            c = controller(view("trespass", None))
            with self.subTest(cmd=cmd), self.assertRaises(GameError):
                dispatch(c, parse(cmd.split()))
            self.assertFalse(c.sent)
            c.window.click.assert_not_called()
            c.window.press.assert_not_called()
        self.assertEqual(advance(c, 2, 5, auto_combat=True, ack=True)["reason"], "trespass")
        self.assertFalse(c.sent)

    def test_trespass_cancel_is_explicit_and_clicks_once(self):
        from aow4_agent.ocr import Line
        c = controller(view("trespass", None))
        c.view.f.lines = [Line("取消", 1110, 740, 1150, 760)]
        dispatch(c, parse("choose 取消 --if-screen trespass".split()))
        c.window.click.assert_called_once_with(1130, 750, right=False)

    def test_post_input_frame_does_not_repeat_or_pass_decisions(self):
        for scene in ("event", "contact", "reward", "trespass", "battle", "battle_result",
                      "unit_enchant", "race_transform", "hero_skills", "research", "tome"):
            c = controller()
            c.click((120, 210))
            frame_sequence(c, view("army", None, army={"movement": 12}), view(scene, None))
            self.assertEqual(c._post_input_frame(), 1)
            self.assertEqual(c.view.scene, scene)
            c.window.click.assert_called_once_with(120, 210, right=False)
            c.window.press.assert_not_called()

    def test_post_input_frame_is_bounded_and_respects_verified_frames(self):
        c = controller()
        c.key("w")
        frame_sequence(c, view("loading", None), view("unknown", None), view("unknown", None))
        self.assertEqual(c._post_input_frame(), 2)
        self.assertEqual(c._post_input_frame(), 0)
        self.assertEqual(c.refresh.call_count, 3)
        c.window.press.assert_called_once_with("w", .08)
        c = controller()
        c.click((120, 210))
        frame_sequence(c, view("army", 23, army={"movement": 0}))
        self.assertEqual(c._post_input_frame(), 0)
        c.refresh.assert_called_once()

    def test_load_requires_explicit_discard_before_navigating(self):
        c = controller()
        with self.assertRaisesRegex(GameError, "discard"):
            c.load("战略回合6", False)
        self.assertFalse(c.sent)

    def test_load_stops_on_unknown_selected_campaign(self):
        c = controller(view("load", None, [{"name": "foo", "index": 1}], campaigns=[]))
        with self.assertRaisesRegex(GameError, "current load panel"):
            c.load("foo", True)
        self.assertFalse(c.sent)

    def test_no_receipt_source_no_event_click(self):
        c = controller(view("event", None, [{"index": 1, "name": "走", "at": [25, 25]}]))
        with self.assertRaisesRegex(GameError, "log"):
            c.event("1")
        self.assertFalse(c.sent)

    def test_grey_event_skipped(self):
        c = controller(view("event", None, [{"index": 1, "name": "走", "at": [5, 5], "dimmed": True}]))
        with self.assertRaisesRegex(GameError, "disabled"):
            c.event("1")
        self.assertEqual(advance(c, 3, 6, event=1)["reason"], "event_dimmed")
        c.window.click.assert_not_called()

    def test_bad_map_coordinates_never_sent(self):
        for at in ((0, 5), (40, 50), (1835, 201), (1610, 1016), (923, 1127), (1950, 600)):
            c = controller(view("army", 2, army={"movement": 37}))
            with self.assertRaisesRegex(GameError, "outside"):
                c.movement(*at)
            c.window.click.assert_not_called()
        c = controller(view("army", 2, army={"movement": 0}))
        with self.assertRaisesRegex(GameError, "movement"):
            c.movement(200, 200)
        self.assertFalse(c.sent)

    def test_research_switch_requires_explicit_opt_in(self):
        for active in (True, None):
            c = controller(view("research", None, [{"index": 1, "name": "A", "at": [75, 220]}]))
            c.research_info = Mock(return_value={"active": active, "name": "B"})
            with self.assertRaisesRegex(GameError, "switch"):
                c.research("1")
            self.assertFalse(c.research("1", auto=True)["changed"])
            c.window.click.assert_not_called()

    def test_cast_opens_race_picker_without_confirming_or_aiming(self):
        prepared = [{"index": 1, "name": "动物亲族", "ready": True, "at": [538, 461]}]
        for scene in ("race_transform", "unit_enchant", "targeting", "event"):
            c = controller(view("spells", None))
            frame_sequence(c, view("unknown", None), view(scene, None))
            with patch("aow4_agent.vision.prepared_spells", return_value=prepared):
                if scene == "event":
                    with self.assertRaises(GameError) as ctx:
                        dispatch(c, parse("spell cast 1".split()))
                    self.assertEqual(ctx.exception.code, "interrupted")
                else:
                    result = dispatch(c, parse("spell cast 1".split()))
                    self.assertEqual(result["verification"], scene+"_screen")
            self.assertEqual(c.view.scene, scene)
            if scene in {"race_transform", "unit_enchant"}:
                self.assertEqual(advance(c, 1, 3, ack=True)["reason"], scene)
                with self.assertRaises(GameError):
                    dispatch(c, parse("spell launch 505 451".split()))
            c.window.click.assert_called_once_with(538, 461, right=False)

    def test_explicit_transform_waits_only_for_result_or_new_decision(self):
        from aow4_agent.ocr import Line
        for scene in ("race_transform_result", "event", "battle"):
            c = controller(view("race_transform", None))
            c.view.f.lines = [Line("转换", 1540, 1040, 1600, 1060)]
            frame_sequence(c, view("unknown", None), view("loading", None), view(scene, None))
            result = dispatch(c, parse("choose 转换".split()))
            self.assertEqual(result["verification"], "input_only")
            self.assertEqual(c.view.scene, scene)
            c.window.click.assert_called_once_with(1570, 1050, right=False)

    def test_explicit_enchantment_stops_before_continue(self):
        from aow4_agent.ocr import Line
        c = controller(view("unit_enchant", None))
        c.view.f.lines = [Line("附魔", 1540, 1040, 1600, 1060)]
        frame_sequence(c, view("unknown", None), view("unit_enchant_result", None))
        dispatch(c, parse("choose 附魔".split()))
        self.assertEqual(c.view.scene, "unit_enchant_result")
        self.assertEqual(advance(c, 1, 3, ack=True)["reason"], "unit_enchant_result")
        c.window.click.assert_called_once_with(1570, 1050, right=False)

    def test_probe_only_hovers_even_with_attack_forecast(self):
        c = controller(view("army", 1, army={"movement": 28}))
        frame_sequence(c, view("army", 1, army={"movement": 28}))
        with patch("aow4_agent.tooltip.tooltip", return_value={"kind": "attack_preview"}):
            result = dispatch(c, parse("probe 120 110 --from-width 951".split()))
        self.assertEqual(result["at"], (240, 220))
        c.window.hover.assert_called_once_with(240, 220)
        c.window.press.assert_not_called()
        c.window.click.assert_not_called()

    def test_checked_movement_refuses_ambiguous_or_changed_target(self):
        c = controller(view("army", 21, army={"movement": None}))
        with self.assertRaises(GameError) as ctx:
            c.movement(240, 220, "move")
        self.assertFalse(ctx.exception.details["order_sent"])
        self.assertFalse(c.sent)
        c.window.hover.assert_not_called()
        c.window.click.assert_not_called()
        for tip in ({"found": False}, {"kind": "attack_preview"},
                    {"kind": "movement_cost", "lines": ["city", "plain", "cost"], "terrain": "plain"}):
            c = controller(view("army", 1, army={"movement": 28}))
            frame_sequence(c, view("army", 1, army={"movement": 28}),
                           view("army", 1, army={"movement": 28}))
            with patch("aow4_agent.tooltip.tooltip", return_value=tip):
                with self.assertRaises(GameError) as ctx:
                    dispatch(c, parse("army move 240 220 --expect move".split()))
            self.assertEqual(ctx.exception.code, "target_mismatch")
            self.assertFalse(ctx.exception.details["order_sent"])
            c.window.hover.assert_called_once()
            c.window.click.assert_not_called()
        c = controller(view("army", 1, army={"movement": 28}))
        frame_sequence(c, view("army", 2, army={"movement": 28}))
        with self.assertRaisesRegex(GameError, "changed during hover"):
            c.movement(240, 220, "attack")
        c.window.click.assert_not_called()

    def test_checked_preview_recaptures_late_tooltip_without_resending(self):
        c = controller(view("army", 16, army={"movement": 40}))
        c.mark = Mock()
        c.receipt = Mock()
        frame_sequence(c, view("army", 16, army={"movement": 40}),
                       view("army", 16, army={"movement": 40}))
        tips = [{"found": False}, {"kind": "movement_cost", "terrain": "森林",
                                  "lines": ["森林", "5移动点数花费"]}]
        with patch("aow4_agent.tooltip.tooltip", side_effect=tips):
            c.movement(500, 431, "move")
        c.window.hover.assert_called_once()
        c.window.click.assert_called_once_with(500, 431, right=True)

    def test_checked_preview_still_refuses_changed_army_after_recapture(self):
        c = controller(view("army", 16, army={"movement": 40}))
        frame_sequence(c, view("army", 16, army={"movement": 40}),
                       view("army", 16, army={"movement": 12}))
        with patch("aow4_agent.tooltip.tooltip", return_value={"found": False}):
            with self.assertRaises(GameError) as ctx:
                c.movement(500, 431, "attack")
        self.assertFalse(ctx.exception.details["order_sent"])
        c.window.click.assert_not_called()

    def test_wait_does_not_claim_route_cancelled(self):
        c = controller(view("army", 8, army={"movement": 12}))
        c.view.prompt = "确认移动"
        out = dispatch(c, parse("army wait".split()))
        self.assertEqual(out["move_prompt"], "确认移动")
        self.assertIsNone(out["route_cancelled"])
        self.assertIn("combat", out["warning"])
        c.window.click.assert_not_called()

    def test_checked_attack_issues_one_right_click(self):
        c = controller(view("army", 1, army={"movement": 28}))
        c.mark = Mock()
        c.receipt = Mock()
        frame_sequence(c, view("army", 1, army={"movement": 28}))
        with patch("aow4_agent.tooltip.tooltip", return_value={"kind": "attack_preview"}):
            out = dispatch(c, parse("army move 240 220 --expect attack".split()))
        self.assertEqual(out["tooltip"]["kind"], "attack_preview")
        c.window.click.assert_called_once_with(240, 220, right=True)
        c.receipt.assert_called_once()

    def test_malformed_research_card_cannot_be_clicked(self):
        c = controller(view("research", None, [{"index": 1, "name": None, "at": [11, 12]}]))
        c.research_info = Mock(return_value={"active": False, "name": None})
        with self.assertRaisesRegex(GameError, "research card"):
            c.research("1", auto=True)
        c.window.click.assert_not_called()

    def test_opponent_phase_in_tactical(self):
        c = controller(view("tactical", None, tactical={"phase": "opponent"}))
        with self.assertRaisesRegex(GameError, "manual control"):
            dispatch(c, parse(["tactical", "end-turn"]))
        c.window.press.assert_not_called()

    def test_submission_requires_log_receipt_and_persists_pending(self):
        c = controller()
        c.mark = Mock(return_value=Cursor(None, 731))
        c.receipt = Mock(return_value={"action": "TStrategicReadyTurnAction", "id": 89})
        frame_sequence(c, view())
        r = c.end_turn(submit_only=True)
        self.assertEqual(r["status"], "submitted")
        self.assertEqual(c.session.data["pending_turn"], 5)
        self.assertEqual(c.session.data["submission"], {"id": 89, "offset": 731})
        c.window.press.assert_called_once_with("z", .08)
        self.assertGreaterEqual(c.session.write.call_count, 2)

    def test_no_duplicate_submission_even_if_next_turn_visible(self):
        for now in (5, 6):
            c = controller(view(turn=now))
            c.session.data.update(pending_turn=5)
            frame_sequence(c, view(turn=6), view(turn=6), view(turn=6))
            r = c.end_turn()
            self.assertEqual((r["from"], r["to"]), (5, 6))
            self.assertNotIn("pending_turn", c.session.data)
            c.window.press.assert_not_called()

    def test_event_appearing_just_before_input(self):
        c = controller()
        frame_sequence(c, view("event", None))
        r = c.end_turn()
        self.assertEqual(r["status"], "blocked")
        self.assertNotIn("pending_turn", c.session.data)
        self.assertFalse(c.sent)

    def test_popup_during_missing_turn_is_a_blocker(self):
        c = controller(view(turn=None))
        frame_sequence(c, view("notice", None))
        result = c.end_turn()
        self.assertEqual(result["status"], "blocked")
        c.window.press.assert_not_called()

    def test_wait_turn_never_claims_a_jump(self):
        c = controller()
        c.session.data["pending_turn"] = 5
        frame_sequence(c, view(turn=16), view(turn=16), view(turn=16))
        with self.assertRaisesRegex(GameError, "Unexpected turn"):
            c.wait_turn(5, 3)
        self.assertEqual(c.session.data["pending_turn"], 5)
        c.window.press.assert_not_called()

    def test_new_game_path_stops_at_first_event(self):
        from aow4_agent.ocr import Line
        c = controller(view("menu", None))
        expected = ["realms", "realm_setup", "factions", "faction_preview", "intro", "intro", "event"]
        screens = []
        def reach(*names, **kwargs):
            scene = expected.pop(0)
            self.assertIn(scene, names)
            screens.append(scene)
            c._view = view(scene, None)
            c._view.f.at = lambda x,y,a: [x,y]
            c._view.f.in_box = Mock(return_value=[Line("随机派系", 423, 240, 554, 281)])
            return c._view
        c.reach = Mock(side_effect=reach)
        c.choose_label = Mock(return_value=Line("test", 10, 20, 50, 70))
        r = c.new_game()
        self.assertTrue(r["ready"])
        self.assertEqual(screens[-1], "event")
        self.assertEqual(c.window.click.call_count, 5)
        self.assertEqual(c.window.press.call_count, 2)
        self.assertEqual([a.args[0] for a in c.choose_label.call_args_list], ["新游戏", "未知界域", "下一页"])
        self.assertNotIn("pending_turn", c.session.data)

    def test_uncertain_submission_is_never_repeated(self):
        c = controller()
        c.mark = Mock(return_value=Cursor(None, 13))
        c.receipt = Mock(side_effect=GameError("unconfirmed", "No receipt."))
        frame_sequence(c, view(), view())
        with self.assertRaises(GameError):
            c.end_turn(timeout=0)
        self.assertEqual(c.session.data["pending_turn"], 5)
        c.wait_turn = Mock(return_value={"status": "blocked"})
        c.end_turn(timeout=0)
        c.wait_turn.assert_called_once_with(5, 0)
        self.assertEqual(c.window.press.call_count, 1)

    def test_clear_refuses_late_receipt(self):
        c = controller()
        c.session.data.update(pending_turn=5, submission={"offset": 11})
        c.mark = Mock(return_value=Cursor(None, 25))
        frame_sequence(c, view(), view(), view())
        with patch("aow4_agent.game_log.since", return_value=[{"id": 19, "action": "TStrategicReadyTurnAction"}]):
            with self.assertRaisesRegex(GameError, "receipt"):
                c.clear_unconfirmed(5)
        self.assertEqual(c.session.data["pending_turn"], 5)
        c.window.press.assert_not_called()

    def test_clear_needs_matching_unconfirmed_precondition(self):
        for expected, info in ((None, {}), (3, {"offset": 1}), (5, {"offset": 1, "id": 50})):
            c = controller()
            c.session.data.update(pending_turn=5, submission=info)
            with self.assertRaises(GameError):
                c.clear_unconfirmed(expected)
            self.assertFalse(c.sent)

    def test_wait_times_out_without_input(self):
        c = controller()
        frame_sequence(c, view())
        with self.assertRaisesRegex(GameError, "wait-turn"):
            c.wait_turn(5, timeout=0)
        self.assertFalse(c.sent)

    def test_wait_stable_requires_same_screen_and_turn(self):
        c = controller()
        frame_sequence(c, view("battle", None), view(turn=8), view(turn=6), view(turn=6), view(turn=6))
        result = c.wait_turn(5, 10)
        self.assertEqual(c.refresh.call_count, 5)
        self.assertEqual(result["to"], 6)
        self.assertFalse(c.sent)

    def test_return_from_saves_waits_through_fade_no_second_key(self):
        c = controller(view("load", None))
        frame_sequence(c, view("unknown", None), view("unknown", None), view("menu", None))
        self.assertEqual(c.back(), {"from": "load", "changed_screen": True})
        self.assertEqual(c.view.scene, "menu")
        c.window.press.assert_called_once_with("esc", .08)

    def test_campaign_selector_requires_matching_highlight(self):
        old = {"name": "Old", "turn": 71, "index": 1, "selected": True, "at": [110, 400]}
        new = {"name": "Other", "turn": 4, "index": 2, "selected": False, "at": [110, 500]}
        slots = [{"index": 1, "name": "战略回合71", "at": [500, 500]}]
        c = controller(view("load", None, slots, campaigns=[old, new]))
        self.assertEqual(c.saves("Old")["saves"], slots)
        self.assertFalse(c.sent)
        c.park = Mock()
        frame_sequence(c, view("load", None, slots, campaigns=[old, new]))
        with self.assertRaisesRegex(GameError, "requested campaign"):
            c.load("战略回合71", True, campaign="Other")
        c.window.click.assert_called_once_with(110, 500, right=False)

    def test_repeatable_default_policy(self):
        for scene in ("unknown", "event", "contact", "notice", "tome", "battle", "battle_result",
                      "tactical", "research", "city", "game_over"):
            c = controller(view(scene, None))
            with self.subTest(scene=scene):
                result = advance(c, 12, 3)
                self.assertEqual((result["reason"], result["advanced"]), (scene, 0))
                self.assertFalse(c.sent)

    def test_policy_handles_event_and_combat_only_if_enabled(self):
        c = controller(view("event", None, [{"index": 1, "name": "A"}]))
        def event(sel):
            c._view = view("battle", None)
            return {"selected": {"name": "A"}}
        def combat(decision):
            c._view = view("battle_result" if decision == "auto" else "map")
            return {"button": decision}
        c.event = Mock(side_effect=event)
        c.combat = Mock(side_effect=combat)
        c.end_turn = Mock(side_effect=[{"advanced": True}, {"advanced": True}])
        with patch("aow4_agent.play.research_badge", return_value=True):
            result = advance(c, 2, 90, event=1, auto_combat=True)
        self.assertEqual((result["reason"], result["advanced"]), ("target", 2))
        c.event.assert_called_once_with("1")
        c.combat.assert_has_calls([call("auto"), call("accept")])
        self.assertEqual(c.end_turn.call_count, 2)

    def test_policy_has_finite_decision_budget(self):
        c = controller(view("event", None, [{"index": 1, "name": "Same"}]))
        c.event = Mock(return_value={"selected": {"name": "Same"}})
        result = advance(c, 1, 5, event=1)
        self.assertEqual(result["reason"], "action_limit")
        self.assertEqual(c.event.call_count, 16)


class BatchTest(unittest.TestCase):
    def setUp(self):
        delay = patch("aow4_agent.control.time.sleep")
        delay.start()
        self.addCleanup(delay.stop)

    def test_plan_rejects_unsafe_or_invalid_steps_before_input(self):
        for step in ("", "key n", "load 1 --discard", "save", "open load", "open save",
                     "batch --step observe", "end-turn", "advance --turns 2", "close", "back",
                     "army move 1", "observe --image test.png", "observe --shot", "city open --he",
                     "observe --help", "army next --version", 'find "unclosed', "click 2 3"):
            with self.subTest(step=step), self.assertRaises(GameError) as problem:
                parse(["batch", "--step", "overview", "--step", step])
            self.assertEqual(problem.exception.code, "usage")
            self.assertEqual(problem.exception.details["step"], 2)
        with self.assertRaises(GameError):
            parse(["batch"] + ["--step", "observe"]*13)
        self.assertEqual(len(parse(["batch"] + ["--step", "observe"]*12).plan), 12)

    def test_quoted_argument_and_nested_speed(self):
        args = parse(["batch", "--step", 'find "capital city"', "--step", "brief", "--normal-speed"])
        self.assertEqual(args.plan[0].label, "capital city")
        self.assertTrue(args.plan[1].normal_speed)

    def test_bad_late_coordinate_aborts_entire_batch(self):
        c = controller()
        c.overview = Mock()
        with self.assertRaises(GameError) as exc:
            dispatch(c, parse(["batch", "--step", "overview", "--step", "probe 951 10 --from-width 951"]))
        self.assertEqual(exc.exception.code, "out_of_bounds")
        self.assertEqual(exc.exception.details["step"], 2)
        self.assertEqual(exc.exception.details["completed"], [])
        c.overview.assert_not_called()
        self.assertFalse(c.sent)

    def test_guard_failure_before_late_step_never_repeats_an_order(self):
        c = controller()
        c.research_info = Mock(return_value={"active": False})
        args = parse(["batch", "--step", "research", "--step", "overview --if-turn 6"])
        with self.assertRaises(GameError) as exc:
            dispatch(c, args)
        self.assertEqual(exc.exception.code, "wrong_turn")
        self.assertEqual(exc.exception.details["step"], 2)
        self.assertEqual(exc.exception.details["completed"][0]["result"], {"research": {"active": False}})
        c.research_info.assert_called_once()
        self.assertFalse(c.fast_panels)

    def test_decision_requires_explicit_screen(self):
        c = controller(view("event", None))
        c.event = Mock(return_value={"selected": "one"})
        with self.assertRaises(GameError) as exc:
            dispatch(c, parse(["batch", "--step", "event 1"]))
        self.assertEqual(exc.exception.code, "interrupted")
        c.event.assert_not_called()
        row = dispatch(c, parse(["batch", "--step", "event 1 --if-screen event"]))["steps"][0]
        self.assertEqual(row["result"]["selected"], "one")
        c.event.assert_called_once_with("1")

    def test_pending_turn_stops_all_panel_queries(self):
        for argv in (["batch", "--step", "research"], ["brief"]):
            c = controller()
            c.session.data["pending_turn"] = 5
            with self.assertRaises(GameError) as exc:
                dispatch(c, parse(argv))
            self.assertEqual(exc.exception.code, "pending_turn")
            self.assertFalse(c.sent)

    def test_brief_checks_turn_and_restores_speed(self):
        c = controller()
        c.view.hud = {"knowledge": 60}
        c.research_info = Mock(return_value={"active": True, "progress": [32, 150]})
        def overview():
            self.assertTrue(c.fast_panels)
            return {"cities": [1], "armies": [2]}
        c.overview = overview
        result = dispatch(c, parse(["brief"]))
        self.assertEqual(result["research"]["progress"], [32, 150])
        self.assertEqual(result["resources"]["knowledge"], 60)
        self.assertEqual(result["turn"], 5)
        self.assertEqual(result["armies"], [2])
        self.assertFalse(c.fast_panels)
        def different_turn():
            c._view = view(turn=6)
            return {}
        c.overview = different_turn
        with self.assertRaises(GameError) as exc:
            dispatch(c, parse(["brief"]))
        self.assertEqual(exc.exception.code, "wrong_turn")
        self.assertFalse(c.fast_panels)

    def test_delayed_turn_read_never_repeats_back(self):
        c = controller()
        def panel(_):
            c._view = view("empire", None)
            return {"opened": "empire"}
        c.open_panel = panel
        frame_sequence(c, view(turn=None), view(turn=5))
        result = dispatch(c, parse(["batch", "--step", "open empire", "--step", "back --if-screen empire"]))
        self.assertEqual(result["steps"][-1]["turn"], 5)
        c.window.press.assert_called_once()

    def test_observe_keeps_intermediate_result(self):
        c = controller()
        c.describe = Mock(return_value={"screen": "map", "resources": {"knowledge": 18}})
        c.overview = Mock(return_value={"cities": [1]})
        rows = dispatch(c, parse(["batch", "--step", "state", "--step", "overview"]))["steps"]
        self.assertEqual(rows[0]["result"]["state"]["resources"]["knowledge"], 18)
        self.assertEqual(rows[1]["result"]["cities"], [1])

    def test_failed_back_stops_without_retry(self):
        c = controller(view("empire", None))
        c.back = Mock(return_value={"changed_screen": False})
        with self.assertRaises(GameError) as exc:
            dispatch(c, parse(["batch", "--step", "back --if-screen empire", "--step", "overview"]))
        self.assertEqual(exc.exception.code, "unchanged_screen")
        c.back.assert_called_once()


if __name__ == "__main__":
    unittest.main()
