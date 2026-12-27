"""In-memory tests, plus optional read-only --sample campaign timing."""
import json
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import patch

try:
    from . import trends as tr
except ImportError:
    import trends as tr


def ident(n):
    return str(1000000000000000000+n)


class TrendsTest(unittest.TestCase):
    def setUp(self):
        self.run_folder = Path("fake-run")
        self.files, self.frames, self.reads = {}, set(), []
        self.stamp = 0
        tr._history.cache_clear()
        self.addCleanup(tr._history.cache_clear)

        def read(path):
            self.reads.append(path.name)
            return self.files[path.name]

        for mock in (
            patch.object(tr,"_names",lambda _:set(self.files)),
            patch.object(tr,"_stamp",lambda _:self.stamp),
            patch.object(Path,"read_bytes",read),
            patch.object(Path,"is_file",lambda p:p.name in self.frames),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def add(self, n, turn, gold=100, gpt=35, *, cmd="observe", screen="map",
            pending=None, ok=True, hud=None, png=True, image=None):
        if hud is None:
            hud = {"gold":{"stock":gold,"income":gpt}, "mana":{"stock":54,"income":-4},
                   "imperium":{"stock":0,"income":30},"knowledge":65}
        name = "lean-"+ident(n)+".png"
        state = dict(screen=screen, turn=turn, resources=hud, pending_turn=pending)
        record = {"argv":[cmd], "data":{"ok":ok,"state":state,
                  "image":image or ("some\\other\\directory\\"+name)}}
        self.files[ident(n)+".json"] = json.dumps(record).encode()
        if png:
            self.frames.add(name)
        self.stamp += 1

    def points(self):
        return tr.collect(self.run_folder)

    def test_one_source_per_turn_and_incremental_updates(self):
        self.add(1,1)
        self.add(2,1,25)
        self.add(3,2,65)
        rows = self.points()
        self.assertEqual([r["turn"] for r in rows],[1,2])
        self.assertEqual(rows[0],{"turn":1,"gold":25,"gpt":35,"mana":54,"mpt":-4,
                                  "imp":0,"ipt":30,"knowledge":65,"frame":ident(2)})
        rows[0]["gold"] = 999
        self.assertEqual(self.points()[0]["gold"],25)
        self.assertEqual(len(self.reads),3)
        self.add(4,2,10)
        self.assertEqual(self.points()[-1]["gold"],10)
        self.assertEqual(len(self.reads),4)

    def test_same_turn_reload_then_rollback(self):
        self.add(1,56)
        self.add(2,57,602)
        self.add(3,57,391,467,cmd="load")
        self.add(4,57,0,cmd="combat",pending=57)
        self.assertEqual(self.points()[-1]["frame"],ident(3))
        self.add(5,58,842)
        self.add(6,59,940)
        self.add(7,57,313,cmd="load")
        self.assertEqual([r["frame"] for r in self.points()],[ident(1),ident(7)])
        self.add(8,58,320)
        self.assertEqual(self.points()[-1]["gold"],320)

    def test_manual_reload_and_unrelated_bad_turns(self):
        self.add(1,3)
        self.add(2,4)
        self.add(3,1,screen="faction_preview")
        self.add(4,1,screen="unknown")
        self.add(5,99)
        self.add(6,4,55,ok=False)
        self.assertEqual(self.points()[-1]["frame"],ident(2))
        self.add(7,None,cmd="load",screen="unsaved",ok=False)
        self.add(8,None,cmd="click",screen="unknown")
        self.add(9,3,113)
        self.assertEqual([row["frame"] for row in self.points()],[ident(9)])

    def test_repeated_income_truncation_and_missing_fields(self):
        self.add(1,1,492,354)
        self.add(2,1,492,354)
        self.add(3,1,492,35)
        self.add(4,1,492,35)
        self.add(5,2,hud={"gold":{"stock":True,"income":0},"knowledge":10**8})
        first,second = self.points()
        self.assertEqual((first["gpt"],first["frame"]),(354,ident(2)))
        self.assertEqual(second["gpt"],0)
        for k in ("gold","mana","mpt","imp","ipt","knowledge"):
            self.assertIsNone(second[k])

    def test_pending_screen_cannot_override_newer_purchase(self):
        self.add(1,51,376,244)
        self.add(2,51,376,244)
        self.add(3,51,323,2)
        self.assertIsNone(self.points()[0]["gpt"])
        self.add(4,None,323,244,cmd="end-turn",pending=51,screen="battle")
        self.add(5,51,999,200,cmd="combat",pending=51)
        row = self.points()[0]
        self.assertEqual((row["gold"],row["gpt"],row["frame"]),(323,244,ident(4)))
        self.add(6,52,96)
        self.add(7,52,96)
        self.add(8,52,90000)
        self.assertNotEqual(self.points()[-1]["gold"],90000)

    def test_late_images_and_skipped_receipts(self):
        self.add(1,1)
        self.add(2,1,77,png=False)
        self.add(3,2,66,image="../not-a-lean-frame.png")
        self.assertEqual([r["frame"] for r in self.points()],[ident(1)])
        self.frames.add("lean-"+ident(2)+".png")
        self.stamp+=1
        self.assertEqual(self.points()[0]["frame"],ident(2))
        self.frames.clear()
        self.stamp+=1
        self.assertEqual(self.points(),[])
        self.assertEqual(len(self.reads),3)

    def test_incomplete_json_and_out_of_order_completion(self):
        self.add(1,1)
        self.add(2,2,200)
        self.add(3,3,300)
        name = ident(2)+".json"
        complete = self.files[name]
        self.files[name] = b'{"argv":'
        self.assertEqual([r["turn"] for r in self.points()],[1])
        self.files[name] = complete
        self.assertEqual([r["turn"] for r in self.points()],[1,2,3])
        self.assertEqual(len(self.reads),4)
        self.files.pop(ident(3)+".json")
        self.stamp+=1
        self.assertEqual([r["turn"] for r in self.points()],[1,2])
        self.assertEqual(len(self.reads),4)


def sample(run):
    start = time.perf_counter()
    rows = tr.collect(run)
    middle = time.perf_counter()
    tr.collect(run)
    end = time.perf_counter()
    assert rows and [r["turn"] for r in rows]==sorted({r["turn"] for r in rows})
    assert all(r["frame"].isdigit() and
               (run/"game"/"frames"/("lean-"+r["frame"]+".png")).is_file() for r in rows)
    missing = sum(x is None for row in rows for x in row.values())
    print(f"{len(rows)} points, T{rows[0]['turn']}–T{rows[-1]['turn']}, {missing} missing fields, "
          f"initial {1000*(middle-start):.1f}ms, cached {1000*(end-middle):.2f}ms")


if __name__=="__main__":
    if len(sys.argv)==3 and sys.argv[1]=="--sample":
        sample(Path(sys.argv[2]))
    else:
        unittest.main()
