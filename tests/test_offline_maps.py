"""Synthetic tests for the optional offline tactical and strategic examples."""
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace as Obj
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
    import battlemarks
    import wargame
    import route_core as rc
    import map_register as ma


def _badge(a, x, y, r, colour, fraction, dim=False):
    d = r+4
    v, u = np.mgrid[-d:d+1, -d:d+1]
    tile = a[y-d:y+d+1, x-d:x+d+1]
    extent = (u*u+v*v)**.5
    tile[extent < r+1.7] = (30, 31, 47)
    tile[extent < r-1.4] = (14, 14, 16)
    tile[(extent < r-1.4) & (v >= r*(1-2*fraction))] = colour
    tile[(np.abs(u) < .15*r) & (np.abs(v) < .49*r)] = 225
    if dim:
        tile[:] = ((tile.astype(int)+[115, 90, 55])//2).astype("uint8")


@unittest.skipIf(np is None, "The image examples need NumPy and Pillow")
class TestBadges(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        a = np.full((1233, 1902, 3), (115, 90, 55), dtype=np.uint8)
        green, red = (105, 158, 26), (174, 28, 33)
        _badge(a, 550, 300, 24, green, 1.)
        _badge(a, 625, 330, 26, green, .45)
        _badge(a, 955, 450, 27, red, .68)
        _badge(a, 1220, 490, 21, red, .11)
        _badge(a, 837, 380, 24, green, .6, dim=True)
        cls.image = Image.fromarray(a)
        cls.found = wargame.scan(cls.image, detail=True)

    def test_blank_and_wrong_size(self):
        self.assertEqual(wargame.scan(Image.new("RGB", (1902, 1233))), dict(rows=[], weak=[]))
        with self.assertRaises(ValueError):
            wargame.scan(Image.new("RGB", (1920, 1080)))

    def test_full_partial_and_faded(self):
        rows = self.found["rows"]
        self.assertEqual(len(rows), 4)
        for row, expected in zip(rows, [100, 45, 60, 68]):
            self.assertLessEqual(abs(row[3]-expected), 6)
        self.assertEqual([x["faded"] for x in self.found["badges"]].count(True), 1)

    def test_near_empty_is_a_warning(self):
        low, = self.found["weak"]
        self.assertEqual(low[2:], ["敌", 10, None])
        self.assertIn("critical", self.found["badges"][-1]["weak"])

    def test_side_filter_preserves_warnings(self):
        alert = wargame.scan(self.image, side="敌")
        self.assertEqual(len(alert["rows"]), 1)
        self.assertEqual(alert["weak"], self.found["weak"])

    def test_serializable_read_only_schema(self):
        found = json.loads(json.dumps(self.found))
        self.assertEqual(found.keys(), {"rows", "weak", "badges"})
        self.assertEqual(len(found["badges"]), 5)
        for badge in found["badges"]:
            self.assertEqual(badge.keys(), {"row", "mark", "radius", "faded", "weak"})
            self.assertEqual(len(badge["row"]), 5)
            self.assertIsNone(badge["row"][4])

    def test_screen_bounds_and_unknown_crest_hp(self):
        a = np.zeros((1233, 1902, 3), dtype="uint8")
        self.assertIsNone(wargame._reading(a, (.99, 1700, 790, 24), True, .87, False))
        q = wargame._reading(a, (.4, 868, 23, 25), False, None, False)
        self.assertIn("clipped", q["weak"])
        self.assertEqual(q["row"][3:], [None, "领?"])

    def test_blank_does_not_reuse_previous_frame(self):
        rows = wargame.scan(self.image)
        self.assertEqual(len(rows["rows"]), 4)
        self.assertEqual(wargame.scan(Image.new("RGB", self.image.size))["rows"], [])


def sample():
    x=np.array([[i,j]for i in range(250,1300,145)for j in range(180,780,95)],float)
    H=np.array([[1.02,.003],[.035,1.04],[80.,45.]])
    y=np.column_stack((x,np.ones(len(x))))@H
    return np.column_stack((x,y,np.full(len(x),.89))),H

def solved():
    c,h=sample()
    q=rc.Registration.__new__(rc.Registration)
    q.a=Obj(clear=lambda p:rc.field(*p));q.b=q.a
    q.best=(.88,h,c,np.zeros(len(c)),1800);q.rivals=[]
    return q

@unittest.skipIf(np is None, "The image examples need NumPy and Pillow")
class Registration(unittest.TestCase):
    def test_affine(self):
        c,h=sample()
        fit,inliers,d=rc.fit(c,np.array([[1.,0.],[0.,1.],[100.,70.]]))
        self.assertLess(np.max(abs(h-fit)),.01)
        self.assertEqual(len(inliers),len(c))
    def test_noise(self):
        c,h=sample();r=np.random.default_rng(44)
        c[:12,2:4]=r.random((12,2))*1000
        fit,inliers,d=rc.fit(c,h)
        self.assertLess(np.max(abs(h-fit)),.1)
        self.assertLess(len(inliers),len(c))
    def test_row_only(self):
        c,_=sample()
        c[:,1]=176;self.assertFalse(rc.suitable(c))
    def test_cluster(self):
        c,_=sample()
        c[:,2:4]*=.04;self.assertFalse(rc.suitable(c))
    def test_ui(self):
        for p in ((1760,235),(850,47),(1110,1052),(70,750),(1555,890),(320,901)):
            self.assertFalse(rc.field(*p))
    def test_point(self):
        r=solved().point((645,355))
        self.assertEqual(r["confidence"],"高")
        self.assertEqual(r["hover"],[750,416])
    def test_outside(self):
        self.assertRaises(rc.Refuse,solved().point,(1590,411))
    def test_hidden(self):
        t=solved();t.b=Obj(clear=lambda p:False)
        self.assertRaises(rc.Refuse,t.point,(600,470))
    def test_ambiguous(self):
        t=solved();r,h,c,d,a=t.best
        other=h.copy();other[2,0]+=156
        t.rivals=[(r-.03,other,c,d,a)]
        self.assertRaises(rc.Refuse,t.point,(600,470))
    def test_scale(self):
        t=solved();t.best[1][0,0]=1.5
        self.assertEqual(t.point((600,470))["confidence"],"低")
    def test_poor_texture(self):
        self.assertRaises(rc.Refuse,rc.Terrain,Image.new("RGB",(1902,1233)))
    def test_dimensions(self):
        self.assertRaises(rc.Refuse,rc.Terrain,Image.new("RGB",(800,720)))
    def test_repeated_structure(self):
        c,_=sample()
        self.assertEqual(len(rc.combine([c,c])),len(c))
    def test_none(self):
        self.assertRaises(rc.Refuse,rc.combine,[np.empty((0,5))])

@unittest.skipIf(np is None, "The image examples need NumPy and Pillow")
class PipelineTests(unittest.TestCase):
    def test_empty_and_wrong_size_markers(self):
        self.assertEqual(battlemarks.scan(Image.new("RGB", (1902, 1233))),
                         {"gold_on_red": [], "white_on_red": []})
        with self.assertRaises(ValueError):
            battlemarks.scan(Image.new("RGB", (100, 100)))

    def test_tip(self):
        ma.unobscured([300, 100, 500, 400], [250, 200])
        with self.assertRaises(rc.Refuse):
            ma.unobscured([300, 100, 500, 400], [310, 200])

    def test_reject_wrong_files(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            state = root / "test.json"
            image = root / "test.png"
            for bad in [{"state": {"screen": "tactical"}, "image": "test.png"},
                        {"state": {"screen": "army"}, "image": "other.png"},
                        {"state": {"screen": "army"}, "image": "test.png", "ok": False},
                        {"state": {"screen": "map"}, "image": "test.png", "tooltip": {"found": True}},
                        {"state": {"screen": "map"}, "image": "test.png", "tooltip": {"box": [7,6,2,1]}}]:
                with self.subTest(bad=bad), self.assertRaises(rc.Refuse):
                    state.write_text(json.dumps(bad), encoding="utf-8")
                    ma.read_pair(image, state)

    def test_wrong_pair_count(self):
        with self.assertRaises(rc.Refuse):
            ma.locate([("a.png", "a.json")], [[20, 30]])

    def test_duplicate_file(self):
        with self.assertRaises(rc.Refuse):
            ma.locate([("a.png", "a.json"), ("A.png", "b.json")], [[420, 330]])

    def test_reject_ui_and_float(self):
        with self.assertRaises(rc.Refuse):
            ma.locate([("a.png", "a.json"), ("b.png", "b.json")], [[12.5, 330]])
        with self.assertRaises(rc.Refuse):
            ma.locate([("a.png", "a.json"), ("b.png", "b.json")], [[1902, 800]])

    def test_sparse_and_low_overlap(self):
        with self.assertRaises(rc.Refuse):
            ma.check_match(dict(pairs=9, regions=7, terrain=.227, grid=579))
        ma.check_match(dict(pairs=64, regions=26, terrain=.375, grid=1445))

    def test_crosscheck(self):
        pairs = [("a.png", "a.json"), ("b.png", "b.json"), ("c.png", "c.json")]
        for other, expected in [(None, "低"), ([72, 450], "拒"), ([328, 450], "低"), ([301, 450], "高")]:
            via = {"results": [{"hover": [300, 450], "confidence": "高", "why": []}]}
            direct = {"results": [{"hover": other}]}
            with patch.object(ma, "read_pair"), patch.object(ma, "projected", side_effect=[via, direct]):
                result = ma.locate(pairs, [[345, 471]])["results"][0]
                self.assertEqual(result["confidence"], expected)
                if expected == "拒":
                    self.assertIsNone(result["hover"])


if __name__ == "__main__":
    unittest.main()
