"""Synthetic section positions. All row, price and order checks remain mandatory."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image
from aow4_agent.ocr import Frame, Line
from aow4_agent.trade import _layout


def headings(offset=0):
    return [Line(label, 686+offset, y-6, 736+offset, y+6) for label, y in
            [("自由城邦", 290), ("领袖", 411), ("哨站", 450), ("外来贸易路线", 490)]]


def panel(primary, first=None, second=None, edge=True):
    image = Image.new("RGB", (1902, 1233))
    if edge:
        for y in (313, 314, 333):
            image.putpixel((808, y), (25, 80, 74))
    scans = []

    def read(im, area, zoom):
        scans.append(zoom)
        return {2.2: primary, 2: first, 2.5: second}[zoom]

    return _layout(Frame(image, read)), scans


class TradeHeadingTest(unittest.TestCase):
    def test_verified_heading_positions_keep_the_original_cost(self):
        self.assertEqual(panel(headings()), (([("自由城邦", 313)], True), [2.2]))

    def test_drift_requires_two_centred_passes_and_the_original_edges(self):
        data, scans = panel(headings(-10), headings(), headings(-1))
        self.assertEqual(scans, [2.2, 2, 2.5])
        self.assertEqual(data, ([("自由城邦", 313)], True))
        self.assertEqual(panel(headings(-10), headings(), headings(), False)[0], ([], False))

    def test_incomplete_or_conflicting_first_pass_cannot_be_reconstructed(self):
        partial = headings(-10)
        for raw in [headings(-13), partial[1:], [*partial, partial[0]], partial[::-1],
                    [*partial, Line("遮挡", 700, 433, 722, 451)]]:
            self.assertEqual(panel(raw, headings(), headings()), (([], False), [2.2]))

    def test_each_retry_must_confirm_every_label_and_height(self):
        valid = headings()
        shifted = [*valid[:-1], Line("外来贸易路线", 686, 488, 736, 500)]
        for bad in (headings(8), headings(6), shifted, valid[:-1], [*valid, valid[0]], valid[::-1],
                    [*valid, Line("领袖", 654, 300, 686, 320)]):
            for a, b in [(bad, valid), (valid, bad)]:
                self.assertEqual(panel(headings(-10), a, b)[0], ([], False))


if __name__ == "__main__":
    unittest.main()
