"""Exercise tactical receipt handling without accessing game files or a window."""
from pathlib import Path
from types import SimpleNamespace
import sys
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from aow4_agent import GameError
from aow4_agent.arguments import parse
from aow4_agent.commands import dispatch
from aow4_agent.control import Controller


UNIT = {"name": "雇工", "ap": 3, "hp": [55, 55]}
PATH = {"id": 68, "action": "TUnitPathMoveAction"}


def controller():
    c = Controller(SimpleNamespace(data={"id": "test"}, write=Mock()), Mock(size=(1902, 1233)))
    c._view = SimpleNamespace(scene="tactical", tactical={"phase": "manual"}, f=None)
    c.refresh = Mock(return_value=c._view)
    c.mark = Mock(return_value=object())
    return c


def send(c, seen, mode="attack"):
    # All coordinates and commands are fixed test fixtures, independent of logs.
    def wait(cursor, names, timeout, player):
        assert cursor is c.mark.return_value and player == 0 and timeout == 6
        return next((row for row in seen if row["action"] in names), None)
    with (patch("aow4_agent.control.time.sleep"),
          patch("aow4_agent.tactical.unit", return_value=UNIT),
          patch("aow4_agent.control.game_log.wait_action", side_effect=wait),
          patch("aow4_agent.control.game_log.since", return_value=seen)):
        return dispatch(c, parse(["tactical", mode, "300", "450"]))


class TacticalReceiptTests(unittest.TestCase):
    def test_attack_with_path_only_stays_unconfirmed(self):
        c = controller()
        with self.assertRaises(GameError) as caught:
            send(c, [PATH])
        err = caught.exception
        self.assertEqual(err.code, "unconfirmed")
        self.assertEqual(err.details["verification"], "movement_only")
        self.assertEqual(err.details["movement_receipts"], [PATH])
        self.assertEqual(err.details["seen"], [PATH])
        self.assertEqual(err.details["before"], UNIT)
        self.assertEqual(err.details["target"], (300, 450))
        self.assertIs(err.details["retry_safe"], False)
        self.assertIs(err.details["attack_confirmed"], False)
        self.assertIsNone(err.details["damage"])
        self.assertEqual(c.receipts, [])
        c.window.click.assert_called_once_with(300, 450, right=True)

    def test_matching_late_receipt_wins(self):
        for name in ("TUnitAttackAction", "TUnitUseAbilityAction", "TUnitAbilityAction"):
            c = controller()
            attack = {"id": 69, "action": name}
            self.assertEqual(send(c, [PATH, attack])["verification"], "game_action")
            self.assertEqual(c.receipts, [attack])
            c.window.click.assert_called_once_with(300, 450, right=True)

    def test_absent_or_mixed_evidence_is_not_movement_only(self):
        for seen in ([], [PATH, {"id": 69, "action": "TUnitEnterDefenseModeAction"}]):
            with self.assertRaises(GameError) as caught:
                send(controller(), seen)
            self.assertEqual(caught.exception.code, "unconfirmed")
            self.assertNotIn("movement_receipts", caught.exception.details)

    def test_move_still_accepts_path(self):
        c = controller()
        self.assertEqual(send(c, [PATH], mode="move")["verification"], "game_action")
        self.assertEqual(c.receipts, [PATH])
