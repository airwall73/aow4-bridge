"""Only target the windowed AOW4.exe on our own Win32 desktop.

SetThreadDesktop associates the CLI thread with a desktop. It never displays
that desktop. No global input, physical cursor movement, focus or desktop grabs.
Import this module only on Windows and before starting WinRT/OCR.
"""
from __future__ import annotations

import ctypes as c
from ctypes import wintypes as w
from contextlib import contextmanager
from pathlib import Path
import time
import os

from . import GameError

user = c.WinDLL("user32", use_last_error=True)
kernel = c.WinDLL("kernel32", use_last_error=True)
gdi = c.WinDLL("gdi32", use_last_error=True)
user.SetProcessDPIAware()
DESKTOP = "AoW4Agent"
CLASS = "Triumph Studios Game"
RIGHTS = 0xC7  # create windows and menus, enumerate, read/write objects. No switch right.


def api(library, name, result, *args):
    fn = getattr(library, name)
    fn.argtypes = args
    fn.restype = result
    return fn


def checked(value):
    if not value:
        raise c.WinError(c.get_last_error())
    return value


class Startup(c.Structure):
    _fields_ = [
        ("cb", w.DWORD), ("reserved", w.LPWSTR), ("desktop", w.LPWSTR), ("title", w.LPWSTR),
        *[(name, w.DWORD) for name in ("x", "y", "width", "height", "cols", "rows", "fill", "flags")],
        ("show", w.WORD), ("reserved_size", w.WORD), ("reserved_ptr", c.c_void_p),
        ("stdin", w.HANDLE), ("stdout", w.HANDLE), ("stderr", w.HANDLE),
    ]


class ProcessInfo(c.Structure):
    _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]


