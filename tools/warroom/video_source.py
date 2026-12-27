"""One verified AoW4Agent window -> caller-owned PyAV frames, no input or storage.

Use the entire with block on one dedicated thread. The caller paces grab(),
ends the context on disconnect, and handles exceptions by stopping the stream.
A busy single-frame viewer raises BlockingIOError at entry. No fallback exists.
"""
from __future__ import annotations

from contextlib import contextmanager
import ctypes as ct
from ctypes import wintypes as wt
from pathlib import Path
import threading

if __package__:
    from . import watch
else:
    import watch


@contextmanager
def _surface(win, window, av):
    """Reuse one target-compatible GDI context and top-down, 32-bit DIB."""
    width, height = window.size
    hwnd = window.hwnd
    watch._require(hwnd and (width, height) == watch._CLIENT)
    make = win.api(win.gdi, "CreateDIBSection", wt.HBITMAP, wt.HDC, wt.LPVOID,
                   wt.UINT, ct.POINTER(ct.c_void_p), wt.HANDLE, wt.DWORD)
    flush = win.api(win.gdi, "GdiFlush", wt.BOOL)
    hung = win.api(win.user, "IsHungAppWindow", wt.BOOL, wt.HWND)
    first = av.VideoFrame(width, height, "bgr0")
    stride = first.planes[0].line_size
    watch._require(width * 4 <= stride <= width * 4 + 512 and stride % 4 == 0)
    size = stride * height
    # Include only PyAV's row padding to make a single native copy possible.
    info = (wt.DWORD * 11)(40, stride // 4, (-height) & 0xffffffff, 0x200001, 0, size)
    bits = ct.c_void_p()
    target_dc = win.checked(win.get_dc(hwnd))
    try:
        dc = win.checked(win.create_dc(target_dc))
    finally:
        win.release_dc(hwnd, target_dc)
    bitmap = previous = None
    try:
        bitmap = win.checked(make(dc, info, 0, ct.byref(bits), None, 0))
        watch._require(bits.value)
        old = win.checked(win.select_object(dc, bitmap))
        watch._require(old != wt.HANDLE(-1).value)
        previous = old

        def capture():
            nonlocal first
            watch._require(bits.value and not hung(hwnd))
            frame = first if first is not None else av.VideoFrame(width, height, "bgr0")
            first = None
            plane = frame.planes[0]
            watch._require(plane.line_size == stride and plane.buffer_size >= size and plane.buffer_ptr)
            # No stale pixels, shared AV buffers, BitBlt or screen/DC fallback.
            ct.memset(bits.value, 0, size)
            watch._require(window.hwnd == hwnd and window._check() == (width, height))
            win.checked(win.print_window(hwnd, dc, 3))  # client only + render full content
            win.checked(flush())
            ct.memmove(plane.buffer_ptr, bits.value, size)
            return frame

        yield capture
    finally:
        first = None
        bits.value = None
        if previous:
            win.select_object(dc, previous)
        win.delete_dc(dc)
        if bitmap:
            win.delete_object(bitmap)


@contextmanager
def source(run: Path):
    """Yield grab() -> av.VideoFrame in bgr0. Any failed check invalidates grab."""
    gate = watch._sampler.gate
    if not gate.acquire(blocking=False):
        raise BlockingIOError("game viewer busy")
    try:
        import av
        run = Path(run).absolute()
        owner = threading.get_ident()
        ident = watch._session(run)
        win, _, _ = watch._bridge()
        # The outer process handle pins this instance. The inner, per-frame
        # checks also reject an exit, changed image or recycled PID immediately.
        with watch._process(win, ident), watch._desktop(win):
            window = win.Window(ident.exe, ident.pid)
            watch._verify(win, window, ident)
            hwnd = window.hwnd
            tid = win.owner(hwnd, None)
            desk = win._desktop
            worker = win.api(win.kernel, "GetCurrentThreadId", wt.DWORD)()
            watch._require(tid and desk)

            def verify():
                watch._require(win._desktop == desk and window.hwnd == hwnd
                               and win.owner(hwnd, None) == tid)
                watch._require(watch._desktop_name(win, watch._thread_desktop(win, worker))
                               == watch._DESKTOP)
                watch._require(window._check() == watch._CLIENT)
                watch._verify(win, window, ident)
                watch._require(watch._session(run) == ident)

            with _surface(win, window, av) as capture:
                active = True

                def grab():
                    nonlocal active
                    if not active:
                        raise RuntimeError("video source closed")
                    active = False
                    watch._require(threading.get_ident() == owner)
                    with watch._process(win, ident):
                        verify()
                        frame = capture()
                        verify()
                    active = True
                    return frame

                try:
                    yield grab
                finally:
                    active = False
    finally:
        gate.release()
