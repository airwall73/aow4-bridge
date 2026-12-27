"""No live sessions or desktop calls. All native functions are stand-ins."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
from contextlib import nullcontext
from dataclasses import replace
from io import BytesIO
from pathlib import Path
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

if __package__:
    from . import watch as w
else:
    import watch as w


RUN = Path(__file__).resolve().parent / "fixture"
EXE = RUN / "install" / "AOW4.exe"
CFG = RUN / "Config" / "PlatformSettings0.cfg"
SESSION = dict(id="0123456789ab", started=1798000000.25, pid=1234,
               exe=str(EXE), config=str(CFG), restore_pending=True, build_verified=True,
               backup=str(RUN / "agent" / "backups" / "0123456789ab.cfg"))
IDENT = w._Identity(SESSION["id"], SESSION["pid"], EXE, SESSION["started"])


class IdentityTests(unittest.TestCase):
    def test_strict_session(self):
        for changes in ({"revision":1}, {"revision":2, "pending_turn":6}):
            self.assertEqual(w._identity(RUN, SESSION | changes, EXE, CFG), IDENT)
        for field, value in (("pid", True), ("pid", 0), ("pid", "1234"), ("id", "x"),
                             ("started", float("nan")), ("closed", 1), ("restore_pending", False),
                             ("build_verified", 1), ("exe", str(RUN / "other" / "AOW4.exe")),
                             ("exe", "AOW4.exe"), ("config", "another.cfg"), ("backup", "other.cfg")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                w._identity(RUN, SESSION | {field:value}, EXE, CFG)
        with self.assertRaises(ValueError):
            w._identity(RUN, SESSION | {"exe":"unrelated.exe"}, Path("unrelated.exe"), CFG)

    def test_other_run_or_redirect_rejected_before_open(self):
        with patch.object(w.launcher, "current_run", return_value=RUN), \
                patch.object(Path, "open") as opening, patch.object(Path, "resolve", return_value=RUN):
            for path in (RUN.parent / "archive", RUN):
                with self.assertRaises(ValueError):
                    w._session(path)
            opening.assert_not_called()


class Native:
    kernel = user = None
    _desktop = None
    created = IDENT.started + .05
    path = EXE
    proc_status = 258
    tid = 77

    def __init__(self):
        self.close_handle = Mock()
        self.CloseDesktop = Mock(return_value=True)
        self.SetThreadDesktop = Mock(return_value=True)
        self.OpenDesktopW = Mock(return_value=20)
        self.GetCurrentThreadId = Mock(return_value=3)
        self.OpenProcess = Mock(return_value=33)
        self.window = SimpleNamespace(hwnd=24, pid=IDENT.pid, size=w._CLIENT, capture=Mock())
        self.Window = Mock(return_value=self.window)

    def api(self, lib, name, *args):
        return getattr(self, name)

    def checked(self, value):
        if not value:
            raise OSError("native failure")
        return value

    def GetProcessTimes(self, handle, created, *_):
        stamp = int((self.created + 11644473600) * 1e7)
        data = ct.cast(created, ct.POINTER(wt.FILETIME)).contents
        data.dwHighDateTime, data.dwLowDateTime = stamp >> 32, stamp & 0xffffffff
        return True

    def WaitForSingleObject(self, handle, timeout):
        return self.proc_status

    def image_path(self, pid):
        return self.path

    def owner(self, hwnd, out):
        ct.cast(out, ct.POINTER(wt.DWORD)).contents.value = IDENT.pid
        return self.tid

    def find_window(self, name, _):
        return self.window.hwnd if name == "Triumph Studios Game" else None


class CaptureTests(unittest.TestCase):
    def test_pid_reuse_wrong_image_and_exited_process(self):
        for attr, value in (("created", IDENT.started+45), ("created", IDENT.started-500),
                            ("path", RUN / "AOW4.exe"), ("proc_status", 0)):
            win = Native()
            setattr(win, attr, value)
            with self.subTest(attr=attr), self.assertRaises(ValueError), w._process(win, IDENT):
                self.fail("entered unverified process")
            win.close_handle.assert_called_once_with(33)

    def test_desktop_cleanup_on_error(self):
        win = Native()
        with patch.object(w, "_thread_desktop", return_value=11), \
                patch.object(w, "_desktop_name", return_value="AoW4Agent"):
            with self.assertRaisesRegex(OSError, "test"), w._desktop(win):
                self.assertEqual(win._desktop, 20)
                raise OSError("test")
        win.OpenDesktopW.assert_called_once_with("AoW4Agent", 0, False, 0x41)
        self.assertEqual([t.args[0] for t in win.SetThreadDesktop.call_args_list], [20, 11])
        win.CloseDesktop.assert_called_once_with(20)
        self.assertIsNone(win._desktop)

    def test_bind_or_wrong_desktop_fails_closed(self):
        for name in ("Default", "AoW4Agent"):
            win = Native()
            win.SetThreadDesktop.return_value = False
            with patch.object(w, "_thread_desktop", return_value=11), \
                    patch.object(w, "_desktop_name", return_value=name), \
                    self.assertRaises((ValueError, OSError)), w._desktop(win):
                self.fail("unverified desktop")
            win.CloseDesktop.assert_called_once_with(20)
            self.assertIsNone(win._desktop)

    def read(self, win, *, sessions=None, membership=None, deadline=float("inf")):
        with patch.object(w, "_session", side_effect=sessions or [IDENT]*3), \
                patch.object(w, "_bridge", return_value=(win, EXE, CFG)), \
                patch.object(w, "_desktop", return_value=nullcontext()), \
                patch.object(w, "_on_desktop", side_effect=membership or [True, True]), \
                patch.object(w, "_jpeg", return_value=b"frame"):
            return w._read(RUN, deadline, lambda: None)

    def test_reject_wrong_target_before_capture(self):
        for what in ("owner", "size", "desktop", "session", "expired"):
            win = Native()
            if what == "owner":
                win.window.pid += 1
            if what == "size":
                win.window.size = (800, 600)
            with self.subTest(what=what), self.assertRaises(ValueError):
                self.read(win, membership=[False] if what == "desktop" else None,
                          sessions=[IDENT, replace(IDENT, pid=1)] if what == "session" else None,
                          deadline=0 if what == "expired" else float("inf"))
            win.window.capture.assert_not_called()
            win.close_handle.assert_called_once()

    def test_changed_session_or_window_after_capture_discards_image(self):
        for what in ("window", "session"):
            win = Native()
            with self.subTest(what=what), self.assertRaises(ValueError):
                self.read(win, membership=[True, what != "window"],
                          sessions=[IDENT, IDENT, replace(IDENT, tag="0123456789ac")])
            win.window.capture.assert_called_once()
            win.window.capture.return_value.close.assert_called_once()

    def test_success_one_window_no_other_capture(self):
        win = Native()
        self.assertEqual(self.read(win), b"frame")
        win.Window.assert_called_once_with(EXE, IDENT.pid)
        win.window.capture.assert_called_once_with()
        win.window.capture.return_value.close.assert_called_once()

    def test_jpeg_dimensions(self):
        from PIL import Image
        with Image.new("RGB", w._CLIENT, (12, 23, 34)) as image:
            blob = w._jpeg(image)
        with Image.open(BytesIO(blob)) as result:
            self.assertEqual((result.format, result.size), ("JPEG", (1280, 830)))


class DemandTests(unittest.TestCase):
    def test_cooldown_includes_real_capture_start_no_cached_image(self):
        sampler = w._Sampler()
        now = [1.]
        def read(run, deadline, mark):
            now[0] += .25
            mark()
            return b"fresh"
        with patch.object(w, "time", SimpleNamespace(monotonic=lambda:now[0])), \
                patch.object(w, "_read", side_effect=read) as capture:
            capture.assert_not_called()
            self.assertEqual(sampler.get(RUN), b"fresh")
            now[0] = 2.24
            self.assertIsNone(sampler.get(RUN))
            now[0] = 2.25
            self.assertEqual(sampler.get(RUN), b"fresh")
            self.assertEqual(capture.call_count, 2)

    def test_timeout_does_not_queue_concurrent_requests(self):
        sampler = w._Sampler()
        entered, release = threading.Event(), threading.Event()
        def block(*args):
            entered.set()
            release.wait(2)
            return b"late"
        with patch.object(w, "_read", side_effect=block) as reader, \
                patch.object(w, "_TIMEOUT", .025), patch.object(w, "_PERIOD", 0.):
            try:
                self.assertIsNone(sampler.get(RUN))
                self.assertTrue(entered.wait(.5))
                self.assertIsNone(sampler.get(RUN))
                reader.assert_called_once()
            finally:
                release.set()
                self.assertTrue(sampler.gate.acquire(timeout=1))
                sampler.gate.release()

    def test_failed_capture_does_not_retry(self):
        sampler = w._Sampler()
        with patch.object(w, "_read", side_effect=OSError("unavailable")) as reader:
            self.assertIsNone(sampler.get(RUN))
            self.assertIsNone(sampler.get(RUN))
            reader.assert_called_once()


if __name__ == "__main__":
    unittest.main()