close_handle = api(kernel, "CloseHandle", w.BOOL, w.HANDLE)
find_window = api(user, "FindWindowW", w.HWND, w.LPCWSTR, w.LPCWSTR)
owner = api(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, c.POINTER(w.DWORD))
rect = api(user, "GetClientRect", w.BOOL, w.HWND, c.POINTER(w.RECT))
styles = api(user, "GetWindowLongW", w.LONG, w.HWND, c.c_int)
is_visible = api(user, "IsWindowVisible", w.BOOL, w.HWND)
is_minimized = api(user, "IsIconic", w.BOOL, w.HWND)
post_message = api(user, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
client_to_screen = api(user, "ClientToScreen", w.BOOL, w.HWND, c.POINTER(w.POINT))
print_window = api(user, "PrintWindow", w.BOOL, w.HWND, w.HDC, w.UINT)
get_dc = api(user, "GetDC", w.HDC, w.HWND)
release_dc = api(user, "ReleaseDC", c.c_int, w.HWND, w.HDC)
create_dc = api(gdi, "CreateCompatibleDC", w.HDC, w.HDC)
delete_dc = api(gdi, "DeleteDC", w.BOOL, w.HDC)
create_bmp = api(gdi, "CreateCompatibleBitmap", w.HBITMAP, w.HDC, c.c_int, c.c_int)
select_object = api(gdi, "SelectObject", w.HANDLE, w.HDC, w.HANDLE)
delete_object = api(gdi, "DeleteObject", w.BOOL, w.HANDLE)
read_bits = api(gdi, "GetDIBits", c.c_int, w.HDC, w.HBITMAP, w.UINT, w.UINT,
                c.c_void_p, c.c_void_p, w.UINT)
_desktop = None


@contextmanager
def command_lock():
    """Serialize one complete observe/act/verify cycle across CLI processes."""
    mutex = checked(api(kernel, "CreateMutexW", w.HANDLE, c.c_void_p, w.BOOL, w.LPCWSTR)(
        None, False, r"Local\AoW4AgentCommand"))
    try:
        status = api(kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)(mutex, 0)
        if status not in (0, 0x80):
            raise GameError("busy", "Another agent command is already in progress.")
        try:
            yield
        finally:
            api(kernel, "ReleaseMutex", w.BOOL, w.HANDLE)(mutex)
    finally:
        close_handle(mutex)


def desktop(create=False):
    global _desktop
    if _desktop:
        return
    if create:
        handle = api(user, "CreateDesktopW", w.HDESK, w.LPCWSTR, w.LPCWSTR, c.c_void_p,
                     w.DWORD, w.DWORD, c.c_void_p)(DESKTOP, None, None, 0, RIGHTS, None)
    else:
        handle = api(user, "OpenDesktopW", w.HDESK, w.LPCWSTR, w.DWORD, w.BOOL, w.DWORD)(
            DESKTOP, 0, False, RIGHTS)
    if not handle:
        raise GameError("desktop_unavailable", "Cannot access the isolated AoW4 desktop.",
                        winerror=c.get_last_error(), hint="Run launch in an interactive Windows session.")
    checked(api(user, "SetThreadDesktop", w.BOOL, w.HDESK)(handle))
    _desktop = handle  # Keep open until this CLI process exits.


def prepare():
    """Check runtime requirements on the isolated desktop before changing the config."""
    desktop(create=True)
    from PIL import Image
    from .ocr import engine
    if not hasattr(Image.Image, "get_flattened_data"):
        raise GameError("dependencies", "Pillow 12.1 or later is required. Install requirements-agent.txt.")
    engine("zh-Hans-CN")


def pid_of(hwnd):
    pid = w.DWORD()
    if hwnd:
        owner(hwnd, c.byref(pid))
    return pid.value


def image_path(pid):
    if not pid:
        return None
    handle = api(kernel, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)(0x1000, False, pid)
    if not handle:
        if c.get_last_error() == 87:
            return None
        raise c.WinError(c.get_last_error())
    try:
        buf = c.create_unicode_buffer(32768)
        size = w.DWORD(len(buf))
        query = api(kernel, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR,
                    c.POINTER(w.DWORD))
        if not query(handle, 0, buf, c.byref(size)):
            return None
        return Path(buf.value).resolve()
    finally:
        close_handle(handle)


def game_pids():
    # Discover an existing game even on a different desktop or while still booting.
    class Entry(c.Structure):
        _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD),
                    ("heap", c.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                    ("parent", w.DWORD), ("pri", w.LONG), ("flags", w.DWORD), ("exe", w.WCHAR * 260)]
    snap = api(kernel, "CreateToolhelp32Snapshot", w.HANDLE, w.DWORD, w.DWORD)(2, 0)
    if snap == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        entry = Entry()
        entry.size = c.sizeof(entry)
        first = api(kernel, "Process32FirstW", w.BOOL, w.HANDLE, c.POINTER(Entry))
        next_ = api(kernel, "Process32NextW", w.BOOL, w.HANDLE, c.POINTER(Entry))
        ids = []
        checked(first(snap, c.byref(entry)))
        while True:
            if entry.exe.lower() == "aow4.exe":
                ids.append(entry.pid)
            if not next_(snap, c.byref(entry)):
                break
        return ids
    finally:
        close_handle(snap)


def start(exe):
    desktop(create=True)
    if exe.name.casefold() != "aow4.exe" or not exe.is_file():
        raise GameError("game_missing", "AOW4.exe not found.", path=str(exe))
    startup = Startup()
    startup.cb = c.sizeof(startup)
    startup.desktop = DESKTOP
    pi = ProcessInfo()
    create = api(kernel, "CreateProcessW", w.BOOL, w.LPCWSTR, w.LPWSTR, c.c_void_p, c.c_void_p,
                 w.BOOL, w.DWORD, c.c_void_p, w.LPCWSTR, c.POINTER(Startup), c.POINTER(ProcessInfo))
    env = dict(os.environ, SteamAppId="1669000", SteamGameId="1669000")
    block = c.create_unicode_buffer("\0".join(f"{k}={v}" for k, v in sorted(env.items())) + "\0")
    cmd = c.create_unicode_buffer(f'"{exe}"')
    # CREATE_UNICODE_ENVIRONMENT and BELOW_NORMAL_PRIORITY_CLASS.
    checked(create(str(exe), cmd, None, None, False, 0x400 | 0x4000, block, str(exe.parent),
                   c.byref(startup), c.byref(pi)))
    close_handle(pi.process)
    close_handle(pi.thread)
    return pi.pid


KEYS = {
    **{key.lower(): ord(key) for key in "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"},
    **{f"f{n}": 0x6f + n for n in range(1, 13)},
    "esc": 0x1B, "enter": 0x0D, "space": 0x20, "tab": 9, "backspace": 8,
    "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "home": 0x24, "end": 0x23,
    "pageup": 0x21, "pagedown": 0x22, ".": 0xBE, ",": 0xBC, "'": 0xDE,
    "+": 0xBB, "-": 0xBD, "[": 0xDB, "]": 0xDD,
}


