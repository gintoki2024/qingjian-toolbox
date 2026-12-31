"""Phase 3A removal, modularity and startup contracts."""
import ast
import os
from pathlib import Path
import subprocess
import sys
from unittest.mock import patch

import pytest
from PySide6.QtWidgets import QMainWindow

from qingjian import water_clock, workleaf
from qingjian.app import Window
from qingjian.app_converter import ConverterControllerMixin
from qingjian.app_panels import PanelsControllerMixin
from qingjian.app_tasks import TasksControllerMixin


ROOT = Path(__file__).resolve().parents[1]


def test_retired_sources_and_imports_are_gone():
    retired = {
        "notebook_ui", "notebook_runtime", "notebook_store", "reminder_schedule",
        "calendar_index", "notebook_calendar", "glass", "lunar_python",
    }
    assert not (ROOT / "lunar_python").exists()
    for name in retired:
        assert not (ROOT / "qingjian" / f"{name}.py").exists()
    for name in ("waterclock", "workleaf"):
        assert not (ROOT / "qingjian" / "assets" / name).exists()
    files = list(ROOT.glob("*.py"))
    for folder in ("qingjian", "launcher", "macos_build", "tests"):
        files.extend((ROOT / folder).rglob("*.py"))
    for file in files:
        tree = ast.parse(file.read_text(encoding="utf-8-sig"), filename=str(file))
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                names = [alias.name for alias in node.names]
                if isinstance(node, ast.ImportFrom) and node.module:
                    names.append(node.module)
                for name in names:
                    assert retired.isdisjoint(name.split(".")), (file, node.lineno, name)


@pytest.mark.parametrize("module,key,exe,variable", [
    (workleaf, "workleaf", "WorkLeaf.exe", "QINGJIAN_WORKLEAF_PATH"),
    (water_clock, "clock", "WaterflowClock.exe", "QINGJIAN_WATERCLOCK_PATH"),
])
def test_external_entry(module, key, exe, variable, tmp_path, monkeypatch):
    find = getattr(module, "find_installed_" + key)
    launch = getattr(module, "launch_" + key)
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    monkeypatch.delenv("ProgramFiles", raising=False)
    monkeypatch.delenv(variable, raising=False)
    installed = tmp_path / "Programs" / Path(exe).stem / exe
    installed.parent.mkdir(parents=True)
    installed.touch()
    override = tmp_path / exe
    override.touch()
    with patch.object(module, "_restore_windows_" + key, return_value=False), \
            patch("shutil.which", return_value=None) as which, patch("subprocess.Popen") as start:
        assert find() == installed
        which.return_value = str(override)
        assert find() == override
        monkeypatch.setenv(variable, str(installed))
        assert find() == installed
        launch()
        assert start.call_args.args[0][0] == str(installed)
        if module is workleaf:
            assert "--no-lan" in start.call_args.args[0]
            assert start.call_args.kwargs["env"]["WORKLEAF_DISABLE_LAN"] == "1"
        installed.unlink()
        which.return_value = None
        assert find() is None
        with pytest.raises(FileNotFoundError, match=variable):
            launch()
        start.assert_called_once()


def test_window_controllers():
    assert Window.__bases__ == (
        ConverterControllerMixin, PanelsControllerMixin, TasksControllerMixin, QMainWindow,
    )
    for cls, names in [
        (PanelsControllerMixin, "ensure_mode_panel build_word get_options apply_options save_redaction_memory"),
        (TasksControllerMixin, "start_task launch_tool on_complete open_interactive_tool retry_failed"),
    ]:
        for name in names.split():
            assert getattr(Window, name) is vars(cls)[name]
    assert len((ROOT / "qingjian/app.py").read_text(encoding="utf-8").splitlines()) <= 1200


def test_fresh_import_and_home_widget_budget(tmp_path):
    code = """
import sys
from pathlib import Path
from qingjian.app import Window
heavy = {"PIL", "bs4", "docx", "lxml", "openpyxl", "requests"}
assert not heavy.intersection(sys.modules), heavy.intersection(sys.modules)
from PySide6.QtWidgets import QApplication
app = QApplication([])
window = Window(start_home=True, data_path=Path(sys.argv[1]) / "profile.json")
print(len(app.allWidgets()))
window.close()
"""
    result = subprocess.run(
        [sys.executable, "-c", code, str(tmp_path)], cwd=ROOT, check=True,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, stdout=subprocess.PIPE, timeout=30,
    )
    assert 0 < int(result.stdout) <= 350
