"""Never read a desktop or dispatch a real order. Keep the batch contract."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from aow4_agent import GameError
from aow4_agent.batch import run


def step(command, screen=None):
    return SimpleNamespace(command=command, if_screen=screen, if_turn=None, guard=None)


class Panel:
    def __init__(self, scene):
        self.scene, self.turn, self.f = scene, None, object()
        self.army = {"movement": 24}
        self.city = {"name": "城", "queues": []}
        self.tactical = {"phase": "manual", "round": 2}
        self.choices_read = 0

    @property
    def choices(self):
        self.choices_read += 1
        return [{"index": 1}] if self.scene in {"construction", "recruitment", "armies"} else []

    def describe(self):
        raise AssertionError("Intermediate rows must not read unused resources, prompt or text.")


def controller(scene):
    return SimpleNamespace(view=Panel(scene), session=SimpleNamespace(data={}), fast_panels=False,
                           receipts=[], check=Mock(), describe=Mock(side_effect=AssertionError))


class BatchReadTests(unittest.TestCase):
    def test_intermediate_fields_and_receipts(self):
        for scene, cmd, field in (("tactical", "tactical", "tactical"),
                                  ("city", "city", "city"),
                                  ("construction", "city", "city"),
                                  ("recruitment", "city", "city"),
                                  ("army", "army", "army")):
            with self.subTest(scene=scene):
                c = controller(scene)
                def record(c, action):
                    c.receipts.append({"id": 44})
                    return {"verification": "test_only"}
                dispatch = Mock(side_effect=record)
                rows = run(c, [step(cmd, scene)], dispatch)["steps"]
                dispatch.assert_called_once()
                c.check.assert_called_once_with(None, None, scene)
                self.assertFalse(c.fast_panels)
                self.assertEqual(len(rows), 1)
                self.assertEqual(rows[0][field], getattr(c.view, field))
                self.assertEqual(rows[0]["receipts"], [{"id": 44}])
                self.assertEqual(rows[0]["result"], {"verification": "test_only"})
                self.assertEqual(rows[0].get("choices", []), c.view.choices)
                self.assertIn("elapsed_ms", rows[0])

    def test_read_steps_without_choice_lists_skip_the_scan(self):
        for cmd in ("probe", "inspect", "find"):
            c = controller("armies")
            row = run(c, [step(cmd)], Mock(return_value={}))["steps"][0]
            self.assertNotIn("choices", row)
            self.assertEqual(c.view.choices_read, 0)
        c = controller("armies")
        row = run(c, [step("armies")], Mock(return_value={}))["steps"][0]
        self.assertEqual(row["choices"], [{"index": 1}])

    def test_battle_and_result_use_the_same_decoder(self):
        for scene in ("battle", "battle_result"):
            c = controller(scene)
            data = {"sample": scene}
            with patch("aow4_agent.battle.battle_details", return_value=data) as decoder:
                row = run(c, [step("find")], Mock(return_value={}))["steps"][0]
            decoder.assert_called_once_with(c.view.f, scene == "battle_result")
            self.assertEqual(row["battle"], data)

    def test_explicit_state_preserves_full_fields_and_uses_existing_detail(self):
        for cmd in ("state", "observe", "actions"):
            c = controller("battle_result")
            c.describe = Mock(return_value={"battle": {"losses": 2}, "guard": "old",
                                            "resources": {"gold": 77}, "text": ["ok"]})
            with patch("aow4_agent.battle.battle_details", side_effect=AssertionError):
                row = run(c, [step(cmd)], Mock(return_value={}))["steps"][0]
            c.describe.assert_called_once()
            self.assertEqual(row["result"]["state"],
                             {"battle": row["battle"], "resources": {"gold": 77}, "text": ["ok"]})

    def test_error_keeps_trace_and_stops_unconfirmed_sequence(self):
        c = controller("tactical")
        def first(c, action):
            c.view = Panel("tactical_retreat")
            return {"verification": "test_only"}
        dispatch = Mock(side_effect=first)
        with self.assertRaises(GameError) as caught:
            run(c, [step("tactical", "tactical"), step("tactical", "tactical")], dispatch)
        self.assertEqual(caught.exception.code, "interrupted")
        self.assertEqual(caught.exception.details["step"], 2)
        self.assertEqual(caught.exception.details["completed"][0]["screen"], "tactical_retreat")
        dispatch.assert_called_once()
        self.assertFalse(c.fast_panels)
