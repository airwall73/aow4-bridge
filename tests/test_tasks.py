"""Plans, dependency recovery and order boundaries, with no game or real input."""
import copy
import json
from pathlib import Path
import sys
import unittest
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]
from aow4_agent import GameError, field, skills, tasks
from aow4_agent.arguments import parse
from aow4_agent.cli import execute
from aow4_agent.control import Controller

BATTLE = {"left": "海雷因", "right": "蜘蛛", "left_units": 8, "right_units": 5,
          "left_power": 871, "right_power": 300}
MOVE = {"x": 350, "y": 242, "width": 951, "strength": 258, "movement": 12}
GUN = {"city": "黄金之门", "item": "银弹射手", "max_gold": 140, "reserve": 250}


def step(name, skill="reserve", deps=None, **args):
    if not args and skill == "reserve":
        args = dict(gold=100, mana=50, imperium=50)
    return {"id": name, "skill": skill, "requires": deps or [], "args": args}


def plan(*steps, turn=23):
    return dict(version=1, id="trial", goal="验证本回合意图", steps=list(steps),
                **({"turn": turn} if turn is not None else {}))


class Fake:
    def __init__(self, paths):
        self.session = SimpleNamespace(paths=paths, data={"id": "test", "revision": 0})
        self.window = SimpleNamespace(size=(1902, 1233))
        self.before_order = None
        self.receipts = []
        self.fast_panels = False
        self.sent = False
        self.guard = "A"
        self.view = self
        self.scene, self.turn = "map", 23
        self.hud = {k: {"stock": 400} for k in ("gold", "mana", "imperium")}
        self.army = {"movement": 12, "strength": 258}
        self.city = {"name": "黄金之门", "unit": "生产口粮", "building": "生产货品"}
        self.choices = [{"name": "银弹射手", "index": 1, "dimmed": False, "gold": 140, "at": [650, 720]}]
        self.spending = 0
        self.times = {"survey": 0, "battle": 0, "move": 0, "enchant": 0, "research": 0}
        self.battle = {**BATTLE, "stage": "preview"}
        self.enchantment = {"spell": "赏金猎人令状", "upkeep_text": "维持 8"}
        self.research_now = {"active": False}
        self.interrupt = None
        self.new_screen = None

    def check(self, guard=None, turn=None, screen=None):
        if guard and self.guard != guard:
            raise GameError("stale", "guard changed")
        if screen and self.scene != screen:
            raise GameError("wrong_screen", "screen changed")
        if turn is not None and self.turn != turn:
            raise GameError("wrong_turn", "turn changed")

    def require(self, *screens):
        if self.scene not in screens:
            raise GameError("wrong_screen", "unexpected screen")

    def refresh(self):
        if self.new_screen:
            self.scene, self.new_screen = self.new_screen, None
        return self

    def select(self, panel, name):
        self.scene = "city"

    def open_panel(self, panel):
        self.scene = panel

    def describe(self):
        return {"screen": self.scene, "city": self.city, "battle": self.battle, "turn": self.turn}

    def back(self):
        self.scene = "city" if self.scene in {"construction", "recruitment"} else "map"

    def overview(self):
        self.times["survey"] += 1
        return dict(cities=[{"name": self.city["name"], "at": [19, 27]}], armies=[self.army])

    def production(self, units, name=None):
        if name is None:
            self.scene = "recruitment" if units else "construction"
            return
        self.before_order()
        self.spending += 1
        if self.interrupt == "crash":
            raise KeyboardInterrupt()
        cost = self.choices[0]["gold"]
        self.city["unit" if units else "building"] = name
        self.hud["gold"]["stock"] -= cost
        if self.interrupt == "timeout":
            raise GameError("unconfirmed", "no receipt")
        self.receipts.append({"id": 10, "action": "TBuildUnitAction"})
        if self.interrupt == "receipt":
            raise GameError("timeout", "after receipt")

    def movement(self, x, y, expect):
        if self.interrupt == "missing":
            raise GameError("target_mismatch", "unknown terrain", order_sent=False)
        self.before_order()
        self.times["move"] += 1
        self.receipts.append({"id": 12, "action": "TStackSetPathAction"})
        self.scene = "trespass"

    def combat(self, decision):
        self.before_order()
        self.times["battle"] += 1
        self.scene = "battle_result"
        self.battle.update(stage="result", left_losses=0, right_losses=5, right_power=0)

    def research_info(self):
        return self.research_now

    def research(self, item):
        self.before_order()
        self.times["research"] += 1
        self.research_now = {"active": True, "name": item}
        self.receipts.append({"id": 1, "action": "TPlayerGridResearchAction"})
        return {"research": self.research_now}

    def choose_label(self, label):
        return SimpleNamespace(point=[100, 100])

    def click(self, *a, **kw):
        self.times["enchant"] += 1
        self.scene = "unit_enchant_result"
        if self.interrupt:
            raise GameError("timeout", "slow animation")

    def wait_for(self, pred, **kwargs):
        if not pred(self):
            raise GameError("timeout", "animation")