class Window:
    def __init__(self, exe, pid):
        desktop()
        self.hwnd = find_window(CLASS, None)
        self.pid = pid
        if not pid or not self.hwnd or pid_of(self.hwnd) != pid or image_path(pid) != exe.resolve():
            raise GameError("no_game", "No matching AoW4 window on the agent desktop. Use launch.")
        self.size = self._check()

    def _check(self):
        if not _desktop or pid_of(self.hwnd) != self.pid or find_window(CLASS, None) != self.hwnd:
            raise GameError("lost_window", "The target game window changed.")
        box = w.RECT()
        checked(rect(self.hwnd, c.byref(box)))
        if not is_visible(self.hwnd) or is_minimized(self.hwnd) or box.right < 800 or box.bottom < 550:
            raise GameError("not_ready", "Game window not ready or minimized.")
        if (styles(self.hwnd, -16) & 0x00C00000) != 0x00C00000:
            raise GameError("not_windowed", "Expected windowed mode with a caption. No input sent.")
        dims = (box.right, box.bottom)
        if getattr(self, "size", dims) != dims:
            raise GameError("resized", "Window size changed. Observe again.")
        return dims

    def _post(self, msg, key=0, data=0):
        self._check()
        checked(post_message(self.hwnd, msg, key, data))

    def capture(self):
        """PW_CLIENTONLY | PW_RENDERFULLCONTENT. No screen or desktop fallback."""
        from PIL import Image
        width, height = self._check()
        if user.IsHungAppWindow(w.HWND(self.hwnd)):
            raise GameError("not_ready", "Game is busy or unresponsive.")
        source = checked(get_dc(self.hwnd))
        dc = bitmap = old = None
        try:
            dc = checked(create_dc(source))
            bitmap = checked(create_bmp(source, width, height))
            old = checked(select_object(dc, bitmap))
            checked(print_window(self.hwnd, dc, 3))
            select_object(dc, old)
            old = None
            # BITMAPINFOHEADER, top-down 32-bit BGRX
            info = (w.DWORD * 11)(40, width, (-height) & 0xffffffff, 0x200001)
            pixels = c.create_string_buffer(width * height * 4)
            if read_bits(dc, bitmap, 0, height, pixels, info, 0) != height:
                raise GameError("capture_failed", "Incomplete game frame.")
            return Image.frombytes("RGB", self.size, pixels.raw, "raw", "BGRX")
        finally:
            if old:
                select_object(dc, old)
            if bitmap:
                delete_object(bitmap)
            if dc:
                delete_dc(dc)
            release_dc(self.hwnd, source)

    def _point(self, x, y):
        width, height = self._check()
        if not (0 <= x < width and 0 <= y < height):
            raise GameError("out_of_bounds", "Point outside game client.", size=self.size, point=[x, y])
        return (y << 16) | x

    def hover(self, x, y):
        self._post(0x200, 0, self._point(x, y))

    def click(self, x, y, right=False):
        pos = self._point(x, y)
        self.hover(x, y)
        time.sleep(.14)
        self._post(0x204 if right else 0x201, 2 if right else 1, pos)
        try:
            time.sleep(.10)
        finally:
            self._post(0x205 if right else 0x202, 0, pos)

    def wheel(self, x, y, steps):
        self.hover(x, y)
        pt = w.POINT(x, y)
        checked(client_to_screen(self.hwnd, c.byref(pt)))
        time.sleep(.12)
        for _ in range(abs(steps)):
            self._post(0x20A, ((120 if steps > 0 else -120) & 0xffff) << 16,
                       ((pt.y & 0xffff) << 16) | (pt.x & 0xffff))
            time.sleep(.07)

    def press(self, key, hold=.08):
        if key.lower() not in KEYS:
            raise GameError("unknown_key", "Use a single supported game key.", keys=sorted(KEYS))
        vk = KEYS[key.lower()]
        scan = user.MapVirtualKeyW(vk, 0)
        data = 1 | (scan << 16) | ((0x21 <= vk <= 0x28) << 24)
        self._post(0x100, vk, data)
        try:
            time.sleep(hold)
        finally:
            self._post(0x101, vk, data | 0xC0000000)

    def request_close(self):
        self._post(0x10)
