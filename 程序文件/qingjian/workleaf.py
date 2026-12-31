"""Launch an independently installed copy of 青叶工作簿."""
from __future__ import annotations

import sys
from pathlib import Path

from .external_apps import find_application, launch_application


_WINDOWS_TITLE_PREFIXES = ("青叶工作簿",)


def _restore_windows_workleaf() -> bool:
    """Bring an already-running 青叶工作簿 window to the foreground."""
    import ctypes
    from ctypes import wintypes

    user = ctypes.WinDLL("user32", use_last_error=True)
    EnumWindowsProc = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user.EnumWindows.argtypes = [EnumWindowsProc, wintypes.LPARAM]
    user.EnumWindows.restype = wintypes.BOOL
    user.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user.GetWindowTextLengthW.restype = ctypes.c_int
    user.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetWindowTextW.restype = ctypes.c_int
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.GetClassNameW.restype = ctypes.c_int
    user.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
    user.SetForegroundWindow.argtypes = [wintypes.HWND]

    found_hwnd = [None]

    def _callback(hwnd, _lparam):
        length = user.GetWindowTextLengthW(hwnd)
        if length <= 0:
            return True
        title_buf = ctypes.create_unicode_buffer(length + 1)
        user.GetWindowTextW(hwnd, title_buf, length + 1)
        title = title_buf.value
        if any(title.startswith(prefix) for prefix in _WINDOWS_TITLE_PREFIXES) and "警报" not in title:
            cls_buf = ctypes.create_unicode_buffer(256)
            user.GetClassNameW(hwnd, cls_buf, len(cls_buf))
            if cls_buf.value.startswith("WindowsForms10.Window."):
                found_hwnd[0] = hwnd
                return False
        return True

    user.EnumWindows(EnumWindowsProc(_callback), 0)
    if found_hwnd[0]:
        user.ShowWindowAsync(found_hwnd[0], 9)  # SW_RESTORE
        user.SetForegroundWindow(found_hwnd[0])
        return True
    return False


def find_installed_workleaf() -> Path | None:
    return find_application("QINGJIAN_WORKLEAF_PATH", "WorkLeaf.exe", ("青叶工作簿.app", "WorkLeaf.app"))


def launch_workleaf() -> None:
    if sys.platform == "win32" and _restore_windows_workleaf():
        return
    path = find_installed_workleaf()
    if path is None:
        raise FileNotFoundError(
            "未在本机检测到已安装的「青叶工作簿」。青简工具箱不再内置捆绑该程序，"
            "可单独安装后一键唤起，或通过环境变量 QINGJIAN_WORKLEAF_PATH 指定路径。"
        )
    launch_application(path, "--no-lan", environment={"WORKLEAF_DISABLE_LAN": "1"})
