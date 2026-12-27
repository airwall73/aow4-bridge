"""Synthetic memory only: no HTTP, real session, desktop or target process."""
from __future__ import annotations

from contextlib import nullcontext
import ctypes as ct
from pathlib import Path
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

if __package__:
    from . import video_source as vs
else:
    import video_source as vs

try:
    import av
except ImportError:
    av = None

watch = vs.watch
SIZE = (6, 3)  # intentionally creates row padding
RUN = Path(__file__).resolve().parent / "fixture"
IDENT = watch._Identity("0123456789ab", 12, RUN / "AOW4.exe", 100.)


class FakeWindow:
    kernel = gdi = user = None
    _desktop = 7

    def __init__(self):
        self.window = SimpleNamespace(hwnd=44, size=SIZE, _check=Mock(return_value=SIZE))
        self.Window = Mock(return_value=self.window)
        self.owner = Mock(return_value=42)
        self.GetCurrentThreadId = Mock(return_value=45)
        self.IsHungAppWindow = Mock(return_value=False)
        self.get_dc = Mock(return_value=11)
        self.create_dc = Mock(return_value=22)
        self.release_dc = Mock(return_value=True)
        self.select_object = Mock(return_value=33)
        self.delete_object = Mock(return_value=True)
        self.delete_dc = Mock(return_value=True)
        self.GdiFlush = Mock(return_value=True)
        self.print_window = Mock(side_effect=self._draw)
        self.serial = 0

    def checked(self, value):
        if not value:
            raise OSError("native failure")
        return value

    def api(self, lib, name, *args):
        return getattr(self, name)

    def CreateDIBSection(self, dc, info, usage, dest, section, offset):
        self.header = tuple(info)
        self.buffer = ct.create_string_buffer(info[5])
        ct.cast(dest, ct.POINTER(ct.c_void_p)).contents.value = ct.addressof(self.buffer)
        return 55

    def _draw(self, hwnd, dc, flags):
        if (hwnd, dc, flags) != (44, 22, 3):
            raise AssertionError("must request the exact client window")
        self.serial += 1
        pitch = self.header[1] * 4
        # First sample paints every row. Next one leaves the bottom blank.
        for i in range(3 if self.serial == 1 else 2):
            ct.memset(ct.addressof(self.buffer)+i*pitch, self.serial*10+i, 4*SIZE[0])
        return True


