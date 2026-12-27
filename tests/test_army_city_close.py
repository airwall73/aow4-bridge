"""Only a fully supported army can veto the city-close color heuristic."""
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from PIL import Image
from aow4_agent.ocr import Frame, Line
from aow4_agent.vision import View


TASK = [("探索任务", 101, 145), ("·1/3已调查", 103, 171)]
ARMY = {"name": "测试军队", "strength": 345, "movement": 2, "max_movement": 32}
EMPTY = {"name": None, "population": None, "building": None,
         "unit": None, "queues": [], "province": None}


def scene(*, army=ARMY, city=EMPTY, task=TASK, turn=7, prompt="需要下令",
          labels=(), scale=1, close=True, extra_close=False, notice=False):
    image = Image.new("RGB", (round(1902*scale), round(1233*scale)), (33, 37, 38))

    def read(im, box, zoom):
        rows = labels if box is None else task if box == f.region(95, 118, 432, 224) else ()
        return [Line(text, round(x*f.s), round((y-6)*f.s),
                     round((x+72)*f.s), round((y+6)*f.s)) for text, x, y in rows]

    f = Frame(image, read)
    view = View(f)
    view.hud = {"gold": 12, "mana": 15}
    view.round_label, view.prompt = turn, prompt
    view.army, view.city, view.notices = army, city, notice
    targets = {(470, 123)} if close else set()
    if extra_close:
        targets.add((903, 122))
    with patch("aow4_agent.vision.red_close", side_effect=lambda f, x, y: (x, y) in targets):
        return view.scene


class ArmyCityCloseTest(unittest.TestCase):
    def test_tracker_army_and_empty_city_needed(self):
        for scale in (1, .8):
            self.assertEqual(scene(scale=scale), "army")
        self.assertEqual(scene(army=dict(ARMY, movement=0)), "army")
        for rows in ([], TASK[:1], TASK[1:], [TASK[0], ("1/3已调查", 103, 171)]):
            self.assertEqual(scene(task=rows), "city")
        self.assertEqual(scene(turn=None), "city")
        self.assertEqual(scene(prompt=""), "city")
        self.assertEqual(scene(prompt="请确认"), "city")
        self.assertEqual(scene(army=None), "city")
        for key in ARMY:
            self.assertEqual(scene(army={**ARMY, key: None}), "city")
        self.assertEqual(scene(army=dict(ARMY, name="测试部队")), "city")
        self.assertEqual(scene(army=dict(ARMY, movement=90)), "city")
        self.assertEqual(scene(army=dict(ARMY, strength=0)), "city")

    def test_positive_city_evidence_wins(self):
        for key, value in zip(EMPTY, ("测试城", 2, "矿坑", "战士", ["工坊"], "采石场")):
            self.assertEqual(scene(city={**EMPTY, key: value}), "city")
        for label in ("生产口粮", "生产货品", "未并入行省", "是否确定"):
            self.assertEqual(scene(labels=[(label, 210, 450)]), "city")
        rows = [("100", x, 482) for x in (40, 132, 233, 346)]
        self.assertEqual(scene(labels=rows+[("测试城", 200, 335)]), "city")

    def test_earlier_screens_keep_priority(self):
        self.assertEqual(scene(notice=True), "notice")
        self.assertEqual(scene(extra_close=True), "city_subpanel")
        self.assertEqual(scene(labels=[("正在加载", 220, 151)]), "loading")
        self.assertEqual(scene(labels=[("确定要结束", 550, 470)]), "confirm_turn")

    def test_without_close_no_extra_evidence_is_required(self):
        self.assertEqual(scene(close=False, task=[], prompt=""), "army")
        self.assertEqual(scene(close=False, army=None), "map")
        self.assertEqual(scene(close=False, labels=[("生产货品", 250, 650)]), "city")


if __name__ == "__main__":
    unittest.main()
