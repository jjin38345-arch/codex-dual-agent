"""Stop only our own Sidecar when its original host or plugin build retires."""
from __future__ import annotations

from contextlib import contextmanager
import os
from pathlib import Path
import sys

from .base import read_json


def _parent(rows, parent, launcher):
    # A Windows venv launcher waits on the real interpreter. Monitoring it alone
    # leaves the child running forever after the language server has exited.
    info = rows.get(parent)
    if not info:
        return None
    name, owner = info
    if launcher and name.casefold() in ("python.exe", "pythonw.exe"):
        return owner
    return parent


@contextmanager
def _windows_host():
    import ctypes as c
    from ctypes import wintypes as w

    class Process(c.Structure):
        _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD),
                    ("heap", c.c_size_t), ("module", w.DWORD), ("threads", w.DWORD),
                    ("parent", w.DWORD), ("priority", w.LONG), ("flags", w.DWORD),
                    ("name", w.WCHAR * 260)]

    kernel = c.WinDLL("kernel32", use_last_error=True)
    def api(name, result, *args):
        fn = getattr(kernel, name)
        fn.restype, fn.argtypes = result, args
        return fn

    close = api("CloseHandle", w.BOOL, w.HANDLE)
    snapshot = api("CreateToolhelp32Snapshot", w.HANDLE, w.DWORD, w.DWORD)
    first = api("Process32FirstW", w.BOOL, w.HANDLE, c.POINTER(Process))
    advance = api("Process32NextW", w.BOOL, w.HANDLE, c.POINTER(Process))
    open_process = api("OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    wait = api("WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
    times = api("GetProcessTimes", w.BOOL, w.HANDLE, *([c.POINTER(w.FILETIME)] * 4))
    current = api("GetCurrentProcess", w.HANDLE)

    def created(handle):
        fields = [w.FILETIME() for _ in range(4)]
        if not times(handle, *(c.byref(v) for v in fields)):
            raise c.WinError(c.get_last_error())
        return fields[0].dwHighDateTime << 32 | fields[0].dwLowDateTime

    snap = snapshot(2, 0)  # TH32CS_SNAPPROCESS
    if snap == w.HANDLE(-1).value:
        raise c.WinError(c.get_last_error())
    try:
        row = Process()
        row.size = c.sizeof(row)
        rows = {}
        ok = first(snap, c.byref(row))
        while ok:
            rows[row.pid] = (row.name, row.parent)
            ok = advance(snap, c.byref(row))
        if c.get_last_error() != 18:  # ERROR_NO_MORE_FILES
            raise c.WinError(c.get_last_error())
    finally:
        close(snap)
    owner = _parent(rows, os.getppid(), sys.prefix != sys.base_prefix)
    if not owner or owner not in rows:
        yield lambda: False
        return
    # A handle refers to the original process even if its PID is later reused.
    handle = open_process(0x100000 | 0x1000, False, owner)  # synchronize and query only
    if not handle:
        raise c.WinError(c.get_last_error())
    try:
        original = created(handle) <= created(current())
        yield lambda: original and wait(handle, 0) == 258  # WAIT_TIMEOUT
    finally:
        close(handle)


@contextmanager
def lifetime(sidecar, root):
    if not sidecar:
        yield lambda: True
        return
    build = os.environ.get("CDA_BUILD")
    manifest = Path(root) / "sidecars/room/sidecar.json"

    def installed():
        if not build:
            return True
        try:
            cfg = read_json(manifest, {})
            return cfg.get("env", {}).get("CDA_BUILD") == build
        except (ValueError, OSError, AttributeError):
            return False

    if os.name == "nt":
        with _windows_host() as alive:
            yield lambda: alive() and installed()
    else:
        original = os.getppid()
        yield lambda: os.getppid() == original and installed()
