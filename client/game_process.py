"""Cross-platform detection of the Lightyear Frontier game process."""
from __future__ import annotations

import os
import pathlib
import subprocess
import sys

GAME_PROCESS_NAMES = ('farmech-win64-shipping.exe', 'lightyearfrontier.exe', 'lightyearfrontier-win64-shipping.exe')


def _linux_process_names() -> list[str]:
    names = []
    proc = pathlib.Path('/proc')
    try:
        entries = list(proc.iterdir())
    except OSError:
        return names
    for entry in entries:
        if not entry.name.isdigit():
            continue
        try:
            cmdline = (entry / 'cmdline').read_bytes()
        except OSError:
            continue
        if not cmdline:
            continue
        argv0 = cmdline.split(b'\0', 1)[0].decode('utf8', 'ignore')
        name = argv0.replace('\\', '/').rsplit('/', 1)[-1]
        if name:
            names.append(name.lower())
    return names


def _windows_process_names() -> list[str]:
    try:
        import ctypes
        from ctypes import wintypes
    except Exception:
        return []
    names = []
    TH32CS_SNAPPROCESS = 0x00000002
    INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

    class PROCESSENTRY32W(ctypes.Structure):
        _fields_ = [
            ('dwSize', wintypes.DWORD),
            ('cntUsage', wintypes.DWORD),
            ('th32ProcessID', wintypes.DWORD),
            ('th32DefaultHeapID', ctypes.c_size_t),
            ('th32ModuleID', wintypes.DWORD),
            ('cntThreads', wintypes.DWORD),
            ('th32ParentProcessID', wintypes.DWORD),
            ('pcPriClassBase', ctypes.c_long),
            ('dwFlags', wintypes.DWORD),
            ('szExeFile', wintypes.WCHAR * 260),
        ]

    kernel32 = ctypes.windll.kernel32
    kernel32.CreateToolhelp32Snapshot.argtypes = [wintypes.DWORD, wintypes.DWORD]
    kernel32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    kernel32.Process32FirstW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32FirstW.restype = wintypes.BOOL
    kernel32.Process32NextW.argtypes = [wintypes.HANDLE, ctypes.POINTER(PROCESSENTRY32W)]
    kernel32.Process32NextW.restype = wintypes.BOOL
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CloseHandle.restype = wintypes.BOOL
    snapshot = kernel32.CreateToolhelp32Snapshot(TH32CS_SNAPPROCESS, 0)
    if not snapshot or snapshot == INVALID_HANDLE_VALUE:
        return names
    try:
        entry = PROCESSENTRY32W()
        entry.dwSize = ctypes.sizeof(PROCESSENTRY32W)
        if kernel32.Process32FirstW(snapshot, ctypes.byref(entry)):
            while True:
                names.append(entry.szExeFile.lower())
                if not kernel32.Process32NextW(snapshot, ctypes.byref(entry)):
                    break
    finally:
        kernel32.CloseHandle(snapshot)
    return names


def _ps_process_names() -> list[str]:
    try:
        result = subprocess.run(['ps', '-axo', 'comm='], capture_output=True, text=True, timeout=2)
    except (OSError, subprocess.SubprocessError):
        return []
    return [os.path.basename(line.strip()).lower() for line in result.stdout.splitlines() if line.strip()]


def running_process_names() -> list[str]:
    if sys.platform.startswith('linux'):
        return _linux_process_names()
    if sys.platform == 'win32':
        return _windows_process_names()
    return _ps_process_names()


def game_process_running() -> bool:
    names = set(running_process_names())
    return any(name in names for name in GAME_PROCESS_NAMES)
