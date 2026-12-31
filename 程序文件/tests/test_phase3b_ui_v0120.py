"""Phase 3B contracts for the wide workbench and independent conversion window."""
import json
import os
from datetime import datetime, timedelta
from pathlib import Path
import subprocess
import sys

import pytest
from PySide6.QtCore import QMargins, QRect, Qt
from PySide6.QtWidgets import QApplication, QLabel, QPushButton

from build_cmd import build_metadata
from qingjian import __version__
from qingjian.app import Window
from qingjian.converter_ui import build_converter_stylesheet
from qingjian.duplicates_ui import DuplicatesDialog
from qingjian.profile import DEFAULT_PINNED_TOOLS, ProfileStore, display_safe_folder
from qingjian.theme import build_stylesheet
from qingjian.theme_tokens import tokens_for
from qingjian.window_layout import wide_window_geometry
from qingjian.workbench import PinnedToolsDialog, TOOL_ITEMS


@pytest.fixture
def window(tmp_path, desktop_application):
    previous_style = desktop_application.styleSheet()
    main = Window(start_home=True, data_path=tmp_path / "profile.json")
    main.show()
    QApplication.processEvents()
    yield main
    if main.converter_window:
        main.converter_window.shutdown()
        main.converter_window.deleteLater()
    main.close()
    main.deleteLater()
    if desktop_application.styleSheet() != previous_style:
        desktop_application.setStyleSheet(previous_style)


def test_wide_start_and_compact_restart(window, tmp_path):
    screen = QRect(-1600, 0, 1600, 900)
    assert wide_window_geometry(screen, QMargins()) == QRect(-1340, 100, 1080, 700)
    assert wide_window_geometry(QRect(0, 0, 24, 30)).isValid()
    available = window.screen().availableGeometry()
    assert window.appearance.window_mode == "wide"
    assert window.frameGeometry().size() == wide_window_geometry(available, QMargins()).size()
    window.setGeometry(35, 45, 980, 620)
    QApplication.processEvents()
    saved = window.geometry()
    assert window.home_page.quick_grid.columns == 3
    window.home_page.compact_toggle_button.click()
    QApplication.processEvents()
    assert window.appearance.window_mode == "compact"
    assert window.frameGeometry().width() <= available.width() // 3
    assert window.home_page.quick_grid.columns == 2
    window.appearance.flush()
    window.hide()
    other = Window(start_home=True, data_path=tmp_path / "profile.json")
    try:
        other.show()
        QApplication.processEvents()
        assert other.appearance.window_mode == "compact"
        assert other.compact_expand.isVisible()
        other.compact_expand.click()
        QApplication.processEvents()
        assert other.appearance.window_mode == "wide"
        assert other.geometry() == saved
    finally:
        other.close()
        other.deleteLater()


def test_sidebar_routes_and_status(window):
    window.resize(1080, 700)
    QApplication.processEvents()
    assert window.sidebar.isVisible()
    nav = window.surface_buttons
    assert list(nav) == ["home", "doc", "table", "media", "file", "workflow", "all", "history", "presets"]
    assert [button.text() for button in nav.values()] == [
        "首页", "Word 与公文", "Excel 表格", "PDF 与图片", "文件管理", "组合流程", "全部工具", "处理记录", "常用方案",
    ]
    assert window.extensions_button.text() == "扩展工具 ▾"
    assert [item.text() for item in window.extensions_button.menu().actions()] == [
        "青叶工作簿", "水流时钟", "外观与窗口吸附", "使用说明与能力范围", "转换格式与字段说明",
    ]
    assert window.status_pill.objectName() == "statusPill"
    assert window.status_pill.text() == "● 本机就绪 · v0.12.0"
    window.set_busy(True)
    assert "就绪" not in window.status_pill.text()
    window.set_busy(False)
    for key in ("doc", "table", "media", "file", "all"):
        nav[key].click()
        assert window.content_stack.currentWidget() is window.catalog_page
        assert window.catalog_page.current_group == key
        assert nav[key].isChecked() and window.nav_scroll.isHidden()
    nav["workflow"].click()
    assert window.mode == "workflow" and window.content_stack.currentWidget() is window.job_page
    for key in ("history", "presets", "home"):
        nav[key].click()
        assert window.content_stack.currentWidget() is window.surfaces[key]
        assert nav[key].isChecked()
    window.converter_button.click()
    assert window.converter_window.isVisible()


def test_quick_tools_and_profile(window, tmp_path, monkeypatch):
    home = window.home_page
    assert home.personal_panel.collapsed
    assert tuple(home.quick_cards) == DEFAULT_PINNED_TOOLS
    assert len(home.quick_cards) == 6
    assert f"{len(TOOL_ITEMS)} 项" in home.catalog_button.text()
    assert "27 项" not in Path(sys.modules[home.__module__].__file__).read_text(encoding="utf-8")
    opened = []
    home.quick_tool_requested.connect(opened.append)
    for key, card in home.quick_cards.items():
        card.click()
        assert opened[-1] == key
        assert window.content_stack.currentWidget() is window.job_page
        window.show_surface("home")
    def customize(dialog):
        for index in range(2, 6):
            dialog.tools.item(index).setCheckState(Qt.CheckState.Unchecked)
        next(b for b in dialog.findChildren(QPushButton) if b.text() == "下移").click()
        return dialog.DialogCode.Accepted

    monkeypatch.setattr(PinnedToolsDialog, "exec", customize)
    home.customize_button.click()
    custom = ["convert", "official"]
    assert list(home.quick_cards) == custom
    saved = ProfileStore(tmp_path / "profile.json")
    assert saved.pinned_tools == custom
    saved.reset_pinned_tools()
    assert tuple(ProfileStore(tmp_path / "profile.json").pinned_tools) == DEFAULT_PINNED_TOOLS


