"""Isolated war-room contracts. Uses only temporary cli-* fixtures and loopback.

Run python -B -X utf8 tools/warroom/test_room.py -v.
No live run, driver, actual image or game installation is required.
"""
import sys
sys.dont_write_bytecode = True

import http.client
import json
import shutil
import threading
import unittest
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
TEST_ROOT = HERE
sys.path.insert(0, str(HERE))
import connect
import ledger
import operator_room
import serve


def frame(n):
    return str(1100000000000000000 + n)


class Stop(Exception):
    def __init__(self, code, message, **details):
        super().__init__(message)
        self.code = code
        self.details = details


def fake_controller():
    # Give each attachment its own class. No patched methods escape a test.
    class Controller:
        def __init__(self):
            self._view = SimpleNamespace(scene="army", turn=12)
            self.sent = []
            self.writes = []
            self.session = SimpleNamespace(data={})
            self.session.write = lambda: self.writes.append(self.session.data.copy())
            self.before_z = lambda: None

        def click(self, at, right=False):
            self.sent.append(("click", at, right))

        def key(self, name):
            self.sent.append(("key", name))

        def hover(self, at):
            self.sent.append(("hover", at))

        def zoom(self, amount):
            self.sent.append(("zoom", amount))

        def end_turn(self):
            self.session.data.setdefault("pending_turn", self._view.turn)
            self.session.data.setdefault("submission", {"offset": 7})
            self.session.write()
            self.before_z()
            self.key("z")
    return Controller


