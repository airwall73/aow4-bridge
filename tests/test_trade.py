"""Trade route orders use simulated frames, no game or user state."""
from pathlib import Path
from types import SimpleNamespace as NS
import sys
import unittest
from unittest.mock import Mock, call, patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from aow4_agent import GameError
from aow4_agent.arguments import parse
from aow4_agent.commands import dispatch
from aow4_agent.control import Controller
from aow4_agent.ocr import Frame, Line
from aow4_agent.trade import _capacity, _confirm_boxes, _destination, routes


def screen(scene="trade_routes", name="芬斯特丹", unit="生产口粮", selected=False, used=0,
           capacity=1, complete=True, draft=103, turns=5, dimmed=False, turn=33):
    img = Image.new("RGB", (1902, 1233))
    for x in (445, 455, 465):
        img.putpixel((x, 430), (104, 153, 144))
    info = {"used": used, "capacity": capacity, "complete": complete,
            "selected": "前航镇" if selected else None,
            "confirm": {"draft": draft, "turns": turns, "at": [714, 1178]} if selected else None}
    rows = [{"name": "前航镇", "category": "自由城邦", "turns": turns, "draft": draft,
             "dimmed": dimmed, "selected": selected, "enabled": dimmed is False and bool(draft and turns),
             "at": [570, 416]}]
    return NS(scene=scene, turn=turn, city={"name": name, "unit": unit},
              f=Frame(img, lambda *a: []), trade=(info, rows))


def controller(first, *views):
    c = Controller(NS(data={"id": "test"}, write=Mock()), Mock())
    c._view = first
    pending = iter(views)

    def refresh():
        c._view = next(pending)
        return c._view
    c.refresh = Mock(side_effect=refresh)
    c.mark = Mock(return_value=object())
    c.receipt = Mock()
    return c