def test_recent_folders_privacy_and_visibility(window, tmp_path):
    home = window.home_page
    folder = r"D:\私密部门\青简处理结果\青简处理_20261231_130722"
    safe = r"…\青简处理结果\青简处理_20261231_130722"
    assert display_safe_folder(folder) == safe
    assert display_safe_folder("/private/a/b/c") == r"…\b\c"
    rows = [dict(title=f"任务{i}", status="完成", output_count=2, folder=folder,
                 created="2026-12-31 13:07:22", mode="image") for i in range(5)]
    home.open_folder_requested.disconnect(window._open_folder)
    opened = []
    home.open_folder_requested.connect(opened.append)
    home.set_recent_history(rows)
    QApplication.processEvents()
    labels = [label.text() for label in home.history_section.findChildren(QLabel)]
    assert safe in labels and "任务4" not in labels
    assert "私密部门" not in "".join(labels)
    actions = [button for button in home.history_section.findChildren(QPushButton)
               if button.text() == "打开目录" and button.isVisible()]
    assert len(actions) == 4
    actions[0].click()
    assert opened == [folder]
    for expected in (False, True):
        home.history_toggle.click()
        assert home.rows.count() == (4 if expected else 0)
        assert ProfileStore(tmp_path / "profile.json").show_home_history is expected
        assert home.history_toggle.text() == ("隐藏" if expected else "显示")


def test_live_theme_for_main_converter_and_duplicates(window, desktop_application):
    duplicates = DuplicatesDialog([], {}, window)
    duplicates.show()
    for theme in ("dark", "light"):
        window.home_page.theme_button.click()
        if window.converter_window is None:
            window.show_converter()
        QApplication.processEvents()
        assert desktop_application.styleSheet() == build_stylesheet(theme)
        floating = window.converter_window
        assert floating.styleSheet() == build_converter_stylesheet(theme)
        assert floating.colors == floating.ring.colors == tokens_for(theme)
        assert not duplicates.styleSheet()
        for widget in (duplicates.tree, duplicates.details):
            assert widget.palette().base().color().name() == tokens_for(theme)["bg_surface"].lower()
    duplicates.close()


def test_conversion_progress_matches_outcome(window):
    window.show_converter()
    floating = window.converter_window
    for result, percent, summary in [
        ({"errors": ["读取错误"]}, 0, "失败"),
        ({"cancelled": True}, 40, "已停止"),
        ({"outputs": ["a"], "errors": ["错误"]}, 50, "成功 1 项，失败 1 项"),
        ({"outputs": ["a"]}, 100, "完成"),
    ]:
        floating.begin("convert", 5, title="测试")
        floating.update_progress(2, 5, "")
        window.conversion_session.begin("convert", 5)
        window.conversion_session.update_progress(2, 5, "")
        window.conversion_session.finish(result)
        floating.finish(result)
        assert window.conversion_session.progress_ratio == percent / 100
        assert summary in window.conversion_session.status_text
        assert floating.progress.maximum() == 100
        assert floating.progress.value() == percent
        assert summary in floating.status_label.text()


def test_version_and_snapshot_metadata(tmp_path):
    assert __version__ == "0.12.0"
    (tmp_path / "requirements.txt").write_text("example==1", encoding="utf-8")
    data = build_metadata(tmp_path, __version__, "source")
    assert data["schema_version"] == 1 and data["version"] == __version__
    assert data["mode"] == "source" and data["git_commit"] == ""
    assert datetime.fromisoformat(data["built_at_utc"]).utcoffset() == timedelta()
    assert data["build_id"] and data["components"]["requirements.txt"]["sha256"]
    assert str(tmp_path).replace("\\", "/") not in json.dumps(data, ensure_ascii=False).replace("\\\\", "/")


def test_fresh_process_import_and_widget_limit(tmp_path):
    code = """
import sys
from pathlib import Path
import qingjian.app
assert not {"PIL", "bs4", "docx", "lxml", "openpyxl", "requests"}.intersection(sys.modules)
from PySide6.QtWidgets import QApplication
app = QApplication([])
window = qingjian.app.Window(start_home=True, data_path=Path(sys.argv[1]))
print(len(app.allWidgets()))
window.close()
"""
    output = subprocess.check_output(
        [sys.executable, "-c", code, str(tmp_path / "profile.json")],
        cwd=Path(__file__).resolve().parents[1],
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"}, timeout=30,
    )
    assert 0 < int(output) <= 400
