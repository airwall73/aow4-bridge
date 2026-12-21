from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]

from aow4_agent import GameError, game_log
from aow4_agent.paths import WINDOW, Paths, apply_window, restore_window, video_data
from aow4_agent.session import Session


def config():
    old = dict(WindowMode="1", WindowedScreenMaximized="true", WindowedScreenX="-12",
               WindowedScreenY="30", WindowedScreenW="800", WindowedScreenH="630")
    return (b"\xef\xbb\xbf# a config\r\nVideo.VSyncRate=3\r\n" +
            b"".join(f"Video.{k}={v}\r\n".encode() for k, v in old.items()) +
            b"Audio.BackgroundSound=false\r\n")


@contextmanager
def fake_windows():
    fake = Mock()
    fake.game_pids.return_value = []
    fake.start.return_value = 123
    with patch("aow4_agent.win32", fake, create=True):
        yield fake


class SettingsTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.paths = Paths(root / "game", root / "user", root / ".aow4", root / "saves")
        self.paths.config.parent.mkdir(parents=True)
        self.paths.config.write_bytes(config())
        self.paths.game.mkdir()
        self.paths.exe.write_bytes(b"test_game")

    def test_display_round_trip(self):
        original, backup = apply_window(self.paths, "test")
        self.assertEqual(Path(backup).read_bytes(), config())
        data = self.paths.config.read_bytes()
        self.assertIn(b"Video.WindowMode=0\r\n", data)
        self.assertIn(b"Video.WindowedScreenMaximized=false", data)
        self.assertTrue(restore_window(self.paths, original))
        self.assertFalse(restore_window(self.paths, original))
        self.assertEqual(self.paths.config.read_bytes(), config())

    def test_unrelated_values_preserved(self):
        original, _ = apply_window(self.paths, "test")
        now = self.paths.config.read_bytes().replace(b"VSyncRate=3", b"VSyncRate=5")
        self.paths.config.write_bytes(now)
        restore_window(self.paths, original)
        self.assertEqual(self.paths.config.read_bytes(), config().replace(b"VSyncRate=3", b"VSyncRate=5"))

    def test_missing_duplicate_or_unsafe_values_refused(self):
        with self.assertRaises(GameError):
            video_data(config() + b"Video.WindowMode=0", WINDOW)
        with self.assertRaises(GameError):
            video_data(b"# only\n", WINDOW)
        with self.assertRaises(GameError):
            video_data(config(), {"WindowMode": "1\nOther=true"})
        with self.assertRaises(GameError):
            restore_window(self.paths, {"WindowMode": "1"})
        self.assertEqual(self.paths.config.read_bytes(), config())

    def test_session_cannot_cross_installs(self):
        with self.assertRaisesRegex(GameError, "No agent session"):
            Session.read(self.paths)
        self.paths.local.mkdir()
        self.paths.session.write_text(json.dumps({"exe": "nope", "config": "nope"}), "utf-8")
        with self.assertRaisesRegex(GameError, "another installation"):
            Session.read(self.paths)

    def test_save_file_inventory_ignores_metadata(self):
        save = self.paths.saves / "new"
        save.mkdir(parents=True)
        (save / "metadata.blob").write_bytes(b"foo")
        (save / "turn").write_bytes(b"save")
        self.assertEqual(list(self.paths.save_files()), [save / "turn"])
        self.assertEqual(self.paths.save_files()[save / "turn"][1], 4)

    def test_decline_another_game_before_config(self):
        with fake_windows() as fake:
            fake.game_pids.return_value = [321]
            with self.assertRaisesRegex(GameError, "already running"):
                Session(self.paths, {}).launch()
            fake.desktop.assert_not_called()
            fake.start.assert_not_called()
        self.assertEqual(self.paths.config.read_bytes(), config())

    def test_refuse_unknown_build(self):
        with fake_windows() as fake:
            with self.assertRaisesRegex(GameError, "Untested build"):
                Session(self.paths, {}).launch()
            fake.start.assert_not_called()
        self.assertEqual(self.paths.config.read_bytes(), config())
        self.assertEqual(self.paths.fingerprint(), hashlib.sha256(b"test_game").hexdigest())

    def test_launch_failure_recovers_display(self):
        with fake_windows() as fake:
            fake.start.side_effect = FileNotFoundError("failed to start")
            with self.assertRaises(FileNotFoundError):
                Session(self.paths, {}).launch(allow_unknown=True)
            self.assertFalse(Session.read(self.paths).data["restore_pending"])
        self.assertEqual(self.paths.config.read_bytes(), config())

    def test_closed_session_rejects_reused_pid_before_desktop_access(self):
        with fake_windows() as fake:
            session = Session(self.paths, {"pid": 123, "closed": 1})
            fake.game_pids.return_value = [123]
            fake.image_path.return_value = self.paths.exe
            self.assertFalse(session.is_live())
            with self.assertRaises(GameError) as ctx:
                session.connect()
            self.assertEqual(ctx.exception.code, "no_game")
            self.assertFalse(ctx.exception.details["input_sent"])
            with self.assertRaisesRegex(GameError, "already running"):
                session.launch()
            fake.Window.assert_not_called()
            fake.start.assert_not_called()

    def test_restore_rejects_running_game(self):
        with fake_windows() as fake:
            session = Session(self.paths, {})
            _, created = session.launch(allow_unknown=True)
            self.assertTrue(created)
            fake.game_pids.return_value = [123]
            fake.image_path.return_value = self.paths.exe
            self.assertTrue(session.is_live())
            self.assertFalse(session.launch()[1])
            fake.start.assert_called_once()
            with self.assertRaisesRegex(GameError, "only after"):
                session.restore()
            fake.game_pids.return_value = []
            self.assertTrue(session.restore()["restored"])
            self.assertFalse(session.restore()["restored"])
            self.assertEqual(self.paths.config.read_bytes(), config())

    def test_exit_timeout_does_not_force_close_or_restore(self):
        with fake_windows() as fake:
            session = Session(self.paths, {})
            window, _ = session.launch(allow_unknown=True)
            fake.game_pids.return_value = [123]
            fake.image_path.return_value = self.paths.exe
            with self.assertRaisesRegex(GameError, "has not exited"):
                session.close(window, 0)
            window.request_close.assert_called_once()
            self.assertTrue(Session.read(self.paths).data["restore_pending"])

    def test_exit_image_disappears_before_process(self):
        with fake_windows() as fake:
            session = Session(self.paths, {})
            window, _ = session.launch(allow_unknown=True)
            fake.image_path.return_value = None
            fake.game_pids.side_effect = [[123], [123], [], []]
            with patch("aow4_agent.session.time.sleep"):
                result = session.close(window, 3)
            self.assertEqual(result, {"closed": True, "restored": True, "pending": False})
            self.assertEqual(self.paths.config.read_bytes(), config())

    @unittest.skipUnless(os.name == "nt", "Windows dispatch")
    def test_environment_failure_after_action_retains_receipts(self):
        from aow4_agent.cli import execute
        from aow4_agent.arguments import parse
        from contextlib import nullcontext
        row = {"id": 1023, "action": "TStrategicReadyTurnAction"}
        c = Mock()
        c.sent = True
        c.receipts = [row]
        c.advance_trace = [{"advanced": True}]
        c.describe.return_value = {"screen": "map", "turn": 2}
        with fake_windows() as fake, patch("aow4_agent.cli.Session.read"), \
                patch("aow4_agent.cli.Controller", return_value=c), \
                patch("aow4_agent.cli.dispatch", return_value={}), \
                patch("aow4_agent.cli.screenshot", side_effect=OSError("No disk space")):
            fake.command_lock.return_value = nullcontext()
            with self.assertRaises(GameError) as ctx:
                execute(parse(["advance", "--turns", "1", "--shot"]), self.paths)
        error = ctx.exception.payload()
        self.assertEqual(error["code"], "environment")
        self.assertTrue(error["input_sent"])
        self.assertEqual(error["advanced"], 1)
        self.assertEqual(error["receipts"], [row])
        self.assertEqual(error["state"], {"screen": "map", "turn": 2})

    def test_portable_default_save_dir(self):
        root = self.paths.game
        user = root / "userdata" / "one" / "1669000" / "remote" / "Save"
        user.mkdir(parents=True)
        with patch.dict(os.environ, {"AOW4_GAME_DIR": str(root / "steamapps/common/game"),
                                    "AOW4_DATA_DIR": str(self.paths.user), "AOW4_SAVE_DIR": ""}):
            self.assertEqual(Paths.discover().saves, user)
            (root / "userdata/two/1669000/remote/Save").mkdir(parents=True)
            self.assertIsNone(Paths.discover().saves)


