"""Offline room progress tests. SQLite in memory, no listeners or real run files."""
from contextlib import contextmanager
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
import json
import sqlite3
import sys
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import ledger
import operator_room
import progress
import serve

CATALOG = {key: dict(name="名称 " + key, desc="原文\n第二行", icon=key)
           for key in ("t1", "t2", "s1", "s2", "s3", "a1", "p1", "p2", "unused")}
SNAP = dict(turn=8, tomes=[dict(id="t1", status="selected", research=["s1"], researching="s2")],
            active=["a1"], empire=dict(picked=["p1"], available=["p2"]), notes=["待观察"])
BINDING = "a" * 32


class RoomProgress(unittest.TestCase):
    def setUp(self):
        self.run = HERE / "in-memory" / "demo"
        self.db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(self.db.close)

        @contextmanager
        def memory(run, write=True, init=False):
            self.assertEqual(Path(run).name, "demo")
            self.db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            try:
                yield self.db
                self.db.commit()
            except BaseException:
                self.db.rollback()
                raise

        for module in (ledger, operator_room, serve):
            stub = patch.object(module, "transaction", memory)
            stub.start()
            self.addCleanup(stub.stop)
        with patch.object(Path, "mkdir"):
            ledger.init(self.run)
        ledger.put(self.db, "local_id", "1"*16)
        self.feed = serve.Feed(self.run)

    def op(self, operation, **data):
        return operator_room.handle(self.run, dict(op=operation, **data))

    def initial(self):
        return self.op("progress", snapshot=SNAP, catalog=CATALOG)

    def publish(self, key, turn=8, **kwargs):
        return self.op("publish", data=dict(id=key, title=key, turn=turn, action="检查", why="验证"),
                       **kwargs)

    def http(self, path="/state", *, tag=None, binding=BINDING, host="127.0.0.1:18770"):
        h = serve.Handler.__new__(serve.Handler)
        h.path, h.command, h.headers = path, "GET", Message()
        h.headers["Host"] = host
        if tag is not None:
            h.headers["X-AoW4-Progress"] = tag
        if binding:
            h.headers["X-AoW4-Room"] = binding
        h.server = SimpleNamespace(run=self.run, server_port=18770, binding=BINDING,
                                   read_only=False, feedback_only=False, identifier="1"*16, feed=self.feed)
        output = []
        h.give = lambda status, body=b"", mime="application/json", cache=False: output.append((
            status, json.loads(body) if body and mime.startswith("application/json") else body))
        with patch.object(serve, "latest", return_value={}), patch.object(serve, "collect", return_value=[]), \
             patch.object(serve, "meter", return_value={}):
            h.do_GET()
        self.assertEqual(len(output), 1)
        return output[0]

    def test_first_publish_freezes_and_legacy_stays_blank(self):
        self.publish("old")
        self.assertIsNone(self.op("snapshot")["progress"])
        a = self.initial()["current"]
        self.assertNotIn("progressRef", self.publish("earlier", 7))
        self.assertEqual(self.publish("decision")["progressRef"], a)
        self.assertEqual(self.publish("twin")["progressRef"], a)
        b = self.op("progress", patch={"turn": 9, "notes": ["转向"]})["current"]
        self.assertNotEqual(a, b)
        self.op("update", data={"id": "old", "turn": 9, "progressRef": b})
        self.assertNotIn("progressRef", self.op("get", id="old"))
        self.op("update", data={"id": "decision", "result": "完成", "progressRef": b})
        updated = self.op("get", id="decision")
        self.assertEqual((updated["progressRef"], updated["result"]), (a, "完成"))
        self.assertEqual(self.publish("twin")["revision"], 1)
        self.assertEqual(self.publish("later", 9)["progressRef"], b)
        data = self.op("snapshot")["progress"]
        self.assertEqual(data["current"], b)
        self.assertEqual(set(data["snapshots"]), {a, b})
        self.assertEqual(data["snapshots"][a], SNAP)
        self.assertNotIn("unused", data["catalog"])
        logs = self.op("audit", id="decision")
        self.assertTrue(all(x["body"]["progressRef"] == a for x in logs))

    def test_default_file_import_and_catalog_reload(self):
        def raw(run, name, limit):
            self.assertEqual(run, self.run)
            return json.dumps({"catalog.json": CATALOG, "snapshot.json": SNAP}[name]).encode("utf-8-sig")
        with patch.object(progress, "_read", side_effect=raw):
            first = self.op("progress")
            self.assertFalse(self.op("progress")["changed"])
            self.assertEqual(self.op("progress-get")["snapshot"], SNAP)
            self.assertEqual(first["current"], progress.digest(SNAP))
            self.assertFalse(self.op("progress", reloadCatalog=True)["changed"])
        with patch.object(progress, "_read", return_value=b'{"turn":8,"turn":9}'):
            with self.assertRaises(ValueError):
                self.op("progress")
        self.assertEqual(self.op("progress-get")["snapshot"], SNAP)

    def test_incremental_changes_and_replay(self):
        a = self.initial()["current"]
        self.publish("first")
        cmd = dict(turn=9, tomes=[dict(id="t1", research={"add": ["s2"]}, status="completed"),
                                    dict(id="t2", researching="s3")],
                   empire=dict(picked={"add": ["p2"]}), active=dict(add=["s2"], remove=["a1"]),
                   notes={"remove": ["待观察"], "add": ["已开吟"]})
        b = self.op("progress", patch=cmd, base=a)["current"]
        self.assertFalse(self.op("progress", patch=cmd)["changed"])
        snap = self.op("progress-get")["snapshot"]
        self.assertEqual(snap["tomes"][0], dict(id="t1", status="completed", research=["s1", "s2"]))
        self.assertEqual(snap["tomes"][1]["researching"], "s3")
        self.assertEqual(snap["active"], ["s2"])
        self.assertEqual(snap["empire"], dict(picked=["p1", "p2"], available=[]))
        self.assertEqual(snap["notes"], ["已开吟"])
        with self.assertRaises(ValueError):
            self.op("progress", patch={"turn": 10}, base=a)
        c = self.op("progress", patch={"tomes": [{"id": "t2", "remove": True}]})["current"]
        self.assertNotIn(b, self.op("snapshot")["progress"]["snapshots"])
        self.assertEqual(set(self.op("snapshot")["progress"]["snapshots"]), {a, c})

    def test_atomic_publication_and_first_turn(self):
        before = self.initial()
        with self.assertRaises(ValueError):
            self.op("publish", data={"id": "no-title"}, progress={"patch": {"turn": 9}})
        with self.assertRaises(ValueError):
            self.publish("wrong-turn", 8, progress={"patch": {"turn": 9}})
        self.assertEqual(self.op("list"), [])
        self.assertEqual(self.op("progress-get")["current"], before["current"])
        item = self.publish("atomic", 9, progress={"patch": {"turn": 9}})
        self.assertEqual(item["progressRef"], self.op("progress-get")["current"])
        with self.assertRaises(ValueError):
            self.publish("atomic", 9, progress={"patch": {"turn": 10}})
        self.assertEqual(self.op("progress-get")["turn"], 9)
        self.assertNotIn("progressRef", self.publish("retrospective", 8))
        # An independent recording may begin at any positive turn.
        ref = self.op("progress", snapshot=dict(SNAP, turn=1))["current"]
        self.assertEqual(self.publish("new-campaign", 1)["progressRef"], ref)

    def test_validation_and_rollback(self):
        with self.assertRaises(ValueError):
            self.op("progress", patch={"turn": 9})
        a = self.initial()
        for payload in (
            {"patch": {"turn": True}},
            {"patch": {"active": {"add": ["missing"]}}},
            {"patch": {"tomes": [{"id": "t1", "researching": "s1"}]}},
            {"patch": {"tomes": [{"id": "t1", "status": "mystery"}]}},
            {"patch": {"tomes": [{"id": "t1"}, {"id": "t1"}]}},
            {"patch": {"active": {"add": ["s2"], "remove": ["s2"]}}},
            {"patch": {}, "snapshot": SNAP}, {"file": "../../unsafe.json"},
            {"catalog": {"a1": dict(name="test", desc="text", icon="../secret")}},
            {"catalog": {"__proto__": dict(name="test", desc="text")}},
            {"catalog": {"a1": dict(name="test", desc="text", icon="CON")}},
            {"patch": {"tome": []}}, {"patch": {"turn": 0}},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                self.op("progress", **payload)
        self.assertEqual(self.op("progress-get")["current"], a["current"])
        self.assertEqual(len(self.op("audit")), 1)

    def test_state_cache_and_room_guard(self):
        self.initial()
        status, full = self.http()
        self.assertEqual(status, 200)
        tag = full["progressTag"]
        self.assertEqual(full["progress"]["snapshots"][full["progress"]["current"]], SNAP)
        with patch.object(progress, "ids", side_effect=AssertionError("must use feed cache")):
            status, saved = self.http(tag=tag)
            self.assertEqual(status, 200)
            self.assertNotIn("progress", saved)
            self.assertTrue(saved["progressUnchanged"])
            self.assertIn("progress", self.http()[1])
        self.assertEqual(self.http(tag=tag, binding="b"*32)[0], 409)
        self.assertEqual(self.http(tag=tag, host="localhost:18770")[0], 403)
        self.assertIn("progress", self.http(tag=tag, binding=None)[1])
        self.op("progress", patch={"notes": ["变化"]})
        new = self.http(tag=tag)[1]
        self.assertNotEqual(new["progressTag"], tag)
        self.assertEqual(len(new["progress"]["snapshots"]), 1)
        self.op("progress", catalog={"a1": dict(name="修订", desc="原文")})
        edited = self.http(tag=new["progressTag"])[1]
        self.assertEqual(edited["progress"]["catalog"]["a1"]["name"], "修订")

    def test_icon_read_boundaries(self):
        self.initial()
        url = "/r/" + BINDING + "/icon/"
        with patch.object(progress, "_read") as fetch:
            for invalid in ("../s1", "%2e%2e", "%2f", "s1.png", "unlisted", "AUX", "a:b", "x"*129):
                self.assertEqual(self.http(url+invalid)[0], 404, invalid)
            self.assertEqual(self.http("/r/"+"b"*32+"/icon/s1")[0], 409)
            self.assertEqual(self.http("/icon/s1")[0], 404)
            fetch.assert_not_called()
            fetch.return_value = b"not an icon"
            self.assertEqual(self.http(url+"s1")[0], 404)
            import struct
            import zlib
            def chunk(tag, data):
                return struct.pack(">I",len(data))+tag+data+struct.pack(">I",zlib.crc32(tag+data))
            png = (progress.PNG + chunk(b"IHDR",struct.pack(">IIBBBBB",1,1,8,0,0,0,0))
                   + chunk(b"IDAT",zlib.compress(bytes(2))) + chunk(b"IEND",b""))
            fetch.return_value = png
            self.assertEqual(self.http(url+"s1"), (200, png))
            fetch.assert_called_with(self.run, "icons/s1.png", 1_048_576)
        with patch.object(Path, "resolve", side_effect=[self.run, HERE / "elsewhere.png"]), \
                patch.object(Path, "open") as opened:
            with self.assertRaises(ValueError):
                progress.icon(self.db, self.run, "s1")
            opened.assert_not_called()


if __name__ == "__main__":
    unittest.main()
