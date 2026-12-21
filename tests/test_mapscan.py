"""Synthetic shapes only. Keep optional map dependencies out of CLI startup."""
import importlib.util
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]
try:
    import numpy as np
    from PIL import Image
except ImportError:
    np = None


@unittest.skipIf(np is None, "The offline map example requires NumPy and Pillow")
class MapScanner(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("example_mapscan", ROOT / "examples" / "mapscan.py")
        cls.scanner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(cls.scanner)

    def test_bounds_and_solid_frame(self):
        with self.assertRaises(ValueError):
            self.scanner.scan(Image.new("RGB", (1920, 1080)))
        with patch.object(self.scanner, "read", side_effect=AssertionError):
            found = self.scanner.scan(Image.new("RGB", (1902, 1233)), True)
        self.assertEqual(found, {"city": [], "marks": [], "sites": []})

    def test_eight_connected_diagonal_merge(self):
        mask = np.array([[1, 0, 1, 0, 0], [0, 1, 0, 0, 0], [0, 0, 0, 0, 1]])
        self.assertEqual(list(self.scanner._blobs(mask, 1)), [(1, 0, 3, 2, 3), (4, 2, 1, 1, 1)])
        self.assertEqual(list(self.scanner._blobs(mask, 2, 3)), [(1, 0, 3, 2, 3)])

    def test_geometry_survives_missing_ocr_and_sites_stay_unknown(self):
        image = Image.new("RGB", (1902, 1233))
        with patch.object(self.scanner, "read", None):
            result = self.scanner.scan(image, True)
            self.assertEqual(result["ocr_warning"], "agent_missing")
            self.assertIsNone(result["sites"])
        with patch.object(self.scanner, "read", side_effect=AssertionError):
            self.assertEqual(self.scanner.scan(image, ocr=False), {"city": [], "marks": []})
        error = self.scanner.GameError("ocr_missing", "offline")
        with patch.object(self.scanner, "sites", side_effect=error):
            result = self.scanner.scan(image, True)
            self.assertEqual(result["ocr_warning"], "ocr_missing")
            self.assertIsNone(result["sites"])

    def test_blue_banner_requires_mark(self):
        frame = np.zeros((1233, 1902, 3), dtype="uint8")
        frame[400:450, 700:730] = [60, 130, 205]
        self.assertEqual(list(self.scanner._blue(frame)), [])
        frame[410:422, 709:721] = [235, 235, 235]
        found, = self.scanner._blue(frame)
        self.assertEqual(found["tone"], "blue")
        self.assertEqual(found["mark"], [714, 415])
        self.assertTrue(450 < found["probe"][1] < 650)

    def test_shared_icon_needs_two_matching_labels(self):
        frame = np.zeros((1233, 1902, 3), dtype="uint8")
        frame[403:414, 1612:1617] = [25, 165, 190]
        frame[403:411, 1628:1670] = 210
        with patch.object(self.scanner, "_text", side_effect=["", "法术干扰器", ""]):
            self.assertEqual(list(self.scanner.sites(frame)), [])
        with patch.object(self.scanner, "_text", side_effect=["浪潮法渠", "浪潮法渠", "法术干扰器"]):
            site, = self.scanner.sites(frame)
            self.assertEqual(site, {"name": "浪潮法渠", "icon": [1614, 408], "probe": [1652, 405]})


if __name__ == "__main__":
    unittest.main()