def log_line(player, number, action):
    return f"ACTIONExecuting Action (PlayerID: {player} / ID {number} / Channel:0): {action}\n".encode()


class ReceiptTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "Game0001.clg"
        self.old = (b"example private line; secret\n" +
                    b'__TELEMETRY__{ "name": "NotASignal", "private": "secret"}\n' +
                    b'__TELEMETRY__{ "name": "OpenStrategic", "private": "secret"}\n' +
                    log_line(1, 2, "TStackMoveAction"))
        self.path.write_bytes(self.old + bytes(65536))

    def test_log_cursor_is_before_zero_padding(self):
        marker = game_log.mark(self.path)
        self.assertEqual(marker.offset, len(self.old))
        self.assertEqual(game_log.since(marker), [])
        self.assertIsNone(game_log.wait_action(marker, {"TStackMoveAction"}, 0))
        data = log_line(2, 3, "TStackMoveAction") + log_line(1, 4, "TBuildUnitAction")
        with self.path.open("r+b") as f:
            f.seek(len(self.old))
            f.write(data)
        self.assertEqual(game_log.since(marker), [{"id": 4, "action": "TBuildUnitAction"}])
        self.assertIsNone(game_log.wait_action(marker, {"TStackMoveAction"}, 0))
        self.assertEqual(game_log.wait_action(marker, {"TBuildUnitAction"}, 0)["id"], 4)

    def test_private_raw_fields_never_returned(self):
        out = game_log.recent(self.path, 2)
        self.assertEqual(out["signals"], ["OpenStrategic"])
        self.assertNotIn("secret", json.dumps(out))
        self.assertNotIn("private", json.dumps(out))
        self.assertNotIn(str(self.path), json.dumps(out))
        self.assertEqual(game_log.newest(self.path.parent), self.path)

    def test_tactical_player(self):
        data = log_line(0, 1, "TUnitUseAbilityAction") + log_line(7, 2, "TUnitPathMoveAction")
        self.assertEqual(game_log.records(data, 0), [{"id": 1, "action": "TUnitUseAbilityAction"}])
        self.assertFalse(game_log.records(data))

    def test_no_log(self):
        self.assertFalse(game_log.recent(None, 5)["available"])
        self.assertIsNone(game_log.wait_action(game_log.mark(None), {"TAnythingAction"}, 0))

    def test_history_keeps_strategic_combat_results_and_separates_unit_actions(self):
        self.path.write_bytes(log_line(1, 5, "TTacticalCombatResolveAction") +
                              log_line(1, 11, "TUnitUseAbilityAction") +
                              log_line(0, 12, "TUnitPathMoveAction") +
                              log_line(0, 19, "TIndependentReadyTurnAction"))
        self.assertEqual([r["id"] for r in game_log.recent(self.path, 10)["actions"]], [5])
        self.assertEqual([r["id"] for r in game_log.recent(self.path, 10, 0, True)["actions"]], [12])


if __name__ == "__main__":
    unittest.main()
