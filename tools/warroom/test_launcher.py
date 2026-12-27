"""Isolated, disposable campaigns. No game, browser or Internet required."""
import http.client
import json
import os
from pathlib import Path
import random
import re
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import launcher
import play
import serve


HERE = Path(__file__).resolve().parent


def free_base():
    for _ in range(50):
        base = random.randrange(25000, 54000)
        sockets = []
        try:
            for i in range(3):
                sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
                sockets.append(sock)
                sock.bind(("127.0.0.1", base+i))
            return base
        except OSError:
            continue
        finally:
            for sock in sockets:
                sock.close()
    raise RuntimeError("No three free local ports")


class FreshDirectory(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="warroom new ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()/"本地 演练"
        self.port = free_base()
        self.env = dict(os.environ, AOW4_WARROOM_HOME=str(self.root),
                        AOW4_WARROOM_PORT=str(self.port))

    def call(self, *args, payload=None, fail=False):
        src = "launcher.py" if payload is None else "operator_room.py"
        data = None if payload is None else json.dumps(payload).encode()
        command = [sys.executable, "-B", "-X", "utf8", str(HERE/src), *args]
        r = subprocess.run(command, capture_output=True, timeout=30,
                           env=self.env, input=data, cwd=HERE)
        self.assertEqual(r.returncode != 0, fail, r.stderr.decode("utf8", "replace"))
        return r.stdout.decode("utf8")

    def fetch(self, offset, path, key=None, content=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port+offset, timeout=5)
        headers = {"Sec-Fetch-Site":"same-origin"}
        if key:
            headers["X-AoW4-Room"] = key
        body = None
        if content is not None:
            headers.update({"Origin":"http://127.0.0.1:"+str(self.port+offset),
                            "Content-Type":"application/json","X-AoW4-Desk":"1"})
            body = json.dumps(content).encode()
        try:
            conn.request("GET" if content is None else "POST",path,body,headers)
            response = conn.getresponse()
            return response.status,response.read().decode("utf8")
        finally:
            conn.close()

    def test_paths(self):
        with patch.object(launcher,"ROOT",self.root):
            for name in ("","../old","a/b","..","CON","nul","com1","a"*49):
                with self.assertRaises(launcher.DeskError):
                    launcher.named_run(name)
            self.assertEqual(launcher.named_run("test-02_x"),self.root/"test-02_x")

    def test_fresh_slots_and_feedback(self):
        names = ["case-a","case-b","case-c"]
        modes = ["current","archive","feedback"]
        for i,name in enumerate(names):
            self.call("init",name,"--title","新战局 "+str(i))
            self.call(name,payload={"op":"publish","focus":True,"data":{
                "id":"road","turn":1,"title":"路线","action":"向北","why":"靠近河谷"}})
        self.assertEqual((self.root/"current.txt").read_text().strip(),names[0])
        self.assertEqual(json.loads(self.call("@",payload={"op":"list"})),[[1,"road","路线"]])
        self.call("open",names[0],"--mode","archive","--no-browser",fail=True)
        keys = []
        started = []
        try:
            for i,(name,mode) in enumerate(zip(names,modes)):
                started.append((name,mode))
                url = self.call("open",name,"--mode",mode,"--no-browser").strip()
                self.assertEqual(url,f"http://127.0.0.1:{self.port+i}/")
                self.assertEqual(self.call("status","--mode",mode).strip(),url)
                code,page = self.fetch(i,"/")
                self.assertEqual(code,200)
                keys.append(re.search(r'data-room="([0-9a-f]+)"',page)[1])
            self.call("select",names[2],fail=True)
            self.assertEqual(len(set(keys)),3)
            code,raw = self.fetch(0,"/rooms",keys[0])
            self.assertEqual(code,200)
            rooms = json.loads(raw)["rooms"]
            self.assertEqual([r["port"] for r in rooms],list(range(self.port,self.port+3)))
            self.assertTrue(all(r["available"] for r in rooms))
            self.assertEqual(self.fetch(2,"/state",keys[1])[0],409)
            note = dict(uid="memo",op="message",target="road",revision=1,kind="note",body="看看南边")
            self.assertEqual(self.fetch(1,"/submit",keys[1],note)[0],403)
            self.assertEqual(self.fetch(2,"/submit",keys[2],dict(note,kind="guide"))[0],403)
            self.assertEqual(self.fetch(2,"/submit",keys[2],note)[0],200)
            self.assertEqual(json.loads(self.call("@",payload={"op":"inbox"}))["pending"],[])
            inbox = json.loads(self.call(names[2],payload={"op":"inbox"}))
            self.assertEqual(inbox["pending"][0]["body"],note["body"])
            self.call(names[2],payload={"op":"reply","id":"memo","status":"answered","text":"南边有山。"})
        finally:
            for name,mode in reversed(started):
                if (self.root/(mode+".txt")).exists():
                    self.call("stop",name,"--mode",mode)
        self.call("select",names[1])
        self.assertEqual((self.root/"current.txt").read_text().strip(),names[1])

    def test_private_fields_and_load_boundary(self):
        run = self.root/"case"
        fid = str(time.time_ns())
        source = dict(ok=True, text="PRIVATE", image="PRIVATE.png",state={
            "turn":3,"screen":"map","raw":"PRIVATE","resources":{"gold":{"stock":8},"other":"PRIVATE"}})
        got = play.record(run,"observe",source,fid)
        path = run/"game"/"lean-log"/(got["log"]+".json")
        self.assertNotIn("PRIVATE",path.read_text("utf8"))
        self.assertFalse(got["frame"])
        self.assertEqual(serve.latest(run)["resources"]["gold"]["stock"],8)
        dest = run/"game"/"frames"/("lean-"+fid+".png")
        dest.parent.mkdir(parents=True)
        dest.touch()
        source["image"]=str(dest)
        self.assertEqual(play.record(run,"observe",source,fid)["frame"],fid)
        self.assertEqual(serve.latest(run)["frame"],fid)
        play.record(run,"load",{"ok":True},str(time.time_ns()))
        self.assertFalse(serve.latest(run))

    def test_agent_dir_mismatch(self):
        run = self.root/"new"
        self.call("init","new")
        with patch.dict(os.environ,AOW4_AGENT_DIR=str(self.root/"old"/"agent")):
            with self.assertRaises(launcher.DeskError):
                play.prepare(run)

    def test_previous_session_is_not_orphaned(self):
        self.call("init","first")
        self.call("init","second")
        session = self.root/"first"/"agent"/"session.json"
        session.parent.mkdir()
        session.write_text('{"restore_pending":true}',encoding="utf8")
        self.call("select","second",fail=True)
        self.assertEqual((self.root/"current.txt").read_text().strip(),"first")
        session.write_text('{"restore_pending":false}',encoding="utf8")
        self.call("select","second")


if __name__=="__main__":
    unittest.main()
