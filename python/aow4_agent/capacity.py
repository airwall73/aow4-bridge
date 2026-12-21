"""Read-only Windows capacity sampling. No process memory access or changes."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as wt
import time


def assess(sample, demand, reserve=2048):
    """All sizes in MiB. A positive result only clears the memory screen."""
    margins = {k: int(sample[key]) - reserve - int(demand[req])
               for k, key, req in (("physical", "available", "working_set"),
                                   ("commit", "commit_free", "private"))}
    return {"memory_fit": min(margins.values()) >= 0, "reserve": reserve, "margin": margins,
            "estimate": demand, "blocking": [k for k, x in margins.items() if x < 0]}


def snapshot():
    from . import win32
    ptr = ct.c_size_t
    class Performance(ct.Structure):
        _fields_ = [("cb", wt.DWORD)] + [(field, ptr) for field in (
            "commit", "limit", "peak", "physical", "available", "cache", "kernel", "paged",
            "nonpaged", "page_size")] + [(field, wt.DWORD) for field in ("handles", "processes", "threads")]

    class Counters(ct.Structure):
        _fields_ = [("cb", wt.DWORD), ("faults", wt.DWORD)] + [(key, ptr) for key in (
            "peak_working_set", "working_set", "peak_paged", "paged", "peak_nonpaged", "nonpaged",
            "pagefile", "peak_private", "private")]

    psapi = ct.WinDLL("psapi", use_last_error=True)
    info = Performance()
    info.cb = ct.sizeof(info)
    win32.checked(win32.api(psapi, "GetPerformanceInfo", wt.BOOL, ct.POINTER(Performance), wt.DWORD)(
        ct.byref(info), info.cb))
    data = {key: getattr(info, key) * info.page_size // (1 << 20)
            for key in ("physical", "available", "commit", "limit")}
    data["commit_free"] = (info.limit - info.commit) * info.page_size // (1 << 20)
    data["games"] = []
    for pid in win32.game_pids():
        handle = win32.api(win32.kernel, "OpenProcess", wt.HANDLE, wt.DWORD, wt.BOOL, wt.DWORD)(
            0x1000, False, pid)
        if not handle:
            data["games"].append({"pid": pid, "unavailable": True})
            continue
        try:
            counters = Counters()
            counters.cb = ct.sizeof(counters)
            ok = win32.api(psapi, "GetProcessMemoryInfo", wt.BOOL, wt.HANDLE, ct.POINTER(Counters),
                           wt.DWORD)(handle, ct.byref(counters), counters.cb)
            row = {key: (getattr(counters, key) + (1 << 20) - 1) // (1 << 20) for key in
                   ("private", "working_set", "peak_private", "peak_working_set")} if ok else {"unavailable": True}
            data["games"].append(dict(row, pid=pid))
        finally:
            win32.close_handle(handle)
    return data


def capacity(count=1, reserve=2048):
    rows = []
    for i in range(count):
        if i:
            time.sleep(1)
        rows.append(snapshot())
    mins = {k: min(r[k] for r in rows) for k in ("available", "commit_free")}
    result = {"unit": "MiB", "samples": count, "last": rows[-1], "minimum": mins,
              "additional_instance": None}
    games = rows[-1]["games"]
    if games and all("private" in g for g in games):
        demand = {k: max(g["peak_" + k] for g in games) for k in ("working_set", "private")}
        result["additional_instance"] = assess(mins, demand, reserve)
    return result
