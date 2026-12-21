import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from aow4_agent import GameError
from aow4_agent.arguments import parse
from aow4_agent.battle import _allow_spells
from aow4_agent.commands import dispatch
from aow4_agent.control import Controller
from aow4_agent.ocr import Frame, Line


def preview(setting, scene="battle", **fields):
    data = dict(stage="preview", allow_spells=setting, left="A", right="B",
                left_power=1137, right_power=285, left_units=9, right_units=3,
                buttons=[{"text": "自动战斗"}, {"text": "手动战斗"}])
    data.update(fields)
    return SimpleNamespace(scene=scene, f=Frame(Image.new("RGB", (1902, 1233))),
                           describe=lambda: {"battle": data})


def controller(first, *views):
    c = Controller(SimpleNamespace(data={"id": "test"}, write=Mock()), Mock())
    c._view = first
    remaining = iter(views)

    def refresh():
        c._view = next(remaining)
        return c._view
    c.refresh = Mock(side_effect=refresh)
    return c


class CombatSpellTests(unittest.TestCase):
    def test_dim_star_requires_shape_colour_and_label(self):
        img = Image.new("RGB", (1902, 1233))
        draw = ImageDraw.Draw(img)
        star = (38, 58, 85)
        label = Line("允许AI在自动战斗中使用法术", 880, 1022, 1122, 1044)
        frame = Frame(img, lambda *args: [label])
        self.assertIsNone(_allow_spells(frame))
        draw.line((851, 1034, 871, 1034), fill=star, width=3)
        self.assertIsNone(_allow_spells(frame))
        draw.line((861, 1024, 861, 1044), fill=star, width=3)
        draw.rectangle((859, 1032, 863, 1036), fill=star)
        self.assertIs(_allow_spells(frame), False)
        self.assertIsNone(_allow_spells(Frame(img, lambda *args: [])))
        draw.point((859, 1036), fill=(10, 251, 251))
        self.assertIsNone(_allow_spells(frame))
        draw.rectangle((847, 1020, 875, 1048), fill=star)
        self.assertIsNone(_allow_spells(frame))

    def test_syntax_and_existing_decisions(self):
        for name in ("auto", "manual", "retreat", "accept"):
            self.assertEqual(parse(["combat", name]).decision, name)
        for args in ("combat spells", "combat spells toggle", "combat auto on"):
            with self.assertRaises(GameError):
                parse(args.split())

    def test_same_setting_sends_nothing(self):
        for setting, option in [(True, "on"), (False, "off")]:
            c = controller(preview(setting))
            result = dispatch(c, parse(["combat", "spells", option]))
            self.assertFalse(result["changed"])
            self.assertIs(result["allow_spells"], setting)
            self.assertFalse(c.sent)
            c.refresh.assert_not_called()
            c.window.click.assert_not_called()

    @patch("aow4_agent.control.time.sleep")
    def test_each_direction_one_input(self, _):
        for setting, option in [(True, "on"), (False, "off")]:
            c = controller(preview(not setting), preview(not setting), preview(setting))
            result = dispatch(c, parse(["combat", "spells", option]))
            self.assertTrue(result["changed"])
            self.assertIs(result["allow_spells"], setting)
            c.window.click.assert_called_once_with(862, 1032, right=False)
            self.assertEqual(c.session.data["revision"], 1)

    def test_unknown_unsteady_or_non_preview_cannot_click(self):
        for altered in (preview(False, "battle_result"), preview(False, stage="result"),
                        preview(True), preview(None), preview(0), preview(False, left=""),
                        preview(False, right="C"), preview(False, left_power=None),
                        preview(False, right_power=220), preview(False, right_units=4),
                        preview(False, left_units=19), preview(False, buttons=[])):
            c = controller(preview(False), altered)
            with self.assertRaises(GameError):
                c.combat_spells(True)
            c.window.click.assert_not_called()

    @patch("aow4_agent.control.time.sleep")
    def test_never_repeat_even_if_verification_fails(self, _):
        for after in (preview(True), preview(None), preview(False, right_power=300),
                      preview(False, "battle_result")):
            c = controller(preview(True), preview(True), after)
            with self.assertRaises(GameError):
                c.combat_spells(False)
            c.window.click.assert_called_once_with(862, 1032, right=False)