class Plans(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.paths = SimpleNamespace(local=Path(tmp.name))
        self.c = Fake(self.paths)
        self.gun = plan(step("unit", "queue-unit", **GUN))

    def run_task(self, obj):
        return tasks.begin(self.c, obj, "A")["task"]

    def status(self):
        return tasks.summary(tasks.load(self.paths, "trial"))

    def fail(self, call, code):
        with self.assertRaises(GameError) as err:
            call()
        self.assertEqual(err.exception.code, code)
        return err.exception

    def test_all_steps_checked_before_any_input(self):
        for s in (step("invalid", "click", x=10), step("bad", "queue-unit", **{**GUN, "item": "２"}),
                  step("bad", "queue-unit", **{**GUN, "max_gold": True}), step("second", "end-turn"),
                  step("bad", "queue-unit", **{**GUN, "extra": "ignored"})):
            self.fail(lambda: self.run_task(plan(step("first", "survey"), s)), "invalid_plan")
        self.assertFalse(tasks.recent(self.paths))
        self.assertEqual(self.c.times["survey"], 0)

    def test_schema_cycles_duplicates_and_unknown_deps(self):
        for bad in [plan(), plan(step("a"), step("a")), plan(step("a", deps=["b"])),
                    plan(step("a", deps=["b"]), step("b", deps=["a"])),
                    plan(step("m", "move-order", **MOVE), step("c")),
                    plan(step("a", "queue-unit", **GUN), step("b", "queue-unit", **GUN)),
                    plan(step("a"), turn=None), {**self.gun, "id": "../x"},
                    {**self.gun, "exec": "123"}, plan(step("check", "auto-battle", **BATTLE)),
                    plan(*[step(f"a{i}") for i in range(13)])]:
            self.fail(lambda: tasks.validate(bad), "invalid_plan")

    def test_readonly_plan_from_examples(self):
        for example in ("turn-audit.json", "recruit.json"):
            q = parse(["task", "plan", str(ROOT / "examples" / example)])
            self.assertTrue(execute(q, self.paths)["offline"])
        self.assertFalse(tasks.recent(self.paths))

    def test_order_guard_required_and_stale(self):
        self.fail(lambda: tasks.begin(self.c, self.gun), "guard_required")
        self.fail(lambda: tasks.begin(self.c, self.gun, "B"), "stale")
        self.assertEqual(self.c.spending, 0)

    def test_out_of_order_review_resumes_only_unfinished(self):
        q = plan(step("budget", deps=["see"]), step("see", "review", ["scout"], question="确认领地"),
                 step("scout", "survey"))
        a = self.run_task(q)
        self.assertEqual((a["completed"], a["phase"]), (["scout"], "review"))
        self.fail(lambda: tasks.resume(self.c, "trial", "A", "wrong", "检查过"), "invalid_plan")
        self.fail(lambda: tasks.resume(self.c, "trial", "A"), "invalid_plan")
        b = tasks.resume(self.c, "trial", "A", "see", "尚未越境。")["task"]
        self.assertEqual(b["completed"], ["scout", "see", "budget"])
        self.assertEqual(b["phase"], "complete")
        self.assertEqual(self.c.times["survey"], 1)
        self.fail(lambda: tasks.resume(self.c, "trial", "A"), "task_closed")
        self.fail(lambda: self.run_task(q), "task_exists")

    def test_decision_interrupts_between_nodes(self):
        self.c.new_screen = "event"
        self.fail(lambda: self.run_task(plan(step("stock"), step("unit", "queue-unit", ["stock"], **GUN))),
                  "task_interrupted")
        self.assertEqual(self.status()["phase"], "blocked")
        self.assertEqual(self.status()["completed"], ["stock"])
        self.assertEqual(self.c.spending, 0)
        self.c.scene = "map"
        self.assertEqual(tasks.resume(self.c, "trial", "A")["task"]["phase"], "complete")
        self.assertEqual(self.c.spending, 1)

    def test_world_pending_and_turn_fences(self):
        self.c.session.data["pending_turn"] = 23
        self.fail(lambda: self.run_task(self.gun), "pending_turn")
        self.c.session.data.pop("pending_turn")
        self.c.turn = 24
        self.fail(lambda: self.run_task(self.gun), "wrong_turn")
        self.c.turn = 23
        self.c.hud["gold"]["stock"] = 350
        self.fail(lambda: self.run_task(self.gun), "task_interrupted")
        self.c.session.data["world_epoch"] = 3
        self.fail(lambda: tasks.resume(self.c, "trial", "A"), "wrong_world")
        self.assertEqual(self.c.spending, 0)

    def test_status_offline_and_abandon(self):
        self.c.city["name"] = None
        self.fail(lambda: self.run_task(self.gun), "task_interrupted")
        a = execute(parse(["task", "status", "trial"]), self.paths)
        self.assertEqual(a["task"]["blocker"]["code"], "wrong_city")
        b = tasks.abandon(self.paths, "trial", "设定错误")
        self.assertEqual(b["task"]["phase"], "abandoned")
        self.fail(lambda: tasks.resume(self.c, "trial", "A"), "task_closed")
        self.assertEqual(self.c.spending, 0)

    def test_no_order_when_busy_wrong_or_unknown(self):
        for k, value in [("unit", "闪电符文蟹"), ("unit", None), ("name", "莫奈港")]:
            with self.subTest(value=value):
                c = Fake(self.paths)
                c.city[k] = value
                with self.assertRaises(GameError):
                    skills.execute(c, self.gun["steps"][0], 23)
                self.assertEqual(c.spending, 0)

    def test_no_order_when_overprice_or_disabled(self):
        for k, value in [("gold", 155), ("gold", None), ("dimmed", True)]:
            c = Fake(self.paths)
            c.choices[0][k] = value
            with self.assertRaises(GameError):
                skills.execute(c, self.gun["steps"][0], 23)
            self.assertEqual(c.spending, 0)

    def test_target_already_current(self):
        self.c.city["unit"] = "银弹射手"
        a = self.run_task(self.gun)
        self.assertEqual(a["evidence"][0]["result"]["verification"], "already_current")
        self.assertEqual(self.c.spending, 0)

    def test_verified_queue_and_stale_reuse(self):
        a = self.run_task(self.gun)
        self.assertEqual(a["evidence"][0]["result"]["gold_spent"], 140)
        self.assertEqual(a["evidence"][0]["receipts"][0]["id"], 10)
        self.assertIsNone(self.c.before_order)
        self.assertFalse(self.c.fast_panels)
        self.fail(lambda: self.run_task(self.gun), "task_exists")
        self.assertEqual(self.c.spending, 1)

    def test_loss_after_receipt_can_reconcile(self):
        self.c.interrupt = "receipt"
        self.fail(lambda: self.run_task(self.gun), "task_interrupted")
        a = self.status()
        self.assertEqual(a["phase"], "uncertain")
        self.assertEqual(a["intent"]["receipts"][0]["id"], 10)
        self.c.scene = "map"
        b = tasks.resume(self.c, "trial", "A")["task"]
        self.assertEqual(b["phase"], "complete")
        self.assertTrue(b["evidence"][0]["result"]["reconciled"])
        self.assertEqual(self.c.spending, 1)

    def test_process_exit_after_intent_never_replays(self):
        self.c.interrupt = "crash"
        with self.assertRaises(KeyboardInterrupt):
            self.run_task(self.gun)
        self.assertEqual(self.status()["phase"], "inflight")
        self.c.interrupt, self.c.scene = None, "map"
        self.fail(lambda: tasks.resume(self.c, "trial", "A"), "task_interrupted")
        self.assertEqual(self.status()["phase"], "uncertain")
        self.fail(lambda: tasks.resume(self.c, "trial", "A", "unit", "猜测未提交"), "not_review")
        self.assertEqual(self.c.spending, 1)

    def test_target_timeout_after_order_without_receipt(self):
        self.c.interrupt = "timeout"
        self.fail(lambda: self.run_task(self.gun), "task_interrupted")
        self.assertFalse(self.status()["retry_order"])
        self.c.scene = "map"
        b = tasks.resume(self.c, "trial", "A")["task"]
        self.assertEqual(b["phase"], "complete")
        self.assertEqual(self.c.spending, 1)

    def test_research_and_spells(self):
        a = self.run_task(plan(step("tech", "pick-research", item="罪责"),
                               step("book", "inspect-spells", ["tech"])))
        self.assertEqual(a["phase"], "complete")
        self.assertEqual(self.c.times["research"], 1)

    def test_move_trespass_receipt_is_not_arrival(self):
        self.c.scene = "army"
        a = self.run_task(plan(step("coast", "move-order", **MOVE)))
        self.assertEqual(a["phase"], "review")
        self.assertIsNone(a["blocker"]["arrived"])
        self.assertEqual(a["intent"]["receipts"][0]["id"], 12)
        self.fail(lambda: tasks.resume(self.c, "trial", "A", "coast", "取消"), "wrong_screen")
        self.c.scene = "army"
        b = tasks.resume(self.c, "trial", "A", "coast", "已取消，未越境")["task"]
        self.assertEqual(b["phase"], "reviewed")
        self.assertEqual(self.c.times["move"], 1)
        self.assertFalse(b["completed"])

    def test_battle_mismatch_stops_before_automatic(self):
        self.c.turn, self.c.scene = None, "battle"
        self.c.battle["left_units"] = 6
        self.fail(lambda: self.run_task(plan(step("fight", "auto-battle", **BATTLE), turn=None)),
                  "task_interrupted")
        self.assertEqual(self.c.times["battle"], 0)
        self.assertEqual(self.status()["blocker"]["code"], "battle_mismatch")

    def test_battle_never_auto_accepts(self):
        self.c.turn, self.c.scene = None, "battle"
        result = self.run_task(plan(step("fight", "auto-battle", **BATTLE), turn=None))
        self.assertEqual(result["phase"], "complete")
        self.assertFalse(result["evidence"][0]["result"]["accepted"])
        self.assertEqual(self.c.scene, "battle_result")

    def test_cast_timeout_read_result_only(self):
        self.c.turn, self.c.scene = None, "unit_enchant"
        self.c.interrupt = "timeout"
        s = step("cast", "apply-enchantment", item="赏金猎人令状", upkeep="维持 8")
        self.fail(lambda: self.run_task(plan(s, turn=None)), "task_interrupted")
        self.assertEqual(self.status()["phase"], "uncertain")
        result = tasks.resume(self.c, "trial", "A")["task"]
        self.assertEqual(result["phase"], "complete")
        self.assertEqual(self.c.times["enchant"], 1)
        self.assertEqual(self.c.scene, "unit_enchant_result")

    def test_changed_checkpoint_rejected(self):
        self.run_task(self.gun)
        a = tasks.load(self.paths, "trial")
        a["plan"]["steps"][0]["args"]["city"] = "别处"
        tasks.save(self.paths, a)
        self.fail(self.status, "invalid_plan")

    def test_guarded_input_advances_world_boundary(self):
        c = Controller(self.c.session, None)
        self.c.session.write = lambda: None
        c._view = SimpleNamespace(scene="map")
        before = field.world(self.c.session)
        c._input()
        self.assertEqual(before, field.world(self.c.session))
        c._view = SimpleNamespace(scene="load")
        c._input()
        self.assertNotEqual(before, field.world(self.c.session))

    def test_bounded_stale_memory_not_authorization(self):
        state = {"screen": "map", "turn": 23, "guard": "Z", "text": ["X"] * 2000}
        session = self.c.session
        field.remember(session, state, {"cities": [{"name": "莫奈港", "at": [30, 30]}] * 50})
        report = field.context(self.paths, state, session)
        self.assertNotIn("text", report["state"])
        self.assertEqual(report["last_seen"]["cities"]["count"], 50)
        self.assertNotIn("at", report["last_seen"]["cities"]["value"][0])
        for turn in (20, 27):
            self.assertNotIn("last_seen", field.context(self.paths, {**state, "turn": turn}, session))
        session.data["id"] = "new"
        self.assertNotIn("last_seen", field.context(self.paths, state, session))

    def test_offline_drops_tokens_and_duplicate_fields(self):
        path = self.paths.local / "state.json"
        path.write_text('{"state":{"screen":"trespass","guard":"A","text":[]}}', "utf-8")
        result = execute(parse(["turn", "--from-json", str(path)]), self.paths)
        self.assertNotIn("guard", result["state"])
        self.assertEqual(result["related"][0]["id"], "guard.trespass")
        path.write_text('{"a":1,"a":2}', "utf-8")
        self.fail(lambda: field.read_file(path), "invalid_json")


if __name__ == "__main__":
    unittest.main()
