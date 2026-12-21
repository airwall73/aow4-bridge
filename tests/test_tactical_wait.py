"""Synthetic, read-only observations. No real process, window or clock."""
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


def scene(phase, number=6, kind="tactical"):
    return SimpleNamespace(scene=kind, f=phase, round_label=number)


class WaitTests(unittest.TestCase):
    def run_wait(self, *states, options=()):
        it = iter(states)
        c = SimpleNamespace(view=next(it))
        c.refresh = Mock(side_effect=lambda: setattr(c, "view", next(it)))
        tick = [100.]

        def elapse(seconds):
            tick[0] += seconds

        with (patch("aow4_agent.tactical.time.sleep", side_effect=elapse),
              patch("aow4_agent.tactical.time.monotonic", side_effect=lambda: tick[0]),
              patch("aow4_agent.tactical._phase", side_effect=lambda t: (t, t))):
            result = dispatch(c, parse(["tactical", "wait", *options]))
        self.assertFalse(result["input_sent"])
        self.assertEqual(result["samples"], 1+c.refresh.call_count)
        self.assertEqual(c.refresh.call_count, len(states)-1)
        return result["reason"]

    def test_confirms_new_round_and_ignores_an_old_manual_display(self):
        self.assertEqual(self.run_wait(
            scene("manual", 5), scene("opponent"), scene("manual"), scene("opponent"),
            scene("manual"), scene("manual"), options=["--after-round", "5"]), "manual")
        self.assertEqual(self.run_wait(
            scene("manual", 6), scene("manual", 7), scene("manual", 7)), "manual")

    def test_no_keypress_or_click_on_any_decision_or_result(self):
        for stop in ("tactical_confirm", "tactical_rout", "tactical_retreat", "tactical_spells",
                     "tactical_targeting", "unknown", "battle_result", "map"):
            with self.subTest(stop=stop):
                self.assertEqual(self.run_wait(scene("auto"), scene("decision", kind=stop)), stop)
                self.assertEqual(self.run_wait(scene("decision", kind=stop)), stop)

    def test_returns_instead_of_guessing(self):
        self.assertEqual(self.run_wait(scene("unknown")), "unknown_phase")
        self.assertEqual(self.run_wait(scene("manual", None)), "round_unverified")
        self.assertEqual(self.run_wait(scene("opponent"), scene("opponent"),
                                       options=["--timeout", "1"]), "timeout")

    def test_bounded_and_standalone(self):
        for words in (["tactical", "wait", "--timeout", "61"],
                      ["tactical", "wait", "--timeout", "0"],
                      ["tactical", "wait", "--after-round", "0"],
                      ["batch", "--step", "tactical wait", "--step", "tactical next"]):
            with self.assertRaises(GameError):
                parse(words)


if __name__ == "__main__":
    unittest.main()
