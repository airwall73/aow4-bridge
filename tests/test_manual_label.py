"""Only same-frame, position-checked agreement can recover a manual label."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image
from aow4_agent.ocr import Frame, Line
from aow4_agent.tactical import _phase


def sample(prompt, narrow, wide, *, scale=1, arrows=True, dx=0, dy=0, width=108, height=28, full=""):
    image = Image.new("RGB", (round(1902*scale), round(1233*scale)), (40, 44, 50))
    observed = []

    def reader(im, area, zoom):
        if area is None:
            x, y = f.at(1721, 858, "rb")
            return [Line(full, x-40, y-10, x+40, y+10)] if full else []
        observed.append((area, zoom))
        texts = {2.5: prompt, 3: narrow, 4: wide}
        content = texts[round(zoom * f.s, 1)]
        x, y = f.at(1721+dx, 858+dy, "rb")
        w, h = round(width*f.s/2), round(height*f.s/2)
        return [Line(s, x-w, y-h, x+w, y+h) for s in content.split()]

    f = Frame(image, reader)
    if arrows:
        for x in (1640, 1695, 1720, 1762, 1821):
            image.putpixel(tuple(f.at(x, 62, "rt")), (4, 5, 7))
        for x in (1667, 1794):
            image.putpixel(tuple(f.at(x, 62, "rt")), (155, 175, 177))
    return f, observed


class ManualLabelTest(unittest.TestCase):
    def test_different_scales_and_boxes_must_agree(self):
        for text, expected in [("一唣付", "下一单位"), ("下一準位", "下一单位"),
                               ("结回厶", "结束回合"), ("", "结束回合")]:
            for scale in (1, .8):
                f, seen = sample(text, expected, expected, scale=scale)
                self.assertEqual(_phase(f), ("manual", expected))
                self.assertEqual(len(seen), 3)
                self.assertNotEqual(seen[1][0], seen[2][0])
                self.assertNotEqual(seen[1][1], seen[2][1])
                self.assertEqual(_phase(f), ("manual", expected))
                self.assertEqual(len(seen), 3)

    def test_missing_mixed_partial_or_blocking_words_stay_unknown(self):
        for raw, first, second in [
                ("", "下一单位", ""), ("", "下一单位", "结束回合"),
                ("", "下一单位 关闭", "下一单位"), ("", "下一準位", "下一準位"),
                ("不是你的回厶", "下一单位", "下一单位"),
                ("自动战", "下一单位", "下一单位"), ("正在移动", "结束回合", "结束回合"),
                ("结束回", "下一单位", "下一单位"), ("下一準位", "结束回合", "结束回合")]:
            f, _ = sample(raw, first, second)
            self.assertEqual(_phase(f), ("unknown", raw))

    def test_full_frame_can_veto_but_never_supply_a_missing_vote(self):
        for block in ("自动战斗", "不是你的回合", "结束回合"):
            f, _ = sample("", "下一单位", "下一单位", full=block)
            self.assertEqual(_phase(f), ("unknown", ""))
        f, _ = sample("", "下一单位", "", full="下一单位")
        self.assertEqual(_phase(f), ("unknown", ""))

    def test_button_geometry_and_playback_are_required(self):
        for kwargs in [dict(arrows=False), dict(dx=14), dict(dy=12), dict(width=152), dict(height=12)]:
            f, _ = sample("一唣付", "下一单位", "下一单位", **kwargs)
            self.assertEqual(_phase(f), ("unknown", "一唣付"))

    def test_original_phase_priority_and_cost_unchanged(self):
        for raw, phase in [("下一单位", "manual"), ("结束回合", "manual"),
                           ("不是你的回合 下一单位", "opponent"),
                           ("自动战斗 结束回合", "auto")]:
            f, reads = sample(raw, "下一单位", "下一单位")
            self.assertEqual(_phase(f), (phase, raw))
            self.assertEqual(len(reads), 1)


if __name__ == "__main__":
    unittest.main()
