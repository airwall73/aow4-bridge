"""Synthetic HUD, pairing and safety checks. No game client, window or OCR dependency."""
from pathlib import Path
from io import BytesIO
from types import SimpleNamespace
import json
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "examples"), str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image
import tactical_recheck as tr


class Word:
    def __init__(self, text, x, y, width=42, height=16):
        self.text, self.x, self.y = text, x, y
        self.left, self.top = x - width // 2, y - height // 2
        self.right, self.bottom = self.left + width, self.top + height


class Frame:
    def __init__(self, steps, native=None):
        self.image = Image.new("RGB", tr.LAYOUT)
        self.steps = iter(steps)
        self.native = native or []
        self.reads = 0

    def reader(self, img, area, zoom):
        self.reads += 1
        return next(self.steps, [])

    def crop(self, *args, **kwargs):
        return list(self.native)


def number(text="回合6", dx=0, width=42):
    return [Word(text, 1722 - tr.COUNTER[0] + dx, 1158 - tr.COUNTER[1], width)]


def phase(texts):
    steps = []
    for ((x, y, _, _), _), text in zip(tr.BUTTON_PASSES, texts):
        steps.append([Word(text, 1722 - x, 858 - y, 102)] if text else [])
    return Frame(steps)


POINT = [960, 535]


def pair(skill="银弹射击", damage="41", x=1035, y=335, dy=30):
    return [Word(skill, x, y, 60), Word(damage, x + 27, y + dy, 34)]


def merge(*rows):
    return tr.combine([(z, r) for z, r in zip((2, 3.5, 2.5, 1.47), rows)], POINT, "银弹射击")


class RoundTests(unittest.TestCase):
    def test_two_centered_numbers(self):
        self.assertEqual(tr.round_retry(Frame([number(), number()]))["value"], 6)

    def test_two_digits(self):
        a = number("回合18", width=52)
        self.assertEqual(tr.round_retry(Frame([a, a]))["value"], 18)

    def test_conflicting_earlier_number(self):
        f = Frame([number(), number()], [Word("回口8", 1722, 1158)])
        self.assertEqual(tr.round_retry(f)["reason"], "conflict")

    def test_different_native_numbers(self):
        f = Frame([number(), number()], [Word("回合6", 1722, 1158), Word("回合8", 1722, 1158)])
        self.assertEqual(tr.round_retry(f)["reason"], "native_conflict")
        self.assertEqual(f.reads, 0)

    def test_conflict_late(self):
        f = Frame([number(), number(), [], [], number("回合8")])
        self.assertIsNone(tr.round_retry(f)["value"])

    def test_same_magnification(self):
        f = Frame([[], [], number(), number()])
        self.assertIsNone(tr.round_retry(f)["value"])

    def test_reject_one_vote(self):
        for result in [number("回口6"), number("回凵6"), number(dx=7),
                       number(width=52), number("回合18", width=42), []]:
            with self.subTest(result=result):
                self.assertIsNone(tr.round_retry(Frame([number(), result]))["value"])

    def test_size(self):
        f = Frame([])
        f.image = Image.new("RGB", (1280, 720))
        with self.assertRaises(ValueError):
            tr.round_retry(f)


class ManualTests(unittest.TestCase):
    def test_button(self):
        f = phase(["下一单位", "下一单位", None, "一单位"])
        self.assertEqual(tr.phase_retry(f, "unknown", "一单位")["value"], "下一单位")

    def test_fragment(self):
        f = phase(["一单位", None, "下一单位", "下一位"])
        self.assertIsNone(tr.phase_retry(f, "unknown", "")["value"])

    def test_do_not_override(self):
        for state, prompt in [("opponent", ""), ("auto", ""), ("unknown", "正在攻城"),
                              ("unknown", "不是你的回合"), ("unknown", "撤退"), ("decision", "")]:
            f = phase(["下一单位"] * 4)
            with self.subTest(state=state, prompt=prompt):
                self.assertIsNone(tr.phase_retry(f, state, prompt)["value"])
                self.assertEqual(f.reads, 0)

    def test_warning_overrules_two_labels(self):
        f = phase(["下一单位", "下一单位", "下一单位", "结束回合"])
        self.assertIsNone(tr.phase_retry(f, "unknown", "")["value"])

    def test_duplicate_lines_in_button(self):
        f = Frame([[Word("下一单位", 70, 23, 100), Word("下一单位", 70, 23, 100)]])
        self.assertIsNone(tr.phase_retry(f, "unknown", "")["value"])