class Room(unittest.TestCase):
    def setUp(self):
        if TEST_ROOT.resolve() != TEST_ROOT:
            raise RuntimeError("Test directory must be inside this workspace")
        TEST_ROOT.mkdir(exist_ok=True)
        # Inherit the workspace ACL on Windows. TemporaryDirectory uses 0700.
        self.run_dir = TEST_ROOT / ("cli-" + uuid.uuid4().hex)
        self.run_dir.mkdir()
        self.addCleanup(self.cleanup_fixture)
        self.frames = self.run_dir / "game" / "frames"
        self.logs = self.run_dir / "game" / "lean-log"
        self.frames.mkdir(parents=True)
        self.logs.mkdir()
        self.placeholder(1)
        self.op("init")
        self.op("state", room={"online": True})
        self.item = {"id":"road", "turn":12, "title":"前往河谷", "action":"探索",
                     "why":"调查路线", "frame":frame(1), "options":["东岸","西岸"]}
        self.op("publish", data=self.item, focus=True)
        self.Controller = fake_controller()
        with patch.object(connect.atexit, "register") as register:
            connect.attach(self.run_dir, self.Controller, Stop)
            connect.attach(self.run_dir, self.Controller, Stop)
            register.assert_called_once()
        self.player = self.Controller()
        self.server = None

    def cleanup_fixture(self):
        path = self.run_dir.resolve()
        if path != self.run_dir or path.parent != TEST_ROOT or not path.name.startswith("cli-"):
            raise RuntimeError("Unexpected test location")
        shutil.rmtree(path)

    def placeholder(self, n):
        # Only existence and HTTP routing are tested. This is not a real PNG.
        (self.frames / ("lean-"+frame(n)+".png")).write_bytes(b"fixture-only")

    def receipt(self, n, turn, gold=None, verb="observe", screen="map", keep=True, reference=True):
        if keep:
            self.placeholder(n)
        state = {"screen":screen,"turn":turn}
        if gold is not None:
            state["resources"] = {"gold":{"stock":gold,"income":35},
                                  "mana":{"stock":11,"income":5},"knowledge":22}
        doc = {"argv":[verb], "data":{"ok":True, "state":state}}
        if reference:
            doc["data"]["image"] = "game/frames/lean-"+frame(n)+".png"
        path = self.logs / (frame(n+100)+".json")
        path.write_text(ledger.encode(doc), encoding="utf8")

    def op(self, op, **kw):
        return operator_room.handle(self.run_dir, {"op":op,**kw})

    def submit(self, payload):
        with ledger.transaction(self.run_dir) as c:
            return ledger.submit(c,self.run_dir,payload)

    @staticmethod
    def message(uid="g1", **kw):
        return {"uid":uid,"op":"message","target":"road","kind":"guide",
                "revision":1,"body":"先查地形",**kw}

    def control(self, mode, version, uid=None):
        return self.submit({"uid":uid or f"ctrl{version}", "op":"control",
                            "mode":mode,"version":version})

    def test_followup_keeps_answer_and_original_position(self):
        self.submit(self.message(kind="ask",frame=frame(1),pin=[.7,.2]))
        for text in ["先探路","已完成"]:
            self.op("reply",id="g1",status="answered",text=text)
        self.op("update",data={"id":"road","result":"已经抵达"})
        self.op("state",room={"online":False})
        self.payload=self.message("a2",kind="note",body="先看另一岸呢？",replyTo="g1",replyIndex=0)
        self.assertEqual(self.submit(self.payload),self.submit(self.payload))
        self.op("reply",id="a2",status="answered",text="也行")
        self.submit(self.message("a3",kind="ask",replyTo="a2",replyIndex=0))
        messages=self.op("snapshot")["messages"]
        self.assertEqual(len(messages),3)
        self.assertEqual(messages[1]["quote"],"先探路")
        self.assertEqual(messages[2]["quote"],"也行")
        self.assertEqual(messages[2]["pin"],[.7,.2])
        self.assertTrue(all(m["pins"]==[[.7,.2]] for m in messages))
        self.assertEqual(messages[2]["rootId"],"g1")
        self.assertEqual(messages[2]["frame"],frame(1))
        self.assertEqual(messages[2]["revision"],1)

    def test_followup_does_not_cross_decisions_or_issue_commands(self):
        self.submit(self.message(kind="ask"))
        self.op("reply",id="g1",status="answered",text="已看")
        self.op("publish",data={**self.item,"id":"road2"})
        request=self.message("a2",kind="ask",replyTo="g1",replyIndex=0)
        for kw in [{"target":"road2"},{"kind":"guide"},{"replyTo":"no"},
                   {"replyIndex":-1},{"replyIndex":1},{"replyIndex":False}]:
            with self.assertRaises(ValueError):
                self.submit({**request,**kw})
        self.assertEqual(len(self.op("snapshot")["messages"]),1)

    def test_http_unanswered_chain_stays_in_inbox(self):
        self.start_http()
        self.assertTrue(self.request()[1]["features"]["messageFollowup"])
        self.submit(self.message(body="原指导",frame=frame(1),pin=[.2,.6]))
        for key,parent,text in (("a1","g1","第一条补充"),("a2","a1","第二条补充"),
                                ("a3","g1","另一条补充")):
            req=self.message(key,kind="ask",body=text,replyTo=parent,replySource="message")
            status,ack,_=self.request("/submit",req)
            self.assertEqual(status,200)
            self.assertEqual(self.request("/submit",req)[:2],(status,ack))
            self.assertEqual(self.request("/submit",dict(req,body="尝试覆盖"))[0],409)
        inbox={m["id"]:m for m in self.op("inbox")["pending"]}
        self.assertEqual(set(inbox),{"g1","a1","a2","a3"})
        self.assertTrue(all(m["status"]=="new" and not m["replies"] for m in inbox.values()))
        self.assertEqual(inbox["g1"]["body"],"原指导")
        self.assertEqual(inbox["a2"]["quote"],"第一条补充")
        self.assertEqual(inbox["a3"]["quote"],"原指导")
        self.assertEqual(inbox["a2"]["rootId"],"g1")
        self.assertEqual(inbox["a2"]["pin"],[.2,.6])
        self.assertEqual(inbox["a2"]["frame"],frame(1))
        self.assertNotIn("replyIndex",inbox["a2"])
        self.op("reply",id="a1",status="answered",text="仅答复一条补充")
        self.assertEqual({m["id"] for m in self.op("inbox")["pending"]},{"g1","a2","a3"})
        self.blocked(lambda:self.player.key("a"))
        self.op("reply",id="g1",status="seen")
        self.player.key("a")

    def test_operator_answer_while_writing_does_not_redirect_a_supplement(self):
        self.submit(self.message(kind="ask",body="先问一句"))
        req=self.message("a1",kind="ask",replyTo="g1",replySource="message",body="再补充")
        self.op("reply",id="g1",status="answered",text="打字时收到的回复")
        self.op("update",data={"id":"road","result":"已完成"})
        self.op("state",room={"online":False})
        self.submit(req)
        self.submit(self.message("a2",kind="ask",replyTo="g1",replyIndex=0))
        self.op("reply",id="a1",status="answered",text="答复补充")
        self.submit(self.message("a3",kind="ask",replyTo="a1",replyIndex=0))
        msgs={m["id"]:m for m in self.op("snapshot")["messages"]}
        self.assertEqual(msgs["a1"]["quote"],"先问一句")
        self.assertEqual(msgs["a1"]["replySource"],"message")
        self.assertEqual(msgs["a1"]["revision"],1)
        self.assertEqual(msgs["a2"]["quote"],"打字时收到的回复")
        self.assertEqual(msgs["a3"]["rootId"],"g1")
        self.assertEqual(msgs["a3"]["quote"],"答复补充")

    def test_unanswered_reference_rejects_mixed_or_invalid_targets(self):
        self.submit(self.message(kind="ask"))
        self.op("publish",data={**self.item,"id":"road2"})
        req=self.message("extra",kind="ask",replySource="message",replyTo="g1")
        for changes in ({"replyIndex":None},{"replyIndex":0},{"replySource":"other"},
                        {"replySource":"answer"},{"replyTo":"missing"},{"target":"road2"},
                        {"kind":"guide"},{"kind":"choice","body":"东岸"}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.submit({**req,**changes})
        with self.assertRaises(ValueError):
            self.submit(self.message("extra",kind="ask",replySource="message"))
        # Imported records can lack a request fingerprint. Their IDs remain reserved.
        with ledger.transaction(self.run_dir) as c:
            ledger.storeitem(c,"messages",{**ledger.readitem(c,"messages","g1"),"id":"imported"})
        with self.assertRaises(ValueError):
            self.submit({**req,"uid":"imported","body":"替换"})
        self.assertEqual(len(self.op("inbox")["pending"]),2)

    def blocked(self, invoke, phase=None):
        before = list(self.player.sent)
        with self.assertRaises(Stop) as exc:
            invoke()
        self.assertEqual(exc.exception.code, "desk_hold")
        if phase:
            self.assertEqual(exc.exception.details["phase"], phase)
        self.assertEqual(self.player.sent, before)

    def start_http(self):
        self.server = serve.Server(self.run_dir,0)
        self.assertEqual(self.server.server_address[0],"127.0.0.1")
        self.host = f"127.0.0.1:{self.server.server_port}"
        thread = threading.Thread(target=self.server.serve_forever,
                                  kwargs={"poll_interval":.01}, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(thread.join,2)
        self.addCleanup(self.server.shutdown)

    def request(self, url="/state", data=None, *, headers=None, method=None, extra=()):
        body = data if isinstance(data,bytes) else ledger.encode(data).encode() if data is not None else b""
        cmd = method or ("POST" if data is not None else "GET")
        h = {"Host":self.host,"Sec-Fetch-Site":"same-origin"}
        if cmd=="POST":
            h.update({"Origin":"http://"+self.host,"X-AoW4-Desk":"1","X-AoW4-Room":self.server.binding,
                      "Content-Type":"application/json","Content-Length":str(len(body))})
        h.update(headers or {})
        client = http.client.HTTPConnection("127.0.0.1", self.server.server_port, timeout=3)
        try:
            client.putrequest(cmd,url,skip_host=True,skip_accept_encoding=True)
            for k,v in [*h.items(),*extra]:
                if v is not None:
                    client.putheader(k,v)
            client.endheaders(body)
            answer = client.getresponse()
            content = answer.read()
            if answer.getheader("Content-Type","").startswith("application/json") and content:
                content = json.loads(content)
            return answer.status,content,answer.headers
        finally:
            client.close()

    def test_origin_host_and_content_boundaries(self):
        self.start_http()
        status,doc,h = self.request()
        self.assertEqual(status,200)
        self.assertEqual(doc["room"]["current"],"road")
        self.assertEqual(h["Cache-Control"],"no-store")
        self.assertEqual(h["X-Frame-Options"],"DENY")
        self.assertEqual(h["Cross-Origin-Resource-Policy"],"same-origin")
        self.assertEqual(self.request("/health")[1]["id"],self.server.identifier)
        self.assertEqual(self.request(headers={"Host":"localhost"})[0],403)
        self.assertEqual(self.request(extra=[("Host",self.host)])[0],403)
        self.assertEqual(self.request(headers={"Sec-Fetch-Site":"cross-site"})[0],403)
        self.assertEqual(self.request("/desk/room.sqlite3")[0],404)
        for override in ({"Origin":None},{"Origin":"null"},{"Origin":"http://localhost"},
                         {"X-AoW4-Desk":None},{"Content-Type":"text/plain"},
                         {"Sec-Fetch-Site":"cross-site"},{"Sec-Fetch-Site":"same-site"}):
            with self.subTest(override=override):
                self.assertEqual(self.request("/submit",self.message(),headers=override)[0],403)
        self.assertFalse(self.op("inbox")["pending"])

    def test_legacy_stale_or_duplicate_room_headers_cannot_submit(self):
        self.start_http()
        key = self.server.binding
        html = self.request("/")[1].decode()
        self.assertIn('data-room="'+key+'"',html)
        self.assertIn('data-archive="false"',html)
        self.assertIn('type="module" src="/desk.js"',html)
        code=self.request("/desk.js")[1].decode()
        self.assertIn("imagePrefix+encodeURIComponent",code)
        self.assertIn("X-AoW4-Room",code)
        self.assertEqual(self.request("/session.css")[0],200)
        for other in (None, "0000"*8):
            headers={"X-AoW4-Room":other,"Sec-Fetch-Mode":"cors"}
            self.assertEqual(self.request(headers=headers)[0],409)
            for data in (self.message(), {"uid":"hold1","op":"control","mode":"now","version":0}):
                status, answer, _=self.request("/submit",data,headers=headers)
                self.assertEqual((status,answer["code"]),(409,"room_changed"))
        self.assertEqual(self.request("/submit",self.message(),extra=[("X-AoW4-Room",key)])[0],409)
        self.assertFalse(self.op("inbox")["pending"])
        self.assertEqual(self.request()[1]["control"]["mode"],"free")
        self.assertEqual(self.request(headers={"X-AoW4-Room":key,"Sec-Fetch-Mode":"cors"})[0],200)
        self.assertEqual(self.request("/r/"+"0"*32+"/image/"+frame(1)+"/full")[0],409)
        self.assertEqual(self.request("/r/"+key+"/image/"+frame(1)+"/full")[0],200)

    def test_http_rejects_bad_bodies_and_operator_commands(self):
        self.start_http()
        self.assertEqual(self.request("/submit",b"{bad")[0],400)
        self.assertEqual(self.request("/submit",b" "*16401)[0],413)
        self.assertEqual(self.request("/submit",self.message(),headers={"Content-Length":None})[0],409)
        self.assertEqual(self.request("/submit",self.message(),extra=[("Content-Length","2")])[0],409)
        self.assertEqual(self.request("/submit",self.message(),extra=[("Transfer-Encoding","chunked")])[0],409)
        self.assertEqual(self.request("/state",self.message())[0],404)
        for op in ("publish","update","load","reply","init","click"):
            with self.subTest(op=op):
                self.assertEqual(self.request("/submit",{"uid":"test","op":op})[0],409)
        self.assertEqual(len(self.op("snapshot")["items"]),1)
        self.assertFalse(self.op("inbox")["pending"])

    def test_http_duplicate_and_changed_retry(self):
        self.start_http()
        payload = self.message()
        status,first,_ = self.request("/submit",payload)
        self.assertEqual(status,200)
        seq = self.request()[1]["seq"]
        retried = dict(reversed(list(payload.items())))
        self.assertEqual(self.request("/submit",retried)[:2],(200,first))
        self.assertEqual(self.request("/submit",self.message(body="改道"))[0],409)
        doc = self.request()[1]
        self.assertEqual(doc["seq"],seq)
        self.assertEqual([m["id"] for m in doc["messages"]],["g1"])
        self.blocked(lambda:self.player.key("k"))
        self.op("reply",id="g1",status="seen")
        self.assertEqual(self.request("/submit",payload)[:2],(200,first))
        self.player.key("k")
        self.assertEqual(self.request()[1]["messages"][0]["status"],"seen")

    def test_concurrent_retries_are_serialized(self):
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(self.submit,[self.message()]*6))
        self.assertTrue(all(x==results[0] for x in results))
        audit = self.op("audit")
        self.assertEqual(sum(e["kind"]=="message" for e in audit),1)
        self.assertEqual(len(self.op("snapshot")["messages"]),1)

    def test_awaiting_guide_blocks_commands_not_inspection(self):
        self.submit(self.message("ask",kind="ask"))
        self.submit(self.message("vote",kind="choice",body="西岸"))
        self.player.key("a")
        self.submit(self.message())
        self.blocked(lambda:self.player.click((7,8),right=True))
        self.blocked(lambda:self.player.key("b"))
        self.blocked(self.player.end_turn)
        self.assertEqual(self.player.writes,[])
        self.player.hover((2,4))
        self.player.zoom(1)
        self.assertEqual(self.player.sent,[("key","a"),("hover",(2,4)),("zoom",1)])
        self.op("reply",id="g1",status="seen")
        self.player.key("b")
        self.assertEqual(self.op("snapshot")["lastInput"]["action"],"input")
        with self.assertRaises(ValueError):
            self.op("reply",id="g1",status="done",text="")
        self.op("reply",id="g1",status="done",text="已检查")
        self.assertNotIn("g1",[m["id"] for m in self.op("inbox")["pending"]])

    def test_confirmation_after_parking(self):
        self.op("control",mode="turn",version=0)
        self.player._desk_last_view=SimpleNamespace(scene="confirm_turn",turn=12)
        self.player._view=None
        self.blocked(lambda:self.player.click((766,488)),"turn")
        self.assertEqual(self.player.sent,[])

    def test_immediate_pause_and_stale_release(self):
        self.start_http()
        req = {"uid":"pause","op":"control","mode":"now","version":0}
        status,first,_ = self.request("/submit",req)
        self.assertEqual(status,200)
        self.blocked(lambda:self.player.key("a"),"input")
        self.player.hover((7,3))
        self.player.zoom(-2)
        self.assertEqual(self.request("/submit",req)[:2],(200,first))
        state = self.request()[1]["control"]
        self.assertEqual((state["mode"],state["requested"],state["version"]),("held","now",2))
        self.blocked(lambda:self.player.click((7,8)))
        self.assertEqual(self.op("snapshot")["control"],state)
        for mode,ver in (("free",1),("free",True),("turn",2)):
            self.assertEqual(self.request("/submit",dict(req,uid="stale",mode=mode,version=ver))[0],409)
        free = dict(req,uid="resume",mode="free",version=2)
        self.assertEqual(self.request("/submit",free)[0],200)
        self.player.key("a")
        self.assertEqual(self.op("snapshot")["control"]["mode"],"free")

    def test_turn_and_confirmation_stops(self):
        self.control("turn",0)
        self.player.click((30,42))
        self.player.key("n")
        self.blocked(self.player.end_turn,"turn")
        self.assertEqual(self.player.session.data,{})
        self.assertEqual(self.player.writes,[])
        self.control("free",2)
        self.control("turn",3)
        self.blocked(lambda:self.player.key("Z"),"turn")
        self.control("free",5)
        self.control("turn",6)
        self.player._view.scene = "confirm_turn"
        self.blocked(lambda:self.player.click((20,32)),"turn")
        self.assertEqual(self.op("snapshot")["control"]["scene"],"confirm_turn")

    def test_battle_stop_can_be_released(self):
        self.control("battle",0)
        self.player.click((1,4))
        self.player._view.scene = "battle"
        self.blocked(lambda:self.player.click((2,8)),"battle")
        state = self.op("inbox")["control"]
        self.assertEqual((state["turn"],state["scene"],state["requested"]),(12,"battle","battle"))
        self.control("free",state["version"])
        self.player.click((2,8))
        self.assertEqual(len(self.player.sent),2)

    def test_resuming_does_not_clear_unseen_guidance(self):
        self.control("now",0)
        self.submit(self.message("first"))
        self.submit(self.message("second"))
        self.blocked(lambda:self.player.click((1,4)))
        self.control("free",2)
        self.op("reply",id="first",status="seen")
        self.blocked(lambda:self.player.key("a"))
        self.op("reply",id="second",status="seen")
        self.player.key("a")
        self.assertEqual(self.player.sent,[("key","a")])

    def test_turn_stop_between_marker_and_key(self):
        self.player.before_z = lambda:self.control("turn",0)
        self.blocked(self.player.end_turn,"turn")
        self.assertEqual(self.player.session.data,{})
        self.assertEqual(len(self.player.writes),2)
        self.assertEqual(self.player.writes[0]["pending_turn"],12)
        self.assertFalse(self.player._desk_fresh_turn)
        self.control("free",2)
        self.player.before_z = lambda:None
        self.player.end_turn()
        self.assertEqual(self.player.sent,[("key","z")])

    def test_existing_turn_receipt_is_never_erased(self):
        data = {"pending_turn":11,"submission":{"id":"already-sent","offset":9}}
        self.player.session.data.update(data)
        self.player.before_z = lambda:self.submit(self.message())
        self.blocked(self.player.end_turn)
        self.assertEqual(self.player.session.data,data)

    def test_disabled_and_unavailable_ledger(self):
        empty = self.run_dir / "isolated"
        ctrl = fake_controller()
        connect.attach(empty,ctrl,Stop)
        self.assertFalse(hasattr(ctrl,"_room_run"))
        (empty/"desk").mkdir(parents=True)
        (empty/"desk"/"enabled").touch()
        with self.assertRaises(RuntimeError):
            connect.attach(empty,ctrl,Stop)
        with patch.object(connect,"transaction",side_effect=OSError("unavailable")):
            with self.assertRaises(Stop) as exc:
                self.player.key("a")
        self.assertEqual(exc.exception.code,"desk_unavailable")
        self.assertFalse(self.player.sent)

    def test_stale_focus_revision_choice_and_finished_decision(self):
        self.assertEqual(self.op("publish",data=self.item)["revision"],1)
        self.op("update",data={"id":"road","action":"改道上山","options":["山道"]})
        for payload in (self.message(), self.message("vote",kind="choice",body="西岸",revision=2)):
            with self.assertRaises(ValueError):
                self.submit(payload)
        self.op("publish",data=dict(self.item,id="next",turn=13),focus=True)
        with self.assertRaises(ValueError):
            self.submit(self.message(revision=2))
        self.op("update",data={"id":"next","result":"已完成"})
        with self.assertRaises(ValueError):
            self.submit(self.message(target="next",revision=2))
        self.op("state",room={"online":False})
        with self.assertRaises(ValueError):
            self.control("now",0)
        self.assertEqual(self.submit(self.message("note",kind="review"))["status"],"new")
        self.assertEqual(self.control("free",0)["mode"],"free")
        self.player.key("k")

    def test_guide_revision_must_be_integer(self):
        for kind in ("guide","choice"):
            for index,value in enumerate((True,1.0,None,"1")):
                with self.subTest(kind=kind,value=value):
                    with self.assertRaises(ValueError):
                        self.submit(self.message(kind+str(index),kind=kind,body="东岸",revision=value))

    def test_decision_import_rolls_back_on_bad_frame(self):
        path = self.run_dir / "mock-decisions.json"
        path.write_text(ledger.encode([dict(self.item,id="valid"),
                                      dict(self.item,id="invalid",frame=frame(300))]),encoding="utf8")
        with self.assertRaises(FileNotFoundError):
            self.op("load",file=str(path))
        self.assertEqual([it[1] for it in self.op("list")],["road"])

    def test_message_pin_and_frozen_live_frame(self):
        self.start_http()
        self.receipt(2,12,330)
        live = self.request()[1]["live"]
        self.assertEqual(live["frame"],frame(2))
        for v in ([-.1,0],[0,1.1],[True,0],[.3],[.1,.2,.4],"x"):
            with self.subTest(pin=v):
                self.assertEqual(self.request("/submit",self.message(frame=frame(1),pin=v))[0],409)
        self.assertEqual(self.request("/submit",self.message(pin=[.25,.5]))[0],409)
        msg = self.message(frame=frame(2),pin=[.25,.5],kind="ask")
        self.assertEqual(self.request("/submit",msg)[0],409)
        for bad in ("fake","..",frame(9)):
            self.assertEqual(self.request(f"/image/{bad}/full")[0],404)
        status,marker,_ = self.request("/image/"+frame(2)+"/full")
        self.assertEqual((status,marker),(200,b"fixture-only"))
        self.receipt(3,12,290)
        self.server.feed.last = -100
        self.assertEqual(self.request()[1]["live"]["frame"],frame(3))
        self.assertEqual(self.request("/submit",msg)[0],200)
        posted = self.request()[1]["messages"][0]
        self.assertEqual((posted["frame"],posted["pin"]),(frame(2),[.25,.5]))
        self.assertEqual(posted["pins"],[[.25,.5]])

    def test_http_ordered_pins_and_compatibility(self):
        self.start_http()
        self.assertIs(self.request()[1]["features"]["multiPin"],True)
        # Entries A and Z have the same location. Preserve both and their order.
        pins=[[0,1]]+[[1,i/23] for i in range(24)]+[[0,1]]
        msg=self.message("many",kind="ask",frame=frame(1),pins=pins)
        first=self.request("/submit",msg)[:2]
        self.assertEqual(first[0],200)
        self.assertEqual(self.request("/submit",msg)[:2],first)
        self.assertEqual(self.request("/submit",dict(msg,pins=pins[::-1]))[0],409)
        for uid,coords in (("empty",dict(pins=[])),("legacy",dict(pin=None)),
                           ("both",dict(pin=None,pins=[])),("neither",{}),
                           ("same",dict(frame=frame(1),pin=[0.,1.],pins=pins))):
            self.assertEqual(self.request("/submit",self.message(uid,kind="ask",**coords))[0],200)
        got={m["id"]:m for m in self.request()[1]["messages"]}
        self.assertEqual(len(got),6)
        for uid in ("many","same"):
            self.assertEqual((got[uid]["pins"],got[uid]["pin"]),(pins,pins[0]))
        for uid in ("empty","legacy","both","neither"):
            self.assertEqual((got[uid]["pins"],got[uid]["pin"]),([],None))

    def test_http_invalid_pins_do_not_reserve_uid(self):
        self.start_http()
        msg=self.message("retry",kind="ask",frame=frame(1),pins=[[1,0]])
        wrong=[[[1,0]]*27,None,False,"x",{"x":1},[1,0],[[]],[[0]],[[0,1,0]],[[1,"0"]],
               [[1,0],None],[[1,0],[1,False]],[[True,0]],[[1,1.01]],[[0,-.01]],
               [[10**400,0]],[[float("nan"),0]],[[1,float("inf")]],[[0,float("-inf")]]]
        cases=[dict(pins=x) for x in wrong]+[dict(pin=v) for v in (None,[0,0],[True,False])]
        cases.extend([dict(pin=[1,0],pins=[]),dict(frame=""),dict(frame=frame(99))])
        for changes in cases:
            with self.subTest(payload=changes):
                # Pass raw JSON so non-finite numbers reach the handler.
                data=json.dumps(dict(msg,**changes)).encode()
                self.assertEqual(self.request("/submit",data)[0],409)
        self.assertFalse(self.request()[1]["messages"])
        self.assertEqual(self.request("/submit",msg)[0],200)

    def test_multiple_pins_followups_and_retired_legacy_context(self):
        pins=[[.12,.01],[1,0],[.7,.45]]
        self.submit(self.message(kind="ask",frame=frame(1),pins=pins))
        self.op("reply",id="g1",status="answered",text="看过三个位置")
        self.submit(self.message("answer",kind="ask",replyTo="g1",replyIndex=0))
        more=self.message("more",kind="note",replyTo="answer",replySource="message")
        self.submit(dict(more,pins=[]))
        self.placeholder(2)
        self.op("update",data={"id":"road","after":frame(2)})
        for change in (dict(kind="guide"),dict(kind="choice"),dict(pins=pins),
                       dict(frame=frame(2),pins=pins),dict(op="control",mode="now",version=0)):
            with self.assertRaises(ValueError):
                self.submit(dict(more,uid="other",**change))
        self.submit(dict(more,uid="other",frame=frame(1),pins=[[.4,.2]]))
        with ledger.transaction(self.run_dir) as c:
            legacy=ledger.readitem(c,"messages","g1")
            del legacy["pins"]
            legacy.update(id="old",frame=frame(99))
            ledger.storeitem(c,"messages",legacy)
        self.submit(dict(more,uid="inherited",replyTo="old"))
        state=self.op("snapshot")
        self.assertEqual(state["control"]["version"],0)
        got={m["id"]:m for m in state["messages"]}
        for uid in ("g1","answer","more"):
            self.assertEqual((got[uid]["frame"],got[uid]["pin"],got[uid]["pins"]),
                             (frame(1),pins[0],pins))
        self.assertEqual(got["other"]["pins"],[[.4,.2]])
        self.assertNotIn("pins",got["old"])
        self.assertEqual(got["inherited"]["pins"],[pins[0]])
        self.assertEqual(got["inherited"]["frame"],frame(99))

    def test_feed_refreshes_only_finished_evidence(self):
        feed = serve.Feed(self.run_dir)
        self.receipt(10,12,200)
        with patch.object(serve.time,"monotonic",return_value=40):
            first = feed.get()
            self.receipt(11,12,99)
            self.assertEqual(feed.get()["live"],first["live"])
        self.receipt(12,13,31,keep=False)
        (self.logs/(frame(115)+".json")).write_bytes(b'{"argv":')
        with patch.object(serve.time,"monotonic",return_value=43):
            newer = feed.get()
        self.assertEqual(newer["live"]["frame"],frame(11))
        self.assertEqual(newer["chart"][-1]["gold"],99)
        self.assertEqual(first["live"]["resources"]["gold"]["stock"],200)
        self.placeholder(12)
        with patch.object(serve.time,"monotonic",return_value=46):
            self.assertEqual(feed.get()["live"]["frame"],frame(12))

    def test_reload_does_not_mix_discarded_resources(self):
        self.receipt(11,58,920)
        self.receipt(12,57,None,verb="load")
        live = serve.latest(self.run_dir)
        self.assertEqual((live["turn"],live["frame"]),(57,frame(12)))
        self.assertFalse((live.get("resources") or {}).get("gold"))
        self.receipt(13,57,391)
        self.assertEqual(serve.latest(self.run_dir)["resources"]["gold"]["stock"],391)
        # Even a same-turn load invalidates stock from the previous branch.
        self.receipt(14,57,None,verb="load")
        self.receipt(15,57,None,screen="army")
        self.assertFalse(serve.latest(self.run_dir).get("resources"))
        self.receipt(16,57,175)
        self.receipt(17,57,None,screen="army")
        self.assertEqual(serve.latest(self.run_dir)["resources"]["gold"]["stock"],175)

    def test_reload_without_evidence_invalidates_live_cache(self):
        feed = serve.Feed(self.run_dir)
        for n,reference in ((20,True),(30,False)):
            with self.subTest(reference=reference):
                self.receipt(n,58,920)
                feed.last = -100
                self.assertEqual(feed.get()["live"]["turn"],58)
                self.receipt(n+1,57,verb="load",keep=False,reference=reference)
                feed.last = -100
                self.assertFalse(feed.get()["live"].get("frame"))
                self.receipt(n+2,57,391)
                feed.last = -100
                self.assertEqual(feed.get()["live"]["frame"],frame(n+2))


if __name__=="__main__":
    unittest.main()