@unittest.skipIf(av is None, "requires PyAV")
class SourceTests(unittest.TestCase):
    def setUp(self):
        self.win = FakeWindow()
        self.gate = threading.Lock()
        self.enterContext(patch.object(watch, "_sampler", SimpleNamespace(gate=self.gate)))
        self.enterContext(patch.object(watch, "_CLIENT", SIZE))
        self.session = self.enterContext(patch.object(watch, "_session", return_value=IDENT))
        self.enterContext(patch.object(watch, "_bridge", return_value=(self.win, None, None)))
        self.process = self.enterContext(patch.object(watch, "_process", side_effect=lambda *a:nullcontext()))
        self.enterContext(patch.object(watch, "_desktop", side_effect=lambda *a:nullcontext()))
        self.verify = self.enterContext(patch.object(watch, "_verify"))
        self.enterContext(patch.object(watch, "_thread_desktop", return_value=7))
        self.name = self.enterContext(patch.object(watch, "_desktop_name", return_value=watch._DESKTOP))

    def tearDown(self):
        self.assertFalse(self.gate.locked())

    def test_idle_and_target_only_independent_frames(self):
        with vs.source(RUN) as grab:
            self.assertTrue(self.gate.locked())
            self.win.print_window.assert_not_called()
            a = grab()
            b = grab()
            self.assertEqual(self.process.call_count, 3)
            self.assertEqual(self.verify.call_count, 5)
            self.assertEqual(self.session.call_count, 5)
            self.assertEqual(self.win.serial, 2)
            self.win.get_dc.assert_called_once_with(44)
            self.win.create_dc.assert_called_once_with(11)
            self.win.release_dc.assert_called_once_with(44, 11)
        self.assertIsInstance(a, av.VideoFrame)
        self.assertEqual((a.width, a.height, a.format.name), (*SIZE, "bgr0"))
        self.assertEqual(self.win.header[2], (-SIZE[1]) & 0xffffffff)
        first, second = a.planes[0], b.planes[0]
        self.assertNotEqual(first.buffer_ptr, second.buffer_ptr)
        self.assertEqual(self.win.header[1]*4, first.line_size)
        for plane, expected in ((first, [10, 11, 12]), (second, [20, 21, 0])):
            self.assertEqual([bytes(plane)[i*plane.line_size] for i in range(3)], expected)
        self.win.delete_dc.assert_called_once_with(22)
        self.win.delete_object.assert_called_once_with(55)
        self.assertEqual([c.args for c in self.win.select_object.call_args_list], [(22, 55), (22, 33)])
        self.assertRaises(RuntimeError, grab)

    def test_busy_does_not_wait_or_steal_gate(self):
        with self.gate:
            with self.assertRaises(BlockingIOError), vs.source(RUN):
                self.fail("not exclusive")
            self.assertTrue(self.gate.locked())
        self.session.assert_not_called()
        self.win.get_dc.assert_not_called()

    def test_stale_binding_before_first_capture(self):
        self.session.side_effect = [IDENT, object()]
        with vs.source(RUN) as grab:
            self.assertRaises(ValueError, grab)
            self.assertRaises(RuntimeError, grab)
        self.win.print_window.assert_not_called()

    def test_stale_binding_after_capture(self):
        self.session.side_effect = [IDENT, IDENT, object()]
        with vs.source(RUN) as grab:
            self.assertRaises(ValueError, grab)
            self.assertRaises(RuntimeError, grab)
        self.win.print_window.assert_called_once()
        self.win.delete_object.assert_called_once()

    def test_window_moved_to_other_desktop(self):
        self.name.return_value = "Default"
        with vs.source(RUN) as grab:
            self.assertRaises(ValueError, grab)
        self.win.print_window.assert_not_called()

    def test_window_thread_replaced(self):
        with vs.source(RUN) as grab:
            grab()
            self.win.owner.return_value += 1
            self.assertRaises(ValueError, grab)
        self.win.print_window.assert_called_once()

    def test_process_exit(self):
        with vs.source(RUN) as grab:
            self.process.side_effect = ValueError("exit")
            self.assertRaises(ValueError, grab)
            self.assertRaises(RuntimeError, grab)
        self.win.print_window.assert_not_called()

    def test_resized_just_before_print(self):
        self.win.window._check.side_effect = [SIZE, (80, 90)]
        with vs.source(RUN) as grab:
            self.assertRaises(ValueError, grab)
        self.win.print_window.assert_not_called()

    def test_hung_and_print_failure_are_terminal(self):
        for hung in (True, False):
            self.win.IsHungAppWindow.return_value = hung
            self.win.print_window.side_effect = None
            self.win.print_window.return_value = False
            with vs.source(RUN) as grab:
                self.assertRaises(ValueError if hung else OSError, grab)
                self.assertRaises(RuntimeError, grab)
        self.win.print_window.assert_called_once()
        self.assertEqual(self.win.delete_dc.call_count, 2)
        self.assertEqual(self.win.delete_object.call_count, 2)

    def test_cross_thread_call_is_rejected(self):
        caught = []
        with vs.source(RUN) as grab:
            def caller():
                try:
                    grab()
                except Exception as exc:
                    caught.append(type(exc))
            thread = threading.Thread(target=caller)
            thread.start()
            thread.join(1)
            self.assertEqual(caught, [ValueError])
            self.assertRaises(RuntimeError, grab)
        self.win.print_window.assert_not_called()

    def test_failed_setup_releases_gdi_and_gate(self):
        self.win.select_object.return_value = 0
        with self.assertRaises(OSError), vs.source(RUN):
            self.fail("bad surface")
        self.win.delete_object.assert_called_once_with(55)
        self.win.delete_dc.assert_called_once_with(22)

    def test_repeated_context_cleanup_on_consumer_error(self):
        for _ in range(2):
            with self.assertRaisesRegex(RuntimeError, "consumer"), vs.source(RUN) as grab:
                grab()
                raise RuntimeError("consumer")
            self.assertFalse(self.gate.locked())
        self.assertEqual(self.win.delete_dc.call_count, 2)
        self.assertEqual(self.win.delete_object.call_count, 2)


if __name__ == "__main__":
    unittest.main()
