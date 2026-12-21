"""Offline PvE advice, schema compatibility and history preservation."""
import json
from pathlib import Path
import re
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from aow4_agent import lessons, GameError
from aow4_agent.pve_lessons import PVE_LESSONS


class PvELessons(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.paths = SimpleNamespace(local=self.root / ".aow4")
        self.store = self.paths.local / "lessons.json"

    def learn(self, record, replace=False):
        path = self.root / "import.json"
        path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        return lessons.learn(self.paths, path, replace=replace)

    def test_every_topic_has_a_decision_and_no_external_dependencies(self):
        catalog = lessons.catalog(self.paths)
        expected = {row["id"] for row in PVE_LESSONS}
        self.assertGreaterEqual(len(expected), 50)
        self.assertEqual(len(expected), len(PVE_LESSONS))
        self.assertEqual(len(catalog), len({r["id"] for r in catalog}))
        self.assertTrue({"reinforce", "outposts", "leader-fit", "guard.losses"}
                        <= {r["id"] for r in catalog})
        found = [r for r in catalog if r["id"] in expected]
        self.assertEqual({r["id"] for r in found}, expected)
        for item in found:
            with self.subTest(key=item["id"]):
                self.assertTrue(item["id"].startswith("pve."))
                self.assertEqual((item["source"], item["revision"]), ("builtin", 1))
                self.assertTrue({"pve", "跨局"} <= set(item["tags"]))
                self.assertGreaterEqual(len(item["checks"]), 2)
                self.assertTrue(item["counterexamples"])
                self.assertNotEqual(item["exceptions"], item["counterexamples"][0])
                self.assertFalse(item["frames"])
                intro = json.dumps(item, ensure_ascii=False)
                self.assertIsNone(re.search(
                    r"(?i)[a-z]:[\\/]|https?://|\.aow4|\.png|\.jpe?g|\.md\b|"
                    r"\bT\d{2,3}\b|海雷因|内加特|莫奈港|芬斯特丹|抛锚镇|塞夫瓦德|"
                    r"复测原始记录|下一局实战卡", intro))
                self.assertEqual(lessons.history(self.paths, item["id"]), [item])
        self.assertFalse(self.paths.local.exists())

    def test_direct_search_hits_by_screen_and_words(self):
        queries = [
            ("army", "旗帜 六人", "opening.banner"),
            ("map", "斥候 漂浮物", "opening.scout"),
            ("map", "黄金侵扰 回救", "map.infestation"),
            ("city", "研究站 林场", "city.foundation"),
            ("city", "争议 宿怨", "map.claim"),
            ("city", "第三城 增援", "city.site"),
            ("city", "奇观 学院 产能", "city.academy"),
            ("trade_routes", "商路 1/1", "city.trade"),
            ("diplomacy", "繁盛 整合", "city.fourth"),
            ("diplomacy", "耳语石 轮换", "diplomacy.stones"),
            ("diplomacy", "附庸 守城指令", "diplomacy.guard"),
            ("event", "品性 收益", "event.value"),
            ("research", "学究 知识", "research.budget"),
            ("materials", "转化循环 同名", "materials.circle"),
            ("empire", "修路 高级后勤", "empire.roads"),
            ("empire", "招英雄 帝权", "empire.hero-slot"),
            ("army", "宣战 练级 进化", "war.readiness"),
            ("map", "同名 地下王都", "war.throne"),
            ("battle", "法术干扰器 施法点", "war.jammer"),
            ("battle", "轻率突袭 禁疗", "war.siege"),
            ("battle", "自动 人数", "auto.filter"),
            ("spells", "自动施法 鼓舞颂歌", "auto.spells"),
            ("hero_skills", "巨人杀手 游侠", "hero.ranger"),
            ("hero_skills", "圣徒 神罚", "hero.saint"),
            ("hero_skills", "术士 妖术", "hero.warlock"),
            ("hero_skills", "溜走 咒刃", "hero.survival"),
            ("forge", "祭师 飞马", "hero.priest"),
            ("tactical", "占尸 冷却 行动点", "tactical.corpse"),
            ("tactical", "领袖 长存", "tactical.leader"),
            ("tactical", "临时生命 回春", "tactical.heal"),
            ("tactical", "说明 射击 超距", "tactical.preview"),
            ("battle_result", "英雄阵亡 重试", "tactical.retry"),
            ("battle_result", "被俘 溃逃 结算", "tactical.result"),
        ]
        for screen, text, suffix in queries:
            with self.subTest(screen=screen, text=text):
                result = lessons.search(self.paths, screen=screen, text=text)
                self.assertIn("pve." + suffix, [row["id"] for row in result])
        self.assertFalse(self.paths.local.exists())

    def test_original_filter_semantics_and_discovery(self):
        rows = lessons.search(self.paths, tags="ＰｖＥ", limit=50)
        self.assertEqual(len(rows), min(50, len(PVE_LESSONS)))
        self.assertTrue(all("pve" in r["tags"] for r in rows))
        self.assertEqual(rows, lessons.search(self.paths, tags="跨局", limit=50))
        self.assertEqual(lessons.search(self.paths, text="PVE.TACTICAL.CORPSE")[0]["id"],
                         "pve.tactical.corpse")
        self.assertEqual(lessons.search(self.paths, screen="trade_routes",
                                        tags="守城指令,商路")[0]["id"], "pve.city.trade")
        self.assertFalse(lessons.search(self.paths, screen="trade_routes", text="回春 占尸"))
        self.assertEqual(len(lessons.search(self.paths)), 4)
        self.assertFalse(self.paths.local.exists())

    def test_local_only_id_that_was_later_bundled_survives_unchanged(self):
        key = "pve.city.site"
        before = [r for r in lessons._BUILTINS if r["id"] != key]
        with patch.object(lessons, "_BUILTINS", before):
            record = {
                "id": key, "name": "玩家自己的选址记法", "screens": ["city"],
                "tags": ["选址"], "trigger": "开新城前", "advice": "先看退路。",
                "checks": ["查渡口。"], "evidence": "人工演练。", "exceptions": "岛屿另计。",
                "counterexamples": ["有城墙时另算。"],
            }
            self.learn(record)
            self.learn({"id": key, "expected_revision": 1, "revision_note": "第二版",
                        "counterexamples": ["换了城位。"]}, replace=True)
            old = lessons.history(self.paths, key)
        snapshot = self.store.read_bytes()
        self.assertEqual(lessons.history(self.paths, key), old)
        self.assertEqual([entry["source"] for entry in old], ["local", "local"])
        self.assertEqual(lessons.search(self.paths, text="自己的选址")[0]["revision"], 2)
        self.assertEqual(sum(row["id"] == key for row in lessons.catalog(self.paths)), 1)
        self.assertEqual(self.store.read_bytes(), snapshot)
        self.learn({"id": key, "expected_revision": 2, "revision_note": "第三版",
                    "counterexamples": ["地底出口被堵。"]}, replace=True)
        latest = lessons.history(self.paths, key)[-1]
        self.assertEqual(latest["revision"], 3)
        self.assertEqual(latest["counterexamples"],
                         ["有城墙时另算。", "换了城位。", "地底出口被堵。"])

    def test_counterexample_only_revision_preserves_both_branches(self):
        key = "pve.tactical.heal"
        initial, = lessons.history(self.paths, key)
        edit = {"id": key, "expected_revision": 1, "revision_note": "新增证据",
                "counterexamples": ["同一回合被禁疗。"]}
        self.learn(edit, replace=True)
        snapshot = self.store.read_bytes()
        original, updated = lessons.history(self.paths, key)
        self.assertEqual(original, initial)
        self.assertEqual(updated["counterexamples"],
                         initial["counterexamples"] + ["同一回合被禁疗。"])
        with self.assertRaises(GameError) as caught:
            self.learn(edit, replace=True)
        self.assertEqual(caught.exception.code, "lesson_revision")
        self.assertEqual(self.store.read_bytes(), snapshot)

    def test_guard_rows_cannot_be_shadowed_by_invalid_revision_one(self):
        original = lessons.history(self.paths, "guard.losses")[0]
        self.paths.local.mkdir()
        row = {k: v for k, v in original.items() if k != "source"}
        self.store.write_text(json.dumps({"version": 1, "history": [row]}), encoding="utf-8")
        snapshot = self.store.read_bytes()
        with self.assertRaises(GameError) as caught:
            lessons.catalog(self.paths)
        self.assertEqual(caught.exception.code, "lesson_store")
        self.assertEqual(snapshot, self.store.read_bytes())
