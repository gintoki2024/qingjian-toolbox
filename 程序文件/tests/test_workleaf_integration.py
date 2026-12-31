"""Integration tests for independent 青叶工作簿 (WorkLeaf) discovery and launching."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import Qt
from PySide6.QtTest import QSignalSpy, QTest
from PySide6.QtWidgets import QApplication

import pytest

import qingjian.water_clock as water_clock
from qingjian.app import Window
import qingjian.workleaf as workleaf


PROJECT = Path(__file__).resolve().parents[1]


def test_windows_discovery_prefers_path_then_standard_installations(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.delenv("QINGJIAN_WORKLEAF_PATH", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.setenv("ProgramFiles", str(tmp_path / "system"))
    candidates = [
        tmp_path / "path" / "WorkLeaf.exe",
        tmp_path / "Programs" / "WorkLeaf" / "WorkLeaf.exe",
        tmp_path / "system" / "WorkLeaf" / "WorkLeaf.exe",
        tmp_path / "WorkLeaf" / "WorkLeaf.exe",
    ]
    for path in candidates:
        path.parent.mkdir(parents=True)
        path.touch()
    with patch("shutil.which", return_value=str(candidates[0])) as which:
        assert workleaf.find_installed_workleaf() == candidates[0]
        which.assert_called_once_with("WorkLeaf.exe")
        which.return_value = None
        for path in candidates[1:]:
            assert workleaf.find_installed_workleaf() == path
            path.unlink()
        monkeypatch.setattr(workleaf, "_restore_windows_workleaf", lambda: False)
        with pytest.raises(FileNotFoundError, match="未在本机检测到.*QINGJIAN_WORKLEAF_PATH"):
            workleaf.launch_workleaf()


def test_macos_launch_services(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    for var in ("QINGJIAN_WORKLEAF_PATH", "QINGJIAN_WATERCLOCK_PATH"):
        monkeypatch.delenv(var, raising=False)
    applications = tmp_path / "Applications"
    leaf = applications / "青叶工作簿.app"
    clock = applications / "水流时钟.app"
    monkeypatch.setattr(Path, "is_dir", lambda path: path in (leaf, clock))
    with patch("subprocess.run") as run:
        run.return_value.returncode = 0
        workleaf.launch_workleaf()
        assert run.call_args.args[0] == [
            "/usr/bin/open", str(leaf), "--env", "WORKLEAF_DISABLE_LAN=1", "--args", "--no-lan"
        ]
        assert run.call_args.kwargs["env"]["WORKLEAF_DISABLE_LAN"] == "1"
        water_clock.launch_clock()
        assert run.call_args.args[0] == ["/usr/bin/open", str(clock)]


def test_existing_clock_is_restored_before_discovery(monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(water_clock, "_restore_windows_clock", lambda: True)
    with patch.object(water_clock, "find_installed_clock") as discover:
        water_clock.launch_clock()
        discover.assert_not_called()


def test_app_import_does_not_eagerly_import_workleaf():
    code = (
        "import sys; "
        "import qingjian.app; "
        "print('qingjian.workleaf' in sys.modules)"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=str(PROJECT), capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == "False"


def test_workleaf_buttons_and_open_workleaf_launch(desktop_application, tmp_path):
    window = Window(start_home=True, data_path=tmp_path / "profile.json")
    window.resize(1120, 760)
    window.show()
    QApplication.processEvents()
    try:
        assert window.notebook_button.text() == "青叶工作簿"
        assert window.compact_notebook.text() == "青叶工作簿"
        assert window.home_page.personal_panel.notebook_button.text() == "青叶工作簿 ↗"

        spy = QSignalSpy(window.notebook_requested)
        next(action for action in window.extensions_menu.actions() if action.text() == "青叶工作簿").trigger()
        window.apply_compact_geometry()
        window.home_page.personal_panel.collapse_button.click()
        QApplication.processEvents()
        QTest.mouseClick(window.compact_notebook, Qt.MouseButton.LeftButton)
        QTest.mouseClick(window.home_page.personal_panel.notebook_button, Qt.MouseButton.LeftButton)
        QApplication.processEvents()
        assert spy.count() == 3

        with patch("qingjian.workleaf.launch_workleaf") as mock_launch:
            window.open_workleaf()
            mock_launch.assert_called_once_with()
    finally:
        window.close()
        window.deleteLater()
        QApplication.processEvents()


def test_launch_workleaf_restores_existing_or_starts_exe(monkeypatch, tmp_path):
    fake_exe = tmp_path / "WorkLeaf.exe"
    fake_exe.write_bytes(b"MZ")
    monkeypatch.setenv("QINGJIAN_WORKLEAF_PATH", str(fake_exe))
    monkeypatch.setattr(sys, "platform", "win32")

    # Existing running window is restored without spawning a second process.
    monkeypatch.setattr(workleaf, "_restore_windows_workleaf", lambda: True)
    with patch("subprocess.Popen") as popen:
        workleaf.launch_workleaf()
        popen.assert_not_called()

    # When not running, subprocess.Popen launches WorkLeaf.exe in --no-lan mode.
    monkeypatch.setattr(workleaf, "_restore_windows_workleaf", lambda: False)
    with patch("subprocess.Popen") as popen:
        workleaf.launch_workleaf()
        popen.assert_called_once()
        cmd = popen.call_args.args[0]
        assert cmd == [str(fake_exe), "--no-lan"]
        assert popen.call_args.kwargs["env"]["WORKLEAF_DISABLE_LAN"] == "1"
