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
        self.assertGreaterEqual(len(expected), 62)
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

    def test_campaign_review_decisions_are_useful_without_old_saves(self):
        queries = [
            ("diplomacy", "争斗 求和 栅墙", "opening.ransom", "仍差 4"),
            ("city", "延后并省 酒馆", "city.stability", "每省减 5"),
            ("army", "开图 水兵 解雇", "opening.trim", "一名快斥候"),
            ("hero", "副英雄 精英派", "hero.presets", "招募总督＋死骑"),
            ("city", "切换总督 募役", "city.draft", "初始军阶"),
            ("empire", "先到先得 精华提取", "empire.windows", "叛变大师"),
            ("army", "混编 练级 黄金奇观", "army.training", "四强兵"),
            ("army", "九本魔典 两路进攻", "war.transition", "只作经济对照"),
            ("battle_result", "自动复活 英雄复活", "auto.resurgence", "从不"),
            ("forge", "熔炼 军队休整", "forge.budget", "空栏"),
            ("forge", "治疗魔杖 高度警觉", "forge.kit", "邪恶杀手"),
            ("forge", "勇士 骑枪", "forge.lance", "尚未同档验证"),
            ("hero_skills", "妖术契约 生命转移", "hero.warlock", "再生攻击"),
        ]
        for screen, text, suffix, detail in queries:
            with self.subTest(text=text):
                rows = lessons.search(self.paths, screen=screen, text=text, limit=1)
                self.assertEqual([row["id"] for row in rows], ["pve." + suffix])
                row = rows[0]
                self.assertIn(detail, " ".join([row["advice"], row["evidence"], *row["checks"]]))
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

    def test_comparisons_are_discoverable_from_a_clean_profile(self):
        queries = [
            ("city", "首枪", "opening.core"),
            ("recruitment", "银弹 30回合", "opening.core"),
            ("city", "首枪 前40知识", "opening.core"),
            ("construction", "首都三级", "opening.core"),
            ("city", "首都三级 首枪", "opening.core"),
            ("recruitment", "首位银弹", "opening.core"),
            ("army", "蟹", "opening.core"),
            ("army", "银弹 蟹 输出", "opening.core"),
            ("tome", "纯蟹 魔典", "research.delivery"),
            ("unit_enchant", "风暴蟹 攻击附魔", "research.delivery"),
            ("knowledge", "前40知识", "city.research"),
            ("research", "前40回合 知识", "city.research"),
            ("recruitment", "科研节奏 主力出城", "research.budget"),
            ("reward", "奇观 市政厅", "city.academy"),
            ("tactical", "海战 聚阵", "auto.handoff"),
            ("battle", "纯法师 守阵", "tactical.hold"),
            ("battle_result", "1HP 连战", "tactical.result"),
            ("battle_result", "纯法师 1HP", "tactical.result"),
            ("battle_result", "进化 重打", "tactical.retry"),
            ("tactical", "海战 行动点 回执", "tactical.preview"),
            ("diplomacy", "附庸 攻城 宣战", "war.readiness"),
            ("map", "战地要塞 宗主", "war.readiness"),
            ("city", "海上研究站 稳定", "city.foundation"),
            ("city", "购买行省 研究站", "city.research"),
            ("diplomacy", "第三站 附庸", "city.research"),
            ("construction", "学者行会 急造 研究缺口", "research.budget"),
            ("spells", "强化思维 翻页", "research.delivery"),
            ("city", "强化思维 稳定度", "research.delivery"),
            ("diplomacy", "知识贸易 合作", "city.trade"),
            ("diplomacy", "守城 准备期", "diplomacy.guard"),
            ("research", "神秘先知 冷却", "opening.merchant"),
            ("cities", "第四城 哨站", "city.fourth"),
        ]
        for screen, text, suffix in queries:
            with self.subTest(screen=screen, text=text):
                found = lessons.search(self.paths, screen=screen, text=text)
                self.assertTrue(found)
                self.assertEqual(found[0]["id"], "pve." + suffix)
                self.assertEqual(found[0]["source"], "builtin")
        self.assertFalse(self.paths.local.exists())

    def test_opening_queries_distinguish_output_from_research(self):
        for tag in ("首枪", "首都三级", "蟹", "银弹射手"):
            with self.subTest(tag=tag):
                self.assertEqual(lessons.search(self.paths, tags=tag)[0]["id"],
                                 "pve.opening.core")
        by_text = [r["id"] for r in lessons.search(self.paths, text="蟹")]
        self.assertIn("crab-supply", by_text)
        self.assertIn("pve.opening.core", by_text)
        core, = lessons.history(self.paths, "pve.opening.core")
        self.assertIn("第 30 回合左右定下兵城", core["advice"])
        self.assertIn("第 40 回合左右首枪出营", core["advice"])
        self.assertIn("换阵容", core["advice"])
        self.assertNotIn("高价兵要付 280", core["evidence"])
        self.assertIn("pve.city.research",
                      [r["id"] for r in lessons.search(self.paths, tags="前40知识")])
        self.assertFalse(self.paths.local.exists())

    def test_comparison_evidence_keeps_costs_and_outcomes_separate(self):
        cases = {
            "opening.core": ("280 金赶工首都行会大厅", "140 金排银弹", "202 金",
                             "25 回合首战", "58 回合", "7 回合"),
            "auto.handoff": ("1408", "645", "未到位", "交接时机"),
            "tactical.hold": ("法师", "第三轮", "第二轮", "1/90"),
            "tactical.result": ("未判定", "848", "1/90", "16/130"),
            "city.research": ("155", "126", "518", "40 帝权", "转移", "105", "120", "397", "417"),
            "research.budget": ("262", "243", "263", "326"),
            "research.delivery": ("准备", "428", "448", "135", "127", "80 法力"),
            "war.readiness": ("中立", "宗主", "宣战"),
        }
        for suffix, facts in cases.items():
            with self.subTest(key=suffix):
                entry, = lessons.history(self.paths, "pve." + suffix)
                for fact in facts:
                    self.assertIn(fact, entry["evidence"])
        self.assertFalse(self.paths.local.exists())

    def test_field_risks_are_retrievable_without_a_profile(self):
        cases = (
            ("army", "围城小队 反扑", "war.siege"),
            ("map", "围城反扑", "war.siege"),
            ("map", "城防归零 解围撤离", "war.siege"),
            ("battle", "反扑 追击", "war.siege"),
            ("city", "空城 栅墙", "war.frontier"),
            ("construction", "城防落成 守军", "war.frontier"),
            ("cities", "易手 城市列表", "war.frontier"),
            ("map", "友军分兵 互援", "hero.split"),
            ("battle", "支援范围 过夜", "hero.split"),
            ("battle_result", "战后 地形伤害", "tactical.result"),
            ("army", "战后地形持续伤害", "tactical.result"),
            ("army", "活体森林 负再生", "tactical.result"),
            ("map", "强行军 单选", "empire.roads"),
            ("empire", "强行军 脱险", "empire.roads"),
            ("army", "单人强行军", "empire.roads"),
            ("map", "强行军脱险", "empire.roads"),
            ("tactical", "领袖 溜走 补刀", "tactical.leader"),
            ("tactical", "宇宙救援 被贴", "tactical.unpin"),
            ("hero_skills", "宇宙救援 控制区", "tactical.unpin"),
            ("battle", "外围 援军 改接战", "auto.handoff"),
            ("city", "海上研究站 移出", "city.research"),
            ("knowledge", "文化交流者 知识", "city.research"),
            ("research", "中后期 知识掉队", "research.budget"),
            ("recruitment", "首枪 急募", "opening.core"),
        )
        for screen, text, suffix in cases:
            with self.subTest(screen=screen, text=text):
                first = lessons.search(self.paths, screen=screen, text=text, limit=1)
                self.assertEqual([r["id"] for r in first], ["pve." + suffix])
        self.assertFalse(self.paths.local.exists())

    def test_field_evidence_reports_survival_and_failures_separately(self):
        cases = {
            "war.siege": ("860", "1119", "追上", "脱险", "城防已有 30"),
            "tactical.result": ("1/105", "−5", "墓穴", "再生为 0"),
            "empire.roads": ("175 帝权", "60 法力", "实扣 10", "生命仍为 1"),
            "tactical.leader": ("溜走", "37/90", "全灭"),
            "tactical.unpin": ("宇宙救援", "31 血", "41 血", "仍败"),
            "city.research": ("570", "文化交流者", "582", "移出"),
        }
        for suffix, facts in cases.items():
            with self.subTest(key=suffix):
                item, = lessons.history(self.paths, "pve." + suffix)
                for fact in facts:
                    self.assertIn(fact, item["evidence"])
        self.assertFalse(self.paths.local.exists())

    def test_control_and_siege_queries_from_a_clean_profile(self):
        cases = (
            ("battle", "奇观 换装 同战力", "auto.filter"),
            ("forge", "等战力 换装", "auto.filter"),
            ("battle_result", "银弹 补员成本", "tactical.retry"),
            ("recruitment", "银弹 急募 报价", "tactical.retry"),
            ("army", "战后分队 单人队", "tactical.result"),
            ("tactical", "牵制 保护英雄", "tactical.wing"),
            ("tactical", "反击 拦截", "tactical.wing"),
            ("hero_skills", "协同指挥 再动", "tactical.unpin"),
            ("tactical", "协同指挥 银弹射击", "tactical.unpin"),
            ("tactical", "挟持气旋 行动点", "tactical.unpin"),
            ("tactical", "离身 侧射", "tactical.unpin"),
            ("tactical", "屹立 转火", "tactical.leader"),
            ("tactical", "领袖 旗标消失", "tactical.leader"),
            ("tactical", "红旗 误伤", "tactical.preview"),
            ("targeting", "友军 支配", "tactical.preview"),
            ("battle", "奇观 控人", "wonders.stack"),
            ("tactical", "掌控守卫 思维控制", "wonders.stack"),
            ("targeting", "逆转魔杖 解控", "wonders.stack"),
            ("event", "黄金奇观 黑暗低语", "wonders.stack"),
            ("diplomacy", "平息宿怨 冷却", "war.readiness"),
            ("audience", "宣战正当性 赔偿过错", "war.readiness"),
            ("map", "偿还宿怨 攻城", "war.readiness"),
            ("targeting", "法术干扰器 目标无效", "war.jammer"),
            ("army", "风怒者 占领", "war.jammer"),
            ("spells", "干扰提示 掠夺", "war.jammer"),
            ("construction", "急造栅墙 守城", "war.frontier"),
            ("battle", "守军出击 交轮反扑", "war.siege"),
        )
        for screen, text, suffix in cases:
            with self.subTest(screen=screen, text=text):
                result = lessons.search(self.paths, screen=screen, text=text, limit=1)
                self.assertEqual([r["id"] for r in result], ["pve." + suffix])
        self.assertFalse(self.paths.local.exists())

    def test_control_and_siege_evidence_preserves_limits(self):
        cases = {
            "auto.filter": ("1587 对 1540", "每套只试一次", "获胜", "落败"),
            "tactical.retry": ("264 金未付", "114 金", "254 金", "394 金", "508 金", "固定维护费"),
            "tactical.result": ("32 人", "1/170", "1/200"),
            "tactical.wing": ("至少损四人", "80 降到 33", "11 血"),
            "tactical.unpin": ("19/80", "协同指挥", "恢复 3 点行动", "57", "不能预设昏厥"),
            "tactical.leader": ("屹立", "1/115", "无法据此区分"),
            "tactical.preview": ("68/105", "111/115", "仍可受令"),
            "wonders.stack": ("103 帝权", "昏厥一轮", "下轮仍受控", "解控效果未证实"),
            "war.readiness": ("−7", "240 金", "17", "80 金", "25", "五回合冷却", "未扣款"),
            "war.jammer": ("一只风怒者", "未下令掠夺", "目标无效仍在", "未验证成功施放"),
            "war.frontier": ("104 金", "20 城防", "首自动仍败"),
            "war.siege": ("4960 对 3526", "4960 对 5081", "损七人"),
        }
        for key, clues in cases.items():
            with self.subTest(key=key):
                entry, = lessons.history(self.paths, "pve." + key)
                for clue in clues:
                    self.assertIn(clue, entry["evidence"])
        self.assertFalse(self.paths.local.exists())

    def test_first_shooter_and_research_queries_use_the_offline_index(self):
        cases = (
            ("map", "T30 银弹", "opening.core"),
            ("city", "速三级厅 首枪", "opening.core"),
            ("city", "行会大厅 7人口", "city.foundation"),
            ("construction", "三级厅 10人口 促建", "city.foundation"),
            ("construction", "行会大厅 人口门槛", "city.foundation"),
            ("construction", "市政厅 巫师塔 行会大厅", "research.tower"),
            ("spells", "狂热劳力 石匠屋", "city.academy"),
            ("city", "三级厅 产能收入", "city.academy"),
            ("targeting", "狂热劳力 食物", "city.academy"),
            ("reward", "学院 奇观", "city.academy"),
            ("army", "前排 输出 攻击附魔", "opening.core"),
            ("recruitment", "银弹 铁匠铺 急募", "opening.core"),
            ("recruitment", "银弹 慢练", "opening.core"),
            ("recruitment", "首枪 缺金 缺法", "opening.core"),
            ("recruitment", "生产口粮 银弹", "opening.core"),
            ("knowledge", "T40 知识", "city.research"),
            ("knowledge", "前40知识 首枪", "opening.core"),
            ("research", "知识收入 开火", "city.research"),
            ("tome", "纯蟹 魔典", "research.delivery"),
        )
        for screen, text, suffix in cases:
            with self.subTest(screen=screen, text=text):
                first = lessons.search(self.paths, screen=screen, text=text, limit=1)
                self.assertEqual([r["id"] for r in first], ["pve." + suffix])
        self.assertFalse(self.paths.local.exists())

    def test_early_hall_does_not_turn_a_quote_into_a_requirement_or_a_battle(self):
        cases = {
            "city.foundation": ("10 人口", "促建条件", "7 人口", "400 金", "未测最低人口"),
            "city.academy": ("75 产能", "45 法力", "少 20 食物", "405 产能", "180", "均未支付"),
            "opening.core": ("27 募役", "9 轮", "440 金", "580 金", "85/85", "没参加", "次轮才花 100 金",
                             "正常训练", "费用与工期"),
            "city.research": ("同一开局", "108", "123、126", "108、112", "累计研究", "155 与 125"),
        }
        for suffix, phrases in cases.items():
            with self.subTest(suffix=suffix):
                row, = lessons.history(self.paths, "pve." + suffix)
                for fact in phrases:
                    self.assertIn(fact, row["evidence"])
        first, = lessons.history(self.paths, "pve.opening.core")
        self.assertIn("会师", first["advice"])
        self.assertIn("铁匠铺", " ".join(first["checks"]))
        self.assertIn("缺金或缺法", " ".join(first["checks"]))
        city, = lessons.history(self.paths, "pve.city.research")
        self.assertIn("关键科技", city["advice"])
        self.assertIn("提前投入", city["advice"])
        self.assertFalse(self.paths.local.exists())

    def test_replay_turns_have_searchable_decisions(self):
        cases = (
            ("army", "首枪 首战", "opening.core"),
            ("recruitment", "银弹 正常训练 募役", "opening.core"),
            ("event", "XP 进化", "opening.banner"),
            ("army", "新募 风暴符文蟹", "opening.banner"),
            ("reward", "募役奖励 市政厅", "event.value"),
            ("research", "神秘先知 结转", "opening.merchant"),
            ("knowledge", "第二单 研究溢出", "opening.merchant"),
            ("map", "补兵 自动移动", "empire.roads"),
            ("army", "补兵 脱节", "empire.roads"),
            ("battle", "低风险 左损", "auto.filter"),
            ("tactical", "黄金侵扰 变形术", "auto.handoff"),
            ("battle_result", "十一对十 回春", "auto.handoff"),
            ("targeting", "猎物刻记 瓦解防御", "tactical.preview"),
            ("tactical", "猎物刻记 射程", "tactical.preview"),
        )
        for screen, text, key in cases:
            with self.subTest(screen=screen, text=text):
                row, = lessons.search(self.paths, screen=screen, text=text, limit=1)
                self.assertEqual(row["id"], "pve." + key)
        self.assertFalse(self.paths.local.exists())

    def test_replay_evidence_keeps_timing_and_result_limits(self):
        cases = {
            "opening.core": ("第 29 回合", "第 61 回合", "没核到是否开火", "第 32 回合自然出营",
                             "第 38 回合出营", "仍未入场"),
            "opening.banner": ("234 金", "祭司同队", "0/100", "其他参战队"),
            "event.value": ("346 募役", "一级厅", "6 级到 7 级"),
            "opening.merchant": ("剩 2 轮", "450 法力", "600 研究", "缺 373", "227/400"),
            "empire.roads": ("266 对 305", "两死零杀", "没有进攻", "未验证必有增援"),
            "auto.filter": ("5 场左侧零损", "6 场有损", "1 场损失未核", "不能据此"),
            "auto.handoff": ("1593 对 1280", "66%", "十一人全活", "65 法力", "不能假设"),
            "tactical.preview": ("超出射程", "75 到 106", "预览 100%", "仍败", "固定增伤"),
        }
        for key, facts in cases.items():
            with self.subTest(key=key):
                row, = lessons.history(self.paths, "pve." + key)
                for fact in facts:
                    self.assertIn(fact, row["evidence"])
        self.assertFalse(self.paths.local.exists())

    def test_solo_clearing_and_outnumbered_queries_match_the_decision_screen(self):
        cases = (
            ("map", "单英雄清野", "auto.filter"),
            ("army", "战力预览", "auto.filter"),
            ("battle", "战斗战力预览", "auto.filter"),
            ("battle", "自动风险", "auto.filter"),
            ("battle", "少打多", "auto.filter"),
            ("tactical", "少打多", "tactical.wing"),
            ("tactical", "以少打多", "tactical.wing"),
        )
        for screen, term, key in cases:
            for field in ("text", "tags"):
                with self.subTest(screen=screen, term=term, field=field):
                    row, = lessons.search(self.paths, screen=screen, limit=1, **{field: term})
                    self.assertEqual(row["id"], "pve." + key)
        for screen, words, suffix in (
            ("army", "单英雄清野 悬停", "auto.filter"),
            ("battle", "战斗战力预览 少打多", "auto.filter"),
            ("battle", "自动风险 不判", "auto.filter"),
            ("tactical", "少打多 收翼", "tactical.wing"),
        ):
            row, = lessons.search(self.paths, screen=screen, text=words, limit=1)
            self.assertEqual(row["id"], "pve." + suffix)
        self.assertFalse(self.paths.local.exists())

    def test_solo_encounter_keeps_hover_preview_and_outcomes_separate(self):
        row, = lessons.search(self.paths, screen="battle", text="单英雄清野", limit=1)
        self.assertIn("参战人数", row["advice"])
        checks = " ".join(row["checks"])
        for term in ("增援是否到场", "退出", "不判", "不能当作安全信号"):
            self.assertIn(term, checks)
        proof = row["evidence"]
        self.assertIn("未核实 75", proof)
        self.assertIn("无法单独归因", proof)
        self.assertIn("1 对 5、216 对 355，允许施法，首自动战败，英雄阵亡", proof)
        self.assertIn("7 对 5、1313 对 355，关闭施法，首自动获胜，左侧零阵亡", proof)
        self.assertIn("6 对 8、1408 对 645 的稳妥战斗，首自动胜但左损 1", proof)
        self.assertFalse(self.paths.local.exists())

    def test_cross_campaign_screens_separate_projects_and_battle_choices(self):
        queries = (
            ("tome", "修道院", "city.academy"),
            ("construction", "行省特改", "city.academy"),
            ("city", "冥想喷泉", "city.academy"),
            ("map", "行省迁移", "research.budget"),
            ("knowledge", "全局净增", "research.budget"),
            ("unit_enchant", "流星灌注", "empire.mana"),
            ("battle_result", "开法未施法", "auto.spells"),
            ("battle", "法师之厄", "war.jammer"),
            ("battle", "反魔法吐息", "wonders.stack"),
            ("event", "破碎残桩", "wonders.stack"),
        )
        for screen, term, key in queries:
            for field in ("text", "tags"):
                with self.subTest(screen=screen, query=term, field=field):
                    row, = lessons.search(self.paths, screen=screen, limit=1, **{field: term})
                    self.assertEqual(row["id"], "pve." + key)
        for screen, phrase, key in (
            ("tome", "修道院 研究解锁", "city.academy"),
            ("construction", "行省特改 冥想喷泉", "city.academy"),
            ("map", "行省迁移 全局净增", "research.budget"),
            ("army", "流星灌注 机动", "empire.mana"),
            ("battle", "破碎残桩 反魔法吐息", "wonders.stack"),
        ):
            row, = lessons.search(self.paths, screen=screen, text=phrase, limit=1)
            self.assertEqual(row["id"], "pve." + key)
        self.assertFalse(self.paths.local.exists())

    def test_building_costs_migration_and_spell_costs_keep_their_own_units(self):
        rows = {r["id"]: r for r in lessons.catalog(self.paths)}
        facts = {
            "city.academy": ("研究尚需三轮", "行省修道院", "60 金", "50 金排城内修道院",
                             "550 金", "200 金", "180 法力", "974 到 1034", "146 到 186",
                             "预览合计加 73", "756 到 772", "850 到 867"),
            "research.budget": ("将从前者移出", "没有第二份新增", "150 帝权", "仍为 634",
                                "810 到 850", "才到 867", "966 加文化交流者 8", "1026 加 8"),
            "empire.mana": ("两件闲装", "168", "只剩 8", "177 到 164", "52 到 32"),
            "auto.spells": ("172 条动作", "79 个可读样点", "另两处缺字"),
            "war.jammer": ("法师之厄", "50、60", "25、30", "30、45"),
            "wonders.stack": ("1165 对 1488", "1473 对 1488", "1596 对 1498",
                              "不能推算胜率", "第四轮交自动", "仍有 1 血", "无法判定"),
        }
        for key, terms in facts.items():
            row = rows["pve." + key]
            for term in terms:
                with self.subTest(key=key, term=term):
                    self.assertIn(term, row["evidence"])
        self.assertFalse(self.paths.local.exists())
