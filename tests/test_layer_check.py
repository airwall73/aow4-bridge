"""Synthetic checks for the optional archive-only strategic map inspector."""
from pathlib import Path
import json
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "examples"), str(ROOT / "python"), str(ROOT / "pydeps")]
try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None
if np is not None:
    import layer_check as lc


def row(label, x, y):
    return dict(text=label, at=[x, y])


def still(name, screen="unknown", words=None):
    return lc.Frame(name, {"screen": screen, "text": words or []},
                    np.zeros((1233, 1902, 3), dtype=np.uint8))


def legend(name, travel=True, beacon=True):
    frame = still(name, words=[row("交通", 150, 674), row("胜利建筑", 167, 624)])
    if travel:
        frame.pixels[658:679, 369:390] = [23, 61, 30]
        frame.pixels[568:588, 820:840] = 210
    if beacon:
        frame.pixels[608:629, 369:390] = [23, 61, 30]
        frame.pixels[456:512, 1250:1306] = 160
    return frame


@unittest.skipIf(np is None, "The offline image examples need NumPy and Pillow")
class LabelTests(unittest.TestCase):
    def test_two_traffic_frames(self):
        a = legend("a.png", travel=False)
        b = legend("b.png")
        result = lc.report("legend", [a, b])
        self.assertFalse(result["automatic_order"])
        self.assertEqual(result["category"], "交通")
        self.assertEqual(result["candidates"][0]["probe"], [830, 578])
        self.assertIsNone(result["candidates"][0]["identity"])

    def test_victory(self):
        a = legend("a.png", beacon=False)
        b = legend("b.png")
        result = lc.report("legend", [b, a])
        self.assertEqual(result["category"], "胜利建筑")
        self.assertEqual(result["candidates"][0]["bounds"], [1250, 456, 1305, 511])

    def test_transient_removed(self):
        a, b, c = legend("a.png"), legend("b.png", False), legend("c.png")
        b.pixels[720:744, 930:954] = 210
        c.pixels[826:850, 977:1001] = 210
        self.assertEqual(len(lc.report("legend", [a, b, c])["candidates"]), 1)

    def test_guard_legend(self):
        a, b = legend("a.png"), legend("b.png", False)
        for frames in [[a], [a, a], [a, legend("c.png")], [a, legend("d.png", False, False)],
                       [a, b, legend("c.png", False)], [a, still("unknown.png")],
                       [a, still("tactical.png", "tactical")]]:
            with self.subTest(n=len(frames)), self.assertRaises(ValueError):
                lc.report("legend", frames)

    def test_shift(self):
        a, b = legend("a.png"), legend("b.png", False)
        b.pixels[700:990, 930:1400] = 165
        with self.assertRaises(ValueError):
            lc.report("legend", [a, b])

    def test_two_turns(self):
        a, b = legend("a.png"), legend("b.png", False)
        a.meta["turn"], b.meta["turn"] = 14, 15
        with self.assertRaises(ValueError):
            lc.report("legend", [a, b])

    def test_camera_requires_map(self):
        with self.assertRaises(ValueError):
            lc.report("camera", [legend("a.png")])

    def test_two_layers(self):
        a, b = still("a.png", "map"), still("b.png", "army")
        a.pixels[42:74, 1794:1823] = [100, 50, 55]
        a.pixels[42:74, 1839:1868] = [40, 38, 28]
        b.pixels[42:74, 1794:1823] = [50, 30, 15]
        b.pixels[42:74, 1839:1868] = [69, 65, 62]
        result = lc.report("camera", [a, b])
        self.assertEqual([q["layer"] for q in result["cameras"]], ["地表", "地下"])
        self.assertIsNone(result["comparison"])

    def test_trapezoid(self):
        a = still("a.png", "map")
        a.pixels[42:74, 1794:1823] = [100, 50, 55]
        for y in range(120, 201):
            half = round(20 + .4 * (200 - y))
            for x in (1765 - half, 1765 + half):
                a.pixels[y, x:x+2] = 240
        a.pixels[200, 1745:1787] = 240
        r = lc.camera(a)
        self.assertAlmostEqual(r["centre"][0], 1765.5, delta=2)
        self.assertTrue(176 < r["centre"][1] < 188)

    def test_hover_destination_without_layer(self):
        r = lc.camera(still("shot.png", "army", [row("切换至地表", 1720, 40)]))
        self.assertEqual(r["layer"], "未知")
        self.assertEqual(r["switch_hover"], "地表")
        self.assertIsNone(r["centre"])

    def test_untrusted_text(self):
        a = still("a.png", words=[dict(text="交通", at=[-20, 674])])
        with self.assertRaises(ValueError):
            lc.words(a)

    def test_same_name_needs_owner(self):
        seat = dict(name="同名城", leader="领袖甲")
        city = dict(name="同名城", owner="领袖乙")
        self.assertFalse(lc.seat_match(city, seat))
        self.assertFalse(lc.seat_match(dict(city, owner="领袖甲", kind="城邦"), seat))
        self.assertTrue(lc.seat_match(dict(city, owner="领袖甲", kind="都会"), seat))

    def test_creator_is_not_owner(self):
        self.assertIsNone(lc.owner_name("由领袖乙创建"))
        self.assertEqual(lc.owner_name("拥有者：领袖甲（和平）"), "领袖甲")

    def test_unreadable_defense_not_zero(self):
        with patch.object(lc, "read", side_effect=[[(904, 667, "50城防耐久")],
                                                   [(904, 667, "500城防耐久")]]):
            self.assertIsNone(lc.confirm_wall(None, 904, 667))

    def test_card_multiple_probes(self):
        items = [row("同名城", 888, 609), row("500城防", 904, 667), row("拥有者：领袖甲（和平）", 962, 696)]
        reads = [[(888, 609, "同名城"), (879, 638, "都会")],
                 [(962, 696, "拥有者：领袖甲（和平）")], [(962, 696, "拥有者：领袖甲（和平）")],
                 [(904, 667, "50城防耐久")], [(904, 667, "50城防耐久")]]
        with patch.object(lc, "read", side_effect=reads):
            result = lc.report("city", [still("a.png", words=items)])["cities"][0]
        self.assertEqual(result["defense"], 50)
        self.assertEqual(result["owner"], "领袖甲")
        self.assertIsNone(result["matches_seat"])
        self.assertIsNone(result["layer"])

    def test_reject_duplicate_owners(self):
        items = [row("同名城", 888, 609), row("500城防", 904, 667),
                 row("拥有者：领袖甲", 962, 696), row("拥有者：领袖乙", 1000, 696)]
        with self.assertRaises(ValueError):
            lc.city(still("a.png", words=items))

    def test_no_foreign_path(self):
        for name in ("//host/file.png", "\\\\host\\file.png", "https://host/file.png"):
            with self.assertRaises(ValueError):
                lc.local_file(name, ".png")

    def test_name_protocol_and_size(self):
        with TemporaryDirectory() as t:
            png, data = Path(t) / "local.png", Path(t) / "local.json"
            Image.new("RGB", (640, 480)).save(png)
            record = dict(ok=True, image="local.png", state={"screen": "map"})
            for obj in [dict(record, ok=False), dict(record, image="other.png"),
                        dict(record, protocol="unrelated"), record]:
                data.write_text(json.dumps(obj), encoding="utf8")
                with self.assertRaises(ValueError):
                    lc.pair(png, data)

    def test_explicit_paths_only(self):
        with TemporaryDirectory() as t:
            png, data = Path(t) / "one.png", Path(t) / "one.json"
            Image.new("RGB", (1902, 1233)).save(png)
            observation = dict(ok=True, image="unrelated-folder/one.png", state={"screen": "map"})
            data.write_text(json.dumps(observation), encoding="utf8")
            self.assertEqual(lc.pair(png, data).name, "one.png")


if __name__ == "__main__":
    unittest.main()