class TargetTests(unittest.TestCase):
    def test_independent_zooms(self):
        self.assertEqual(merge(pair(), pair(damage="41声0"))["status"], "paired_text")
        duplicate = tr.combine([(2, pair()), (2, pair())], POINT, "银弹射击")
        self.assertEqual(duplicate["status"], "no_aim")

    def test_warning_veto(self):
        for term in ("超出射程", "无法触及", "撤退", "离开战场", "敌人正在逃离战场",
                     "这个操作会受到攻击", "控制区", "攻击自己", "反击", "100/130", "己方"):
            with self.subTest(term=term):
                result = merge(pair(), pair(), [Word(term, 1120, 400)])
                self.assertTrue(result["vetoes"])
                self.assertFalse(result["hits"])

    def test_skill_button_description(self):
        tooltip = pair() + [Word("64", 1275, 335)]
        self.assertEqual(merge(tooltip, pair())["status"], "skill_description")

    def test_wrong_weapon(self):
        self.assertEqual(merge(pair(), pair(), pair(skill="火绳枪射击"))["status"], "wrong_weapon")

    def test_damage_and_title_geometry(self):
        for false in [pair(damage="0"), pair(damage="80％"), pair(x=970), pair(y=552), pair(dy=10),
                      pair(dy=48), pair(skill="银弹射"), pair(skill="火枪"), pair()[:1]]:
            with self.subTest(false=false):
                self.assertNotEqual(merge(pair(), false)["status"], "paired_text")

    def test_lost_or_conflicting_title(self):
        self.assertEqual(merge(pair(), pair(y=300))["status"], "conflicting_aim")
        self.assertEqual(merge(pair(), pair(x=1075))["status"], "conflicting_aim")
        self.assertEqual(merge(pair(), [], [], [])["status"], "no_aim")

    def test_edges(self):
        for p in [[True, 301], [1700, 900], [105, 150], [1150, 1020], [0, 0]]:
            with self.subTest(p=p), self.assertRaises(ValueError):
                list(tr.windows(p))
        for box, zoom in tr.windows([1790, 145]):
            self.assertTrue(0 <= box[0] < box[2] <= 1902 and 0 <= box[1] < box[3] <= 1233)
            self.assertGreater(zoom, 0)


class FileTests(unittest.TestCase):
    def test_explicit_only(self):
        for path in ["//server/example.png", "file:///example.png", "https://example.invalid/a.png"]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                tr.local_file(path, ".png")

    def test_count_or_names(self):
        for obs in [[], [(f"{n}.png", "a.json") for n in range(5)],
                    [("a/A.png", "a.json"), ("b/a.png", "b.json")]]:
            with self.subTest(observations=obs), self.assertRaises(ValueError):
                tr.report(obs)

    def test_parameters(self):
        for p, skill in [(None, "银弹射击"), (POINT, None), (POINT, "冲锋")]:
            with self.subTest(p=p, skill=skill), self.assertRaises(ValueError):
                tr.report([("x.png", "x.json")], p, skill)

    def test_file_pair(self):
        original = dict(ok=True, image="old/frame.png", protocol="aow4/1", state={"screen": "tactical"})
        payload = BytesIO()
        Image.new("RGB", tr.LAYOUT).save(payload, format="PNG")

        def read(data):
            png = BytesIO(payload.getvalue())
            png.name = "frame.png"
            log = SimpleNamespace(stat=lambda: SimpleNamespace(st_size=512), read_text=lambda _: json.dumps(data))
            with patch.object(tr, "local_file", side_effect=[png, log]):
                return tr.pair("frame.png", "info.json")

        self.assertEqual(read({"data": original})[:2], ("frame.png", original["state"]))
        for change in [{"image": "wrong.png"}, {"ok": False}, {"error": {}}, {"protocol": "bad"},
                       {"state": {"screen": "tactical_rout"}}, {"state": {"screen": "tactical_spells"}}]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                read({**original, **change})

    def test_report_never_infers_an_order(self):
        with patch.object(tr, "pair", return_value=("a.png", {}, None)), \
             patch.object(tr, "read_frame", return_value={"round": None}):
            self.assertFalse(tr.report([("a.png", "a.json")])["automatic_order"])


if __name__ == "__main__":
    unittest.main()
