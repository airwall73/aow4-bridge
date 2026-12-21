"""Windows transport with every game/window interaction replaced by local mocks."""
import ctypes
from ctypes import wintypes
from contextlib import ExitStack
from pathlib import Path
import os
import sys
import unittest
from unittest.mock import Mock, patch, call

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "python"), str(ROOT / "pydeps")]
from aow4_agent import GameError


@unittest.skipUnless(os.name == "nt", "Win32 transport")
class WindowTest(unittest.TestCase):
    def setUp(self):
        from aow4_agent import win32 as w
        self.w = w
        self.exe = ROOT / "game-fixture" / "AOW4.exe"
        self.stack = ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(w, "_desktop", 444))
        self.stack.enter_context(patch.object(w.time, "sleep"))
        self.user = self.mock("user")
        self.user.IsHungAppWindow.return_value = False
        self.user.MapVirtualKeyW.return_value = 44
        self.mock("find_window", 789)
        self.mock("pid_of", 123)
        self.mock("image_path", self.exe.resolve())
        self.mock("rect").side_effect = self.rect
        self.mock("styles", 0x00C00000)
        self.mock("is_visible", True)
        self.mock("is_minimized", False)
        self.post = self.mock("post_message", True)
        self.print = self.mock("print_window", False)
        self.mock("get_dc", 11)
        self.mock("release_dc", 1)
        self.mock("create_dc", 22)
        self.mock("delete_dc", 1)
        self.mock("create_bmp", 33)
        self.mock("select_object", 44)
        self.mock("delete_object", 1)
        self.mock("read_bits", 1233)

    def mock(self, name, value=None):
        return self.stack.enter_context(patch.object(self.w, name, Mock(return_value=value)))

    @staticmethod
    def rect(hwnd, ptr):
        box = ctypes.cast(ptr, ctypes.POINTER(wintypes.RECT)).contents
        box.right, box.bottom = 1902, 1233
        return True

    def window(self):
        return self.w.Window(self.exe, 123)

    def test_isolated_desktop_has_no_switch_access(self):
        self.assertEqual(self.w.RIGHTS & 0x100, 0)
        with patch.object(self.w, "_desktop", None), patch.object(self.w, "api") as api:
            create, bind = Mock(return_value=444), Mock(return_value=True)
            api.side_effect = [create, bind]
            self.w.desktop(create=True)
            self.assertEqual([a.args[1] for a in api.call_args_list], ["CreateDesktopW", "SetThreadDesktop"])
            self.assertEqual(create.call_args.args[0], self.w.DESKTOP)
            self.assertEqual(create.call_args.args[4], self.w.RIGHTS)
            bind.assert_called_once_with(444)

    def test_refuses_fullscreen_or_wrong_pid_before_input(self):
        for name, value in [("styles", 0), ("pid_of", 234), ("is_minimized", True),
                            ("image_path", ROOT / "other" / "AOW4.exe"), ("is_visible", False)]:
            with self.subTest(name=name), patch.object(self.w, name, return_value=value):
                with self.assertRaises(GameError):
                    self.window().click(300, 300)
        self.post.assert_not_called()
        self.print.assert_not_called()

    def test_lost_window_cannot_receive_click_or_close(self):
        window = self.window()
        self.w.pid_of.return_value = 777
        with self.assertRaisesRegex(GameError, "changed"):
            window.click(240, 305)
        with self.assertRaisesRegex(GameError, "changed"):
            window.request_close()
        self.post.assert_not_called()

    def test_only_bound_hwnd_gets_mouse_and_keyboard_messages(self):
        window = self.window()
        window.click(240, 305, right=True)
        window.press("z")
        window.request_close()
        packed = (305 << 16) | 240
        self.assertEqual(self.post.call_args_list[:3],
                         [call(789, 0x200, 0, packed), call(789, 0x204, 2, packed), call(789, 0x205, 0, packed)])
        self.assertEqual([args.args[:2] for args in self.post.call_args_list[3:]],
                         [(789, 0x100), (789, 0x101), (789, 0x10)])
        self.assertEqual(self.user.mock_calls, [call.MapVirtualKeyW(ord("Z"), 0)])

    def test_capture_failure_has_no_desktop_fallback_and_releases_handles(self):
        window = self.window()
        with self.assertRaises(OSError):
            window.capture()
        self.print.assert_called_once_with(789, 22, 3)
        self.w.get_dc.assert_called_once_with(789)
        self.w.read_bits.assert_not_called()
        self.w.delete_object.assert_called_once_with(33)
        self.w.delete_dc.assert_called_once_with(22)
        self.w.release_dc.assert_called_once_with(789, 11)
        self.post.assert_not_called()


if __name__ == "__main__":
    unittest.main()
