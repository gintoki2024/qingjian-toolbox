"""Launch an independently installed copy of 水流时钟."""
from __future__ import annotations

import sys
from pathlib import Path

from .external_apps import find_application, launch_application


def _restore_windows_clock() -> bool:
    import ctypes
    from ctypes import wintypes

    user = ctypes.WinDLL("user32", use_last_error=True)
    user.FindWindowExW.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    user.FindWindowExW.restype = wintypes.HWND
    user.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user.ShowWindowAsync.argtypes = [wintypes.HWND, ctypes.c_int]
    user.SetForegroundWindow.argtypes = [wintypes.HWND]
    window = None
    while True:
        window = user.FindWindowExW(None, window, None, "水流时钟")
        if not window:
            return False
        name = ctypes.create_unicode_buffer(256)
        user.GetClassNameW(window, name, len(name))
        if name.value.startswith("WindowsForms10.Window."):
            user.ShowWindowAsync(window, 9)  # SW_RESTORE
            user.SetForegroundWindow(window)
            return True


def find_installed_clock() -> Path | None:
    return find_application("QINGJIAN_WATERCLOCK_PATH", "WaterflowClock.exe", ("水流时钟.app",))


def launch_clock() -> None:
    if sys.platform == "win32" and _restore_windows_clock():
        return
    path = find_installed_clock()
    if path is None:
        raise FileNotFoundError(
            "未在本机检测到已安装的「水流时钟」。青简工具箱不再内置捆绑该程序，"
            "可单独安装后一键唤起，或通过环境变量 QINGJIAN_WATERCLOCK_PATH 指定路径。"
        )
    launch_application(path)
