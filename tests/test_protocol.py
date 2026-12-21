"""Portable checks. No game, display, user save, network, or real input required."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import struct
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from aow4_agent import GameError, __version__
from aow4_agent.arguments import parse, parser, grammar
from aow4_agent.cli import main, PROTOCOL
from aow4_agent.commands import point
from aow4_agent.control import ACTIONS, pick
from aow4_agent.lookup import catalog
from aow4_agent.ocr import Line, match, normalized


class ProtocolTest(unittest.TestCase):
    def call(self, *argv):
        stream = io.StringIO()
        with redirect_stdout(stream):
            rc = main(list(argv))
        result = json.loads(stream.getvalue())
        self.assertEqual(result["protocol"], PROTOCOL)
        self.assertEqual(result["ok"], rc == 0)
        return rc, result

    def test_real_entry_from_elsewhere(self):
        p = subprocess.run([sys.executable, "-X", "utf8", str(ROOT / "python" / "aow4.py"), "schema"],
                           encoding="utf-8", capture_output=True, check=True)
        obj = json.loads(p.stdout)
        self.assertEqual(obj["version"], __version__)
        self.assertEqual(p.stderr, "")
        self.assertIn("tactical", obj["cli"]["commands"])

    def test_schema_matches_parser_and_suggestions(self):
        rc, obj = self.call("schema")
        self.assertEqual(rc, 0)
        self.assertEqual(obj["cli"], grammar(parser()))
        for screen, ops in ACTIONS.items():
            for cmd in ops:
                with self.subTest(screen=screen, cmd=cmd):
                    tokens = ["1" if word in {"INDEX", "X", "Y", "SLOT"} else word
                              for word in cmd.split()]
                    parse(tokens)

    def test_no_command_defaults_to_observation(self):
        self.assertEqual(parse([]).command, "observe")
        self.assertTrue(parse(["--full"]).full)

    def test_schema_exposes_batch_limits_and_safe_queries(self):
        _, obj = self.call("schema")
        arguments = obj["cli"]["commands"]["batch"]["arguments"]
        step = next(opt for opt in arguments if opt["name"] == "--step")
        self.assertTrue(step["repeatable"])
        self.assertEqual(step["max_items"], 12)
        self.assertIn("brief", step["commands"])
        self.assertNotIn("advance", step["commands"])
        self.assertNotIn("click", step["commands"])

    def test_schema_exposes_defaults_and_numeric_limits(self):
        _, obj = self.call("schema")
        specs = {x["name"]: x for x in obj["cli"]["commands"]["advance"]["arguments"]}
        self.assertEqual(specs["--turns"]["minimum"], 1)
        self.assertEqual(specs["--turns"]["maximum"], 100)
        self.assertEqual(specs["--turns"]["type"], "integer")
        self.assertEqual(specs["--timeout"]["default"], 90)
        self.assertFalse(specs["--auto-combat"]["default"])

    def test_no_unchecked_guard_arguments(self):
        for argv in (["doctor","--if-screen","map"], ["history","--guard","1234"],
                     ["restore","--if-turn","2"], ["launch","--if-screen","menu"],
                     ["observe","--guard",""], ["advance","--turns","2","--if-screen",""]):
            with self.subTest(argv=argv), self.assertRaises(GameError):
                parse(argv)

    def test_shared_flags_work_at_each_depth(self):
        args = parse(["--if-turn", "3", "army", "--shot", "move", "23", "100",
                      "--guard", "0123", "--if-screen", "army", "--from-width", "951"])
        self.assertEqual((args.command, args.mode, args.guard, args.if_turn, args.if_screen),
                         ("army", "move", "0123", 3, "army"))
        self.assertTrue(args.shot)
        self.assertEqual(point(args, (1902, 1233)), (46, 200))

    def test_bounds_reject_outside_including_scaled_pixels(self):
        for x, y, width in ((-1, 7, 1902), (951, 5, 951), (0, 617, 951), (5, 1233, 1902)):
            with self.assertRaisesRegex(GameError, "Outside"):
                point(parse(["click", str(x), str(y), "--from-width", str(width)]), (1902, 1233))

    def test_parse_errors_one_json_no_input(self):
        with patch("aow4_agent.cli.execute") as execute:
            for raw in ("bogus", "city build", "key", "research pick", "research info 3",
                        "end-turn --wait --submit-only", "advance --turns 0", "advance --turns 101",
                        "wait --seconds NaN", "advance --turns 1 --timeout inf", "load",
                        "scroll 1 1 0", "scroll 1 1 25", "army select 0", "army unit 7",
                        "tactical ability 10", "click 1 1 --from-width 0", "key f1 --hold 0.01",
                        "contact attack", "research list 2", "save --timeout -10"):
                with self.subTest(raw=raw):
                    rc, obj = self.call(*raw.split())
                    self.assertEqual(rc, 2)
                    self.assertEqual(obj["error"]["code"], "usage")
            execute.assert_not_called()

    def test_operational_failure_one_json(self):
        with patch("aow4_agent.cli.execute", side_effect=GameError("stale", "Observe.", input_sent=False)):
            code, obj = self.call("observe")
        self.assertEqual(code, 1)
        self.assertFalse(obj["error"]["input_sent"])

    def test_dangerous_flags_are_opt_in(self):
        self.assertFalse(parse(["close"]).discard)
        self.assertFalse(parse(["launch"]).allow_unknown_build)
        self.assertFalse(parse(["load", "1"]).discard)
        self.assertFalse(parse(["research", "pick", "2"]).switch)
        args = parse(["advance", "--turns", "10"])
        self.assertFalse(args.research_first or args.auto_combat or args.event or args.greet)

    def test_unicode_label_matching(self):
        rows = [Line("新 游 戏", 9, 90, 20, 99), Line("游戏资料", 0, 62, 15, 70)]
        self.assertEqual(match(rows, "新游戏").point, [14, 94])
        self.assertEqual(normalized("３． A"), "3.a")
        with self.assertRaises(GameError):
            match(rows, "游戏", True)
        self.assertEqual(match(rows, "游戏", True, 1).text, "游戏资料")
        with self.assertRaises(GameError):
            match(rows, "")
        with self.assertRaises(GameError):
            match(rows, "资料")
        self.assertEqual(match(rows, "资料", True), rows[1])

    def test_pick_visible_exact_only(self):
        opts = [{"index": 1, "name": "奥术师"}, {"index": 2, "name": "奥术守卫"}]
        self.assertEqual(pick(opts, "１"), opts[0])
        self.assertEqual(pick(opts, "奥术 守卫"), opts[1])
        for token in (0, 3, "奥术", "", "-1"):
            with self.assertRaises(GameError):
                pick(opts, token)
        with self.assertRaisesRegex(GameError, "Duplicate"):
            pick(opts + [dict(opts[0], index=3)], "奥术师")

    def test_catalog_supports_both_endiannesses_and_rejects_invalid_offsets(self):
        for endian in "<>":
            val = "城市".encode()
            header = struct.pack(endian+"7I", 0x950412de, 0, 1, 28, 36, 0, 0)
            offsets = struct.pack(endian+"4I", 3, 44, len(val), 48)
            data = header + offsets + b"KEY\0" + val
            self.assertEqual(dict(catalog(data)), {"KEY": "城市"})
            for broken in (b"", b"\x00"*40, data[:28], data[:-1]):
                with self.assertRaises(GameError):
                    list(catalog(broken))


if __name__ == "__main__":
    unittest.main()
