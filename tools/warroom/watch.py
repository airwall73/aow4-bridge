"""On-demand, in-memory JPEG of the current, verified AoW4Agent game only.

No fallback capture, commands, session writes or background polling. The server
must additionally require a current, non-archive room binding for its route.
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as wt
from dataclasses import dataclass
from functools import lru_cache
import importlib
import importlib.util
import io
import json
import math
import os
from pathlib import Path
import re
import sys
import threading
import time

if __package__:
    from . import launcher
else:
    import launcher


_BRIDGE = launcher.BRIDGE / "python" / "aow4_agent"
_DESKTOP = "AoW4Agent"
_WINDOW = "Triumph Studios Game"
_CLIENT = (1902, 1233)
_WIDTH = 1280
_PERIOD = 1.0
_TIMEOUT = .85


def _require(condition):
    if not condition:
        raise ValueError("unverified game window")


@lru_cache(maxsize=1)
def _bridge():
    # The CLI caches its thread desktop as a module global. Use a distinct
    # module so an HTTP worker can never reuse or change the CLI's binding.
    name = "_warroom_private_aow4_agent"
    _require(os.name == "nt" and _BRIDGE.resolve(strict=True) == _BRIDGE)
    for filename in ("__init__.py", "paths.py", "win32.py"):
        file = _BRIDGE / filename
        _require(file.resolve(strict=True) == file)
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(name, _BRIDGE / "__init__.py")
        pkg = importlib.util.module_from_spec(spec)
        sys.modules[name] = pkg
        spec.loader.exec_module(pkg)
    pkg = sys.modules[name]
    _require(Path(pkg.__file__) == _BRIDGE / "__init__.py" and isinstance(getattr(pkg, "__version__", None), str))
    paths = importlib.import_module(name + ".paths")
    win = importlib.import_module(name + ".win32")
    _require(Path(win.__file__) == _BRIDGE / "win32.py" and Path(paths.__file__) == _BRIDGE / "paths.py")
    _require(win.DESKTOP == _DESKTOP and win.CLASS == _WINDOW)
    # Only the known local install and profile. Never open paths provided by a request.
    installed = paths.Paths.discover()
    exe, config = installed.exe, installed.config
    _require(all(callable(getattr(win, k, None)) for k in
                 ("api","checked","image_path","close_handle","Window","find_window","owner")))
    _require(exe.resolve(strict=True) == exe and exe.is_file())
    return win, exe, config


@dataclass(frozen=True)
class _Identity:
    tag: str
    pid: int
    exe: Path
    started: float


def _identity(run, data, exe, config):
    _require(isinstance(data, dict))
    tag = data.get("id")
    pid = data.get("pid")
    started = data.get("started")
    _require(isinstance(tag, str) and re.fullmatch("[0-9a-f]{12}", tag))
    _require(type(pid) is int and 0 < pid < 2**32)
    _require(type(started) in (int, float) and math.isfinite(started) and started > 0)
    _require(data.get("restore_pending") is True and data.get("build_verified") is True
             and data.get("closed") is None)
    _require(exe.name.casefold() == "aow4.exe" and Path(data["exe"]) == exe)
    _require(Path(data["config"]) == config
             and Path(data["backup"]) == run / "agent" / "backups" / (tag + ".cfg"))
    return _Identity(tag, pid, exe, started)


def _session(run):
    _require(run == launcher.current_run())
    path = run / "agent" / "session.json"
    _require(path.resolve(strict=True) == path and path.is_file())
    with path.open("rb") as f:
        blob = f.read(65537)
    _require(len(blob) <= 65536)
    data = json.loads(blob)
    _, exe, config = _bridge()
    return _identity(run, data, exe, config)


@contextmanager
def _process(win, ident):
    # Keep the handle open through capture and check creation time to reject PID reuse.
    open_process = win.api(win.kernel, "OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)
    handle = win.checked(open_process(0x1000 | 0x100000, False, ident.pid))
    try:
        times = win.api(win.kernel, "GetProcessTimes", wt.BOOL, wt.HANDLE,
                        *([ct.POINTER(wt.FILETIME)] * 4))
        wait = win.api(win.kernel, "WaitForSingleObject", wt.DWORD, wt.HANDLE, wt.DWORD)
        creation, exit_time, kernel, user = [wt.FILETIME() for _ in range(4)]
        win.checked(times(handle, *(ct.byref(t) for t in (creation, exit_time, kernel, user))))
        created = ((creation.dwHighDateTime << 32) | creation.dwLowDateTime) / 1e7 - 11644473600
        _require(-.25 <= created - ident.started <= 5.0)
        _require(wait(handle, 0) == 258 and win.image_path(ident.pid) == ident.exe)
        yield
        _require(wait(handle, 0) == 258 and win.image_path(ident.pid) == ident.exe)
    finally:
        win.close_handle(handle)


def _desktop_name(win, handle):
    info = win.api(win.user, "GetUserObjectInformationW", wt.BOOL, wt.HANDLE, ct.c_int,
                   wt.LPVOID, wt.DWORD, ct.POINTER(wt.DWORD))
    name = ct.create_unicode_buffer(256)
    used = wt.DWORD()
    win.checked(info(handle, 2, name, ct.sizeof(name), ct.byref(used)))
    return name.value


def _thread_desktop(win, tid):
    get = win.api(win.user, "GetThreadDesktop", wt.HDESK, wt.DWORD)
    return win.checked(get(tid))  # borrowed, do not close


@contextmanager
def _desktop(win):
    """Attach this private, short-lived worker. No right to switch display desktops."""
    _require(win._desktop is None)
    tid = win.api(win.kernel, "GetCurrentThreadId", wt.DWORD)()
    previous = _thread_desktop(win, tid)
    opening = win.api(win.user, "OpenDesktopW", wt.HDESK, wt.LPCWSTR, wt.DWORD, wt.BOOL, wt.DWORD)
    bind = win.api(win.user, "SetThreadDesktop", wt.BOOL, wt.HDESK)
    close = win.api(win.user, "CloseDesktop", wt.BOOL, wt.HDESK)
    desk = win.checked(opening(_DESKTOP, 0, False, 0x0041))  # enumerate + read objects
    try:
        _require(_desktop_name(win, desk) == _DESKTOP)
        win.checked(bind(desk))
        try:
            _require(_desktop_name(win, _thread_desktop(win, tid)) == _DESKTOP)
            win._desktop = desk  # suppress the CLI's process-lifetime desktop() opener
            yield
        finally:
            win._desktop = None
            win.checked(bind(previous))
    finally:
        win.checked(close(desk))


def _on_desktop(win, hwnd):
    # GetThreadDesktop can be denied for threads in another process. Confirm
    # membership via handles enumerated on the explicitly opened agent desktop.
    callback = ct.WINFUNCTYPE(wt.BOOL, wt.HWND, wt.LPARAM)
    enumerate_windows = win.api(win.user, "EnumDesktopWindows", wt.BOOL, wt.HDESK,
                                callback, wt.LPARAM)
    found = False

    @callback
    def check(candidate, _):
        nonlocal found
        if candidate == hwnd:
            found = True
        return True

    _require(win._desktop and _desktop_name(win, win._desktop) == _DESKTOP)
    win.checked(enumerate_windows(win._desktop, check, 0))
    return found


def _verify(win, window, ident):
    _require(window.hwnd and window.pid == ident.pid and window.size == _CLIENT)
    pid = wt.DWORD()
    tid = win.owner(window.hwnd, ct.byref(pid))
    _require(tid and pid.value == ident.pid and win.find_window(_WINDOW, None) == window.hwnd)
    _require(_on_desktop(win, window.hwnd))


def _jpeg(image):
    from PIL import Image
    _require(image.size == _CLIENT and image.mode == "RGB")
    height = round(image.height * _WIDTH / image.width)
    with image.resize((_WIDTH, height), Image.Resampling.BILINEAR) as small, io.BytesIO() as out:
        small.save(out, format="JPEG", quality=76, subsampling=2)
        return out.getvalue()


def _read(run, deadline, mark):
    ident = _session(run)
    win, _, _ = _bridge()
    # Avoid the command mutex: a passive viewer must never block or reject a CLI action.
    image = None
    try:
        with _process(win, ident), _desktop(win):
            window = win.Window(ident.exe, ident.pid)
            _verify(win, window, ident)
            _require(_session(run) == ident and time.monotonic() < deadline)
            mark()
            image = window.capture()  # PrintWindow(client) only, never a screen grab
            _verify(win, window, ident)
        result = _jpeg(image)
        _require(_session(run) == ident)
        return result
    finally:
        if image is not None:
            image.close()


class _Sampler:
    def __init__(self):
        self.gate = threading.Lock()
        self.next_at = 0.0

    def mark(self):
        self.next_at = time.monotonic() + _PERIOD

    def get(self, run):
        if not self.gate.acquire(blocking=False):
            return None
        now = time.monotonic()
        if now < self.next_at:
            self.gate.release()
            return None
        self.mark()
        result = []

        def sample():
            try:
                result.append(_read(run, now + _TIMEOUT, self.mark))
            except Exception:
                # Never send a fallback, stale frame, session details or a native error.
                pass
            finally:
                self.gate.release()

        # PrintWindow is synchronous. If a renderer stalls, the one worker keeps
        # the gate until it exits. No follow-on work accumulates or affects the CLI.
        try:
            worker = threading.Thread(target=sample, name="aow4-watch", daemon=True)
            worker.start()
        except (RuntimeError, OSError):
            self.gate.release()
            return None
        worker.join(_TIMEOUT)
        if worker.is_alive() or not result:
            return None
        return result[0]


_sampler = _Sampler()


def frame(run: Path) -> bytes | None:
    """At most one capture/sec across requests. None means unavailable, busy or throttled."""
    if os.name != "nt":
        return None
    return _sampler.get(Path(run).absolute())
