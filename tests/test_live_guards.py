"""Offline coverage for probes, story indices and result title noise."""
from pathlib import Path
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import MagicMock, patch
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]
from PIL import Image
from aow4_agent import GameError
from aow4_agent.commands import dispatch, raw
from aow4_agent.ocr import Frame, Line
from aow4_agent.battle import battle_details


class LiveGuardsTest(TestCase):
    def test_choose_number_in_event_cannot_send_a_click(self):
        c = MagicMock()
        c.view.scene = "event"
        with self.assertRaises(GameError) as exc:
            raw(c, SimpleNamespace(command="choose", label=" 1 "))
        self.assertEqual(exc.exception.code, "use_event")
        self.assertEqual(exc.exception.details["hint"], "event 1")
        self.assertIs(exc.exception.details["order_sent"], False)
        c.click.assert_not_called()
        c.choose_label.assert_not_called()

    @patch("aow4_agent.tooltip.tooltip", return_value={"found": True})
    def test_clear_pinned_tooltips_only_on_fixed_panels(self, tip):
        for scene in ("hero_skills", "empire", "spells", "army"):
            with self.subTest(scene=scene):
                c = MagicMock()
                c.window.size = 1902, 1233
                c.view.scene = scene
                c.fast_panels = True
                result = dispatch(c, SimpleNamespace(command="probe", x=40, y=10, from_width=951))
                self.assertEqual(result["verification"], "hover_only")
                order = [row[0] for row in c.method_calls]
                self.assertEqual(order, ["hover"] if scene == "army" else ["park", "hover"])
                c.hover.assert_called_once_with((80, 20), .76)

    def test_noise_at_title_edges_is_ignored_but_conflicting_words_are_not(self):
        for text, outcome in (("、；胜利", "victory"), ("失败；", "defeat"), ("胜利失败", None)):
            def reader(image, area, zoom):
                if area == (819, 864, 1085, 974):
                    return [Line(text, 900, 913, 998, 955)]
                return []
            f = Frame(Image.new("RGB", (1902, 1233)), reader)
            result = battle_details(f, True)
            self.assertEqual(result["outcome"], outcome)
            if outcome == "victory":
                self.assertEqual(result["caption"], "胜利")