class TradeTests(unittest.TestCase):
    def setUp(self):
        delay = patch("aow4_agent.control.time.sleep")
        delay.start()
        self.addCleanup(delay.stop)
        self.args = parse(["city", "route", "前航镇", "--city", "芬斯特丹"])

    def test_source_is_required_for_an_order(self):
        with self.assertRaises(GameError):
            parse(["city", "route", "前航镇"])
        c = controller(screen())
        with self.assertRaises(GameError):
            routes(c, None, "前航镇")
        c.window.click.assert_not_called()

    def test_read_only_preserves_active_recruitment(self):
        c = controller(screen("city", unit="银弹射手"), screen(unit="银弹射手"))
        result = dispatch(c, parse(["city", "routes"]))
        self.assertFalse(result["recruitment_idle"])
        c.window.click.assert_called_once_with(460, 430, right=False)
        c.mark.assert_not_called()

    def test_verify_selection_and_two_quotes_before_one_order(self):
        c = controller(screen("city"), screen(), screen(selected=True), screen(selected=True),
                       screen(used=1, unit="贸易路线"), screen("city", unit="贸易路线"))
        with patch("aow4_agent.vision.red_close", return_value=True):
            result = dispatch(c, self.args)
        self.assertTrue(result["queue_confirmed"])
        self.assertEqual(result["queued"]["name"], "前航镇")
        c.mark.assert_called_once()
        c.receipt.assert_called_once_with(c.mark.return_value, {"TCityBuildSupplyRouteAction"})
        self.assertEqual(c.window.click.call_args_list,
                         [call(460, 430, right=False), call(570, 416, right=False),
                          call(714, 1178, right=False), call(944, 122, right=False)])

    def test_matching_existing_selection_is_not_toggled(self):
        c = controller(screen(selected=True), screen(selected=True), screen("city", unit="贸易路线"))
        dispatch(c, self.args)
        c.window.click.assert_called_once_with(714, 1178, right=False)

    def test_no_input_when_source_queue_capacity_or_name_fails(self):
        for first in (screen("governance"), screen("city", name=None), screen(name="莫奈港"),
                      screen("city", unit="银弹射手"), screen(unit="贸易路线"), screen(unit=None),
                      screen(complete=False), screen(used=1), screen(capacity=None), screen(used=None),
                      screen(dimmed=True), screen(dimmed=None), screen(draft=None), screen(turns=None),
                      screen(turn=None)):
            c = controller(first)
            with self.assertRaises(GameError):
                dispatch(c, self.args)
            c.window.click.assert_not_called()
            c.mark.assert_not_called()

    def test_same_name_in_two_categories_even_if_one_is_dimmed(self):
        v = screen()
        v.trade[1].append(dict(v.trade[1][0], category="哨站", dimmed=True, enabled=False))
        for target, code in (("前航镇", "ambiguous"), ("前航", "not_found"), ("1", "not_found")):
            c = controller(v)
            with self.assertRaises(GameError) as caught:
                routes(c, "芬斯特丹", target)
            self.assertEqual(caught.exception.code, code)
            c.window.click.assert_not_called()

    def test_quote_change_after_selection_blocks_confirmation(self):
        missing = screen(selected=True)
        missing.trade[0]["confirm"] = None
        mismatch = screen(selected=True)
        mismatch.trade[0]["confirm"]["draft"] = 70
        for changed in (screen(), screen(selected=True, draft=109), screen(selected=True, turns=4),
                        screen(selected=True, turn=34), screen(selected=True, name="莫奈港"),
                        screen(selected=True, unit="银弹射手"), screen(selected=True, used=1),
                        screen("event"), missing, mismatch):
            c = controller(screen(), screen(selected=True), changed)
            with self.assertRaises(GameError):
                dispatch(c, self.args)
            c.mark.assert_not_called()
            c.window.click.assert_called_once_with(570, 416, right=False)

    def test_receipt_or_queue_failure_never_retries_or_closes(self):
        for after in (None, screen(), screen(used=1), screen(unit="贸易路线"),
                      screen("city", unit="银弹射手"), screen("city", name="莫奈港", unit="贸易路线")):
            c = controller(screen(selected=True), screen(selected=True), after)
            if after is None:
                c.receipt.side_effect = GameError("unconfirmed", "missing")
            with self.assertRaises(GameError):
                dispatch(c, self.args)
            c.window.click.assert_called_once_with(714, 1178, right=False)

    def test_capacity_rejects_conflicts_and_trailing_icon(self):
        for values, expected in ((["0/1", "0/1"], (0, 1)), (["1/1", "1/1"], (1, 1)),
                                (["0/1", "1/1"], (None, None)), (["0/10"]*4, (None, None))):
            f = screen().f
            f.reader = Mock(side_effect=[[Line(label*5, 5, 8, 255, 29)] for label in values])
            self.assertEqual(_capacity(f), expected)

    def test_capacity_contrast_retry_needs_all_glyphs_and_concordant_reads(self):
        for masked, values, expected in (
                (False, ["", "", "", "", "1/1", "1/1"], (1, 1)),
                (False, ["0/1", "", "", "", "1/1", "1/1"], (None, None)),
                (False, ["", "", "", "", "1/1", "1/2"], (None, None)),
                (True, ["", "", "", ""], (None, None))):
            f = screen().f
            draw = ImageDraw.Draw(f.image)
            draw.rectangle((750, 251, 755, 262), fill="white")
            if not masked:
                draw.line((766, 249, 763, 264), fill="white")
            draw.rectangle((774, 251, 778, 262), fill="white")
            f.reader = Mock(side_effect=[[Line(v*5, 0, 0, 200, 22)] if v else [] for v in values])
            self.assertEqual(_capacity(f), expected)
            self.assertEqual(f.reader.call_count, len(values))

    def test_missing_button_or_unreliable_name(self):
        self.assertIsNone(_confirm_boxes(screen().f))
        name = Line("船队港", 545, 325, 600, 343)
        alternate = Line("莫奈港", 545, 325, 600, 343)
        self.assertIsNone(_destination([[name], [alternate]], 313))
        self.assertIsNone(_destination([[name], [name]], 395))
        self.assertEqual(_destination([[name], [name]], 313), "船队港")
