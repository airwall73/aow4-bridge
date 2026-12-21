"""Tests for the read-only spellbook example, using local synthetic panels."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "examples"), str(ROOT / "python"), str(ROOT / "pydeps")]
from PIL import Image
import spellbook as book


def canvas():
    return Image.new("RGB", (1902, 1233))


def paint(pic, left, cutoff=28):
    pixels = pic.load()
    for x, y in book.SHAPE:
        if y < cutoff:
            pixels[316 - x if left else 1585 + x, 573 + y] = (203, 194, 162)


def observe(heading="世界地图法术"):
    def mock(pic, area, zoom):
        if area == (720, 62, 1186, 147):
            return [(951, 106, heading)]
        x, y = area[0] + 98, area[1] + 19
        name = {(574, 444): "钢肤术", (776, 626): "流星灌注",
                (1126, 808): "动物亲族", (1328, 444): "乘风破浪"}.get((x, y))
        return [(x, y, name)] if name else []
    return mock


def fixture(tmp, **data):
    path = Path(tmp)
    p, q = path / "page.png", path / "page.json"
    canvas().save(p)
    raw = dict(ok=True, protocol="aow4/1", image="original/page.png", state={"screen": "spells"})
    q.write_text(json.dumps({"data": {**raw, **data}}), encoding="utf-8")
    return p, q


class ArrowsAndSlots(unittest.TestCase):
    def test_mirrored(self):
        pic = canvas()
        paint(pic, True)
        self.assertEqual(book.arrow(pic, True), dict(score=1, candidate=[316, 573]))
        self.assertIsNone(book.arrow(pic, False)["candidate"])
        paint(pic, False)
        self.assertEqual(book.arrow(pic, False)["candidate"], [1585, 573])

    def test_faint_or_occluded(self):
        pic = canvas()
        paint(pic, True, cutoff=-9)
        self.assertGreater(book.arrow(pic, True)["score"], 0)
        self.assertIsNone(book.arrow(pic, True)["candidate"])
        pic.paste((220, 185, 104), (1561, 546, 1609, 602))
        self.assertEqual(book.arrow(pic, False)["score"], 0)
        pic.paste("white", (1561, 546, 1609, 602))
        self.assertIsNone(book.arrow(pic, False)["candidate"])

    def test_vote(self):
        a, b = [(576, 444, "钢肤术。")], [(579, 443, "钢术")]
        with patch.object(book, "read", side_effect=[a, b, a]) as reader:
            self.assertEqual(book.slot(None, 574, 444), "钢肤术")
            self.assertEqual([call.args[2] for call in reader.call_args_list], [2.5, 2.0, 3.0])

    def test_one_read_is_insufficient(self):
        a = [(574, 444, "钢肤术")] * 2
        with patch.object(book, "read", side_effect=[a, [], []]):
            self.assertIsNone(book.slot(None, 574, 444))

    def test_ambiguous_labels(self):
        a = [(574, 444, "钢肤术"), (574, 447, "混淆名")]
        with patch.object(book, "read", return_value=a):
            self.assertIsNone(book.slot(None, 574, 444))

    def test_excluded(self):
        a = [(574, 444, "就绪"), (574, 444, "法术维持费"), (574, 444, "50"),
             (574, 459, "钢肤术"), (630, 444, "强化注能")]
        with patch.object(book, "read", return_value=a):
            self.assertIsNone(book.slot(None, 574, 444))

    def test_world_opening(self):
        pic = canvas()
        paint(pic, False)
        with patch.object(book, "read", side_effect=observe()):
            page = book.scan("a.png", "spells", pic)
        self.assertFalse(page["left_slots_checked"])
        self.assertEqual([r["hover"] for r in page["rows"]], [[1126, 730], [1328, 364]])
        self.assertFalse(page["automatic_order"])

    def test_world_later(self):
        pic = canvas()
        paint(pic, True)
        with patch.object(book, "read", side_effect=observe()):
            page = book.scan("a.png", "spells", pic)
        self.assertTrue(page["left_slots_checked"])
        self.assertEqual(len(page["rows"]), 4)
        self.assertIn(dict(name="流星灌注", label=[776, 626], hover=[776, 547]), page["rows"])

    def test_world_uncertain_left(self):
        pic = canvas()
        paint(pic, True, cutoff=-7)
        with patch.object(book, "read", side_effect=observe()):
            page = book.scan("a.png", "spells", pic)
        self.assertIsNone(page["prev"]["candidate"])
        self.assertFalse(page["left_slots_checked"])
        self.assertTrue(all(r["hover"][0] > 950 for r in page["rows"]))

    def test_tactical_left_without_arrow(self):
        with patch.object(book, "read", side_effect=observe("战斗法术")):
            result = book.scan("a.png", "tactical_spells", canvas())
        self.assertTrue(result["left_slots_checked"])
        self.assertEqual(len(result["rows"]), 4)
        self.assertFalse(result["automatic_order"])

    def test_heading_disagreement(self):
        with patch.object(book, "read", side_effect=observe("战斗法术")), self.assertRaises(ValueError):
            book.scan("a.png", "spells", canvas())

    def test_heading_hidden(self):
        for text in [[], [(951, 135, "世界地图法术")], [(840, 106, "世界地图法术")]]:
            with self.subTest(text=text), patch.object(book, "read", return_value=text):
                with self.assertRaises(ValueError):
                    book.scan("a.png", "spells", canvas())


class Pairing(unittest.TestCase):
    def test_saved_pair(self):
        with TemporaryDirectory() as folder, patch.object(book, "read", side_effect=observe()):
            p, q = fixture(folder)
            raw = json.loads(q.read_text("utf-8"))["data"]
            self.assertEqual(book.pair(p, q)[:2], ("page.png", "spells"))
            q.write_text(json.dumps(raw), encoding="utf-8-sig")
            result = book.report([(p, q)])
            self.assertFalse(result["automatic_order"])
            self.assertEqual(result["frames"][0]["frame"], "page.png")

    def test_bad_pairs(self):
        with TemporaryDirectory() as folder:
            for data in [{"image": "other.png"}, {"state": {"screen": "map"}}, {"ok": False},
                         {"error": {}}, {"protocol": "other"}]:
                with self.subTest(data=data), self.assertRaises(ValueError):
                    book.pair(*fixture(folder, **data))

    def test_size(self):
        with TemporaryDirectory() as folder:
            p, q = fixture(folder)
            Image.new("RGB", (640, 480)).save(p)
            with self.assertRaises(ValueError):
                book.pair(p, q)

    def test_local_only(self):
        for value in ["//server/example.png", "file:///cloud.png", "https://example.invalid/test.png"]:
            with self.subTest(name=value), self.assertRaises(ValueError):
                book.local_file(value, ".png")

    def test_count_and_duplicate_name(self):
        for obs in [[], [(f"{n}.png", "a.json") for n in range(5)],
                    [("a/A.png", "a.json"), ("b/a.png", "b.json")]]:
            with self.subTest(obs=obs), self.assertRaises(ValueError):
                book.report(obs)


if __name__ == "__main__":
    unittest.main()
