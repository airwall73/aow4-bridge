"""Offline tests. The only path the notebook can see is the test's temporary folder."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from aow4_agent import GameError, lessons


def example(**extra):
    return {
        "id": "practice.snow",
        "name": "雪地演习",
        "screens": ["tactical"],
        "tags": ["flank", "预览"],
        "trigger": "准备让近战部队侧击。",
        "advice": "核实攻击预览和攻击后停留位置。",
        "checks": ["复核目标名称。", "查看预览的反击次数。"],
        "evidence": "合成测试样例，第 1 轮。该样例不代表实测。",
        "exceptions": "目标被其他部队消灭后需重选。",
        "frames": ["preview_01.png"],
        **extra,
    }


class LessonTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.input = self.root / "import.json"
        self.paths = SimpleNamespace(local=self.root / "local")
        self.store = self.paths.local / "lessons.json"
        self.pending = self.paths.local / "lessons.json.pending"

    def learn(self, data, replace=False):
        self.input.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
        return lessons.learn(self.paths, self.input, replace)

    def ids(self, **filters):
        return [row["id"] for row in lessons.search(self.paths, **filters)]

    def error(self, code, fn, *args, **kwargs):
        with self.assertRaises(GameError) as result:
            fn(*args, **kwargs)
        self.assertEqual(result.exception.code, code)
        json.dumps(result.exception.payload())

    def test_read_only_detached_catalog(self):
        rows = lessons.catalog(self.paths)
        self.assertEqual(len(rows), len({row["id"] for row in rows}))
        for row in rows:
            self.assertEqual((row["source"], row["revision"]), ("builtin", 1))
            for field in ("id", "name", "tags", "screens", "checks", "trigger", "advice",
                          "evidence", "exceptions"):
                self.assertTrue(row[field], field)
            if row["id"].startswith("pve."):
                # General advice has text evidence, no invented image labels.
                self.assertEqual(row["frames"], [])
                self.assertTrue(row["counterexamples"])
            else:
                self.assertTrue(row["frames"])
            self.assertNotIn("latest.png", row["frames"])
        rows[0]["checks"].clear()
        self.assertTrue(lessons.catalog(self.paths)[0]["checks"])
        self.assertEqual(lessons.history(self.paths, "missing"), [])
        self.assertFalse(self.paths.local.exists())

    def test_evidence_filters(self):
        self.assertEqual(self.ids(screen="trespass"), ["guard.trespass"])
        self.assertEqual(self.ids(screen="battle", tags="poison"), ["focus-fire"])
        self.assertEqual(self.ids(screen="battle", text="援军 923"), ["reinforce"])
        self.assertEqual(self.ids(screen="city", text="并省 18"), ["province-cost"])
        self.assertEqual(self.ids(screen="tactical", text="技能栏 t4rd7b.png"),
                         ["tactics.hard.t04.slot-shift"])
        rows = lessons.search(self.paths, screen="tactical", tags=["手战"], limit=50)
        hard = [r for r in rows if r["id"].startswith("tactics.hard.t04.")]
        self.assertEqual(len(hard), 4)
        self.assertTrue(all("主局困难" in row["evidence"] for row in hard))
        self.assertFalse(self.paths.local.exists())

    def test_search_order_and_case(self):
        self.learn([example(id="x.wild", screens=["*"]), example(id="x.one", tags=["flank"]),
                    example(id="x.two")])
        self.assertEqual(self.ids(screen="tactical", tags="FLANK, 预览", text="雪地 侧击"),
                         ["x.two", "x.one", "x.wild"])
        self.assertEqual(self.ids(screen="map", tags=["FlAnK"], limit=1), ["x.wild"])
        self.assertEqual(self.ids(screen="map", tags="flank", text="没出现过的词"), [])
        self.assertEqual(self.ids(text=".*"), [])
        self.assertEqual(len(self.ids()), 4)
        self.assertEqual(self.ids(screen="tactical", limit=2), ["x.one", "x.two"])

    def test_field_cases_are_found_by_context_without_power_cutoffs(self):
        guards = lessons.search(self.paths, screen="army", tags=["隐身"], text="法力点 魔法材料")
        self.assertEqual([r["id"] for r in guards], ["tactics.hard.t28.hidden-guards"])
        self.assertIn("经验假设", guards[0]["exceptions"])
        self.assertIn("第 1929 行", guards[0]["evidence"])
        self.assertIn("t28pearl.png", guards[0]["frames"])
        self.assertEqual(self.ids(screen="event", text="援军 品性"),
                         ["tactics.hard.t25.reinforcements"])
        self.assertEqual(self.ids(screen="tactical_retreat", text="拾取 侵扰 自动探索"),
                         ["tactics.hard.t25.ambush"])
        self.assertEqual(self.ids(screen="battle", text="巨网 蜘蛛"),
                         ["tactics.brutal.t02.contact"])

    def test_previously_imported_encounter_wins_without_rewriting_history(self):
        key = "tactics.hard.t25.ambush"
        with patch.object(lessons, "_BUILTINS", [r for r in lessons._BUILTINS if r["id"] != key]):
            self.learn(example(id=key, screens=["army"], name="我的路线"))
            self.learn(example(id=key, screens=["army"], name="补充路线", expected_revision=1,
                               revision_note="保留一条修订"), replace=True)
        before = self.store.read_bytes()
        rows = lessons.history(self.paths, key)
        self.assertEqual([(r["revision"], r["name"]) for r in rows], [(1, "我的路线"), (2, "补充路线")])
        self.assertEqual(self.store.read_bytes(), before)
        self.assertEqual(self.ids(screen="army", limit=1), [key])

    def test_practice_machine_contact_is_not_counted_twice(self):
        self.learn(example(id="lab67.b01.contact", screens=["army"], tags=["接战"]))
        self.assertEqual(self.ids(screen="army", tags=["接战"]), ["lab67.b01.contact"])
        self.assertEqual(self.ids(screen="battle", tags=["接战"]), ["tactics.brutal.t02.contact"])

    def test_bad_queries(self):
        for query in ({"limit": 0}, {"limit": True}, {"limit": 51}, {"limit": 1.2},
                      {"screen": []}, {"screen": "*"}, {"tags": [False]},
                      {"tags": "bad,,tag"}, {"tags": {}}, {"text": None},
                      {"text": "a\nb"}, {"text": "x" * 513}):
            with self.subTest(query=query):
                self.error("lesson_invalid", lessons.search, self.paths, **query)

    def test_bom_object_aliases_and_metadata(self):
        row = example(evidence=["证据一", "证据二"], exceptions=["例外一"])
        for key, alias in (("name", "title"), ("trigger", "when"), ("advice", "lesson")):
            row[alias] = row.pop(key)
        self.input.write_text(json.dumps(row), encoding="utf-8-sig")
        result = lessons.learn(self.paths, str(self.input))
        self.assertEqual(result, {"added": ["practice.snow"], "updated": [],
                                  "total": len(lessons.catalog(self.paths)), "path": str(self.store)})
        saved = lessons.history(self.paths, "practice.snow")[0]
        self.assertEqual(saved["source"], "local")
        self.assertEqual(saved["evidence"], "证据一 证据二")
        self.assertEqual(saved["name"], "雪地演习")
        self.assertEqual(json.loads(self.store.read_text(encoding="utf8"))["history"][0]["id"],
                         "practice.snow")
        self.assertFalse(self.pending.exists())

    def test_revision_check_and_counterexample_retention(self):
        self.learn(example(counterexamples=["冰面例外"]))
        before = self.store.read_bytes()
        self.error("lesson_exists", self.learn, example())
        self.error("lesson_invalid", self.learn, example(), replace=True)
        self.error("lesson_revision", self.learn, example(expected_revision=2,
                   revision_note="预期版本不一致"), replace=True)
        self.assertEqual(self.store.read_bytes(), before)
        update = example(expected_revision=1, name="雪地新演习", revision_note="补充第二轮")
        result = self.learn(update, replace=True)
        self.assertEqual(result["updated"], ["practice.snow"])
        revisions = lessons.history(self.paths, "practice.snow")
        self.assertEqual([r["revision"] for r in revisions], [1, 2])
        self.assertEqual(revisions[0]["name"], "雪地演习")
        self.assertEqual(revisions[1]["name"], "雪地新演习")
        self.assertEqual(revisions[1]["counterexamples"], ["冰面例外"])
        self.assertEqual(self.ids(text="冰面例外"), ["practice.snow"])
        self.assertEqual(self.ids(text="雪地演习"), [])

    def test_builtin_update_by_example_only(self):
        new = {"id": "reinforce", "counterexamples": ["本局雪地测试未获支援。"],
               "revision_note": "记录一次例外", "expected_revision": 1}
        self.error("lesson_exists", self.learn, new)
        self.assertFalse(self.store.exists())
        self.learn(new, replace=True)
        original, local = lessons.history(self.paths, "reinforce")
        self.assertEqual((original["source"], local["source"]), ("builtin", "local"))
        self.assertEqual(local["advice"], original["advice"])
        self.assertEqual(local["counterexamples"], new["counterexamples"])
        self.assertEqual(self.ids(text="本局雪地测试未获支援"), ["reinforce"])
        self.assertEqual(len([r for r in lessons.catalog(self.paths) if r["id"] == "reinforce"]), 1)
        self.error("lesson_revision", self.learn, new, replace=True)
        self.error("lesson_invalid", self.learn, {**new, "expected_revision": 2,
                   "counterexamples": []}, replace=True)

    def test_data_is_inert(self):
        marker = self.root / "should-not-exist"
        text = f"__import__('pathlib').Path({str(marker)!r}).touch()"
        self.learn(example(advice=text))
        self.assertEqual(lessons.search(self.paths, text="pathlib")[0]["advice"], text)
        self.assertFalse(marker.exists())
        self.assertFalse((self.root / "preview_01.png").exists())

    def test_documented_examples_work_together(self):
        doc = Path(__file__).resolve().parents[1] / "docs" / "LESSONS.md"
        blocks = doc.read_text(encoding="utf-8").split("```json\n")[1:]
        first, second = [json.loads(block.split("```")[0]) for block in blocks]
        self.learn(first)
        self.learn(second, replace=True)
        old, new = lessons.history(self.paths, first["id"])
        self.assertEqual(old["advice"], new["advice"])
        self.assertEqual(new["counterexamples"], second["counterexamples"])

    def test_strict_schema(self):
        for invalid in ({"id": "../bad"}, {"id": "A"}, {"title": "重复字段"},
                        {"source": "builtin"}, {"revision": 1}, {"expected_revision": True},
                        {"command": ["click", "10"]}, {"run": "end-turn"}, {"screens": []},
                        {"screens": ["army", "*"]}, {"tags": "map"}, {"tags": ["a", "a"]},
                        {"checks": [""]}, {"checks": [12]}, {"trigger": False},
                        {"advice": "x" * 2049}, {"exceptions": []}, {"evidence": {}},
                        {"evidence": "\u202e隐藏"}, {"name": "xx\u0000yy"},
                        {"frames": ["latest.png"]}, {"frames": ["../evil.png"]},
                        {"frames": ["https://site/p.png"]}, {"counterexamples": "字符串"}):
            with self.subTest(fields=list(invalid)):
                self.error("lesson_invalid", self.learn, example(**invalid))
        self.assertFalse(self.store.exists())
        self.assertFalse(self.pending.exists())

    def test_bad_files_and_bounds(self):
        self.error("lesson_invalid", lessons.learn, self.paths, self.input)
        self.error("lesson_invalid", lessons.learn, self.paths, self.root)
        for raw in (b'\xff', b'{"id":"a","id":"b"}', b'[]', b'NaN', b'[null]',
                    b'[' * 2000 + b']' * 2000, b'"\\ud800"', b"x" * (1024 * 1024 + 1)):
            self.input.write_bytes(raw)
            self.error("lesson_invalid", lessons.learn, self.paths, self.input)
        self.error("lesson_invalid", self.learn, [example(id=f"row-{i}") for i in range(129)])
        self.assertFalse(self.store.exists())

    def test_batch_is_atomic(self):
        self.learn(example())
        before = self.store.read_bytes()
        self.error("lesson_invalid", self.learn, [example(id="fresh"), example(id="fresh")])
        self.error("lesson_invalid", self.learn, [example(id="fresh"), {"id": "second"}])
        self.error("lesson_exists", self.learn, [example(id="fresh"), example()])
        self.assertEqual(self.store.read_bytes(), before)
        self.assertFalse(self.pending.exists())
        self.assertEqual(lessons.history(self.paths, "fresh"), [])

    def test_failed_write_preserves_data(self):
        self.learn(example())
        before = self.store.read_bytes()
        with patch.object(lessons.os, "replace", side_effect=OSError("simulated")):
            self.error("lesson_store", self.learn, example(id="other"))
        self.assertEqual(self.store.read_bytes(), before)
        self.assertFalse(self.pending.exists())

    def test_competing_writer_is_not_disturbed(self):
        self.learn(example())
        before = self.store.read_bytes()
        self.pending.write_bytes(b"other writer")
        self.error("lesson_busy", self.learn, example(id="other"))
        self.assertEqual(self.pending.read_bytes(), b"other writer")
        self.assertEqual(self.store.read_bytes(), before)
        self.assertEqual(self.ids(text="雪地演习"), ["practice.snow"])

    def test_corrupt_store_is_never_replaced(self):
        self.learn(example())
        bad = json.loads(self.store.read_text(encoding="utf8"))
        bad["history"][0]["revision"] = 3
        for raw in (b"{", b'{"version":true,"history":[]}', json.dumps(bad).encode("utf-8")):
            self.store.write_bytes(raw)
            self.error("lesson_store", lessons.catalog, self.paths)
            self.error("lesson_store", self.learn, example(id="other"))
            self.assertEqual(self.store.read_bytes(), raw)
            self.assertFalse(self.pending.exists())
