"""Chinese desktop UI; processing stays in one background worker."""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, QStandardPaths, QUrl, QSize, QRect
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QFontDatabase, QKeySequence, QPalette, QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QAbstractSpinBox, QDialog, QFileDialog, QFrame, QGridLayout, QHBoxLayout,
    QInputDialog, QMainWindow, QMenu, QMessageBox, QPushButton, QScrollArea, QSizePolicy, QStackedWidget,
    QTextBrowser, QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from . import __version__
from .app_converter import ConverterControllerMixin
from .app_modes import MODES, TITLES, DESCRIPTIONS
from .app_panels import PanelsControllerMixin
from .app_tasks import TasksControllerMixin
from .app_widgets import BatchWorker, ElidedLabel, _write_gui_ready, button, label
from .batch import SUPPORTED, new_run_directory, validate_options
from .catalog import EXTRA_ORDER, TOOLS, OFFICE_SPECS
from .theme import STYLE
from .profile import ProfileStore
from .redaction_memory import RedactionMemoryStore
from .results_view import HistoryPage, PresetsPage, ResultDialog
from .workbench import HomePage, ToolCatalogPage, SourceActionDialog, SCENES, TOOL_GROUPS
from .window_layout import compact_window_geometry, compact_window_minimum_size, wide_window_geometry
from .conversion_session import ConversionSession
from .icons import (
    APP_USER_MODEL_IDS, apply_process_taskbar_identity, bind_window_icon, converter_icon,
    sidebar_converter_icon, sidebar_nav_icon, sidebar_notebook_icon, toolbox_icon,
)
from .window_appearance import AppearanceController, AppearanceDialog
from .window_snap import WindowSnapManager
from .platform_support import shortcut_text, ui_font_family


class _ExtensionsButton(QPushButton):
    def initStyleOption(self, option):
        super().initStyleOption(option)
        # Some CJK fonts lack the small triangle. Keep the accessible text stable.
        option.text = option.text.replace("▾", "▼")


_LAZY_EXPORTS = {
    "ToolWorker": (".workers", "ToolWorker"),
    "PreviewWorker": (".workers", "PreviewWorker"),
    "ConverterWindow": (".converter_ui", "ConverterWindow"),
    "conversion_target_title": (".converter_ui", "target_title"),
    "RedactionLibraryDialog": (".redaction_library", "RedactionLibraryDialog"),
    "find_libreoffice": (".core.conversion", "find_libreoffice"),
    "launch_clock": (".water_clock", "launch_clock"),
    "launch_workleaf": (".workleaf", "launch_workleaf"),
    "GUIDES": (".guides", "GUIDES"),
    "build_example": (".guides", "build_example"),
    "guide_html": (".guides", "guide_html"),
    "QuickActionWorker": (".quick_actions", "QuickActionWorker"),
}


def __getattr__(name: str):
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    import importlib
    module = importlib.import_module(target[0], __package__)
    value = getattr(module, target[1])
    globals()[name] = value
    return value


def _resolve(name: str):
    value = globals().get(name)
    return __getattr__(name) if value is None else value


def _guides():
    from . import guides
    return guides


def _find_libreoffice():
    return _resolve("find_libreoffice")()


_CONTROL_MODES = {
    name: mode
    for mode, names in {
        "word": (
            "f_enabled f_headings f_font f_size f_line f_margin official_panel word_tabs "
            "m_custom_replacement m_custom redaction_remember_button redaction_library_button "
            "redaction_memory_summary m_phone m_id m_email mask_replacements rules_table "
            "c_blank c_metadata c_comments c_delete"
        ),
        "web": "w_images",
        "convert": "p_mode p_ocr p_password engine_label",
        "image": "i_mode image_stack i_margins i_ratio_w i_ratio_h i_width i_height i_anchor i_format",
    }.items()
    for name in names.split()
}


class _LazyExtraPanels(dict):
    def __init__(self, window):
        super().__init__()
        self.window = window

    def __contains__(self, mode):
        return mode in EXTRA_ORDER

    def __missing__(self, mode):
        if mode not in self:
            raise KeyError(mode)
        return self.window.ensure_mode_panel(mode)

    def get(self, mode, default=None):
        return self[mode] if mode in self else default


class Window(ConverterControllerMixin, PanelsControllerMixin, TasksControllerMixin, QMainWindow):
    # Keep lazy worker and dialog lookup in the original app namespace.
    _resolve = staticmethod(_resolve)
    notebook_requested = Signal()

    def __init__(self, *, start_home=False, data_path=None):
        super().__init__()
        self.setWindowTitle(f"青简工具箱 · {__version__}")
        bind_window_icon(self, "toolbox")
        self._ui_ready = False
        self._layout_compact = None
        self._tool_parent = {"surface": "home"}
        self._source_actions_signature = None
        self._frame_corrected = False
        self._fit_settings_timer = QTimer(self)
        self._fit_settings_timer.setSingleShot(True)
        self._fit_settings_timer.setInterval(0)
        self._fit_settings_timer.timeout.connect(self.fit_settings)
        self.mode = "word"
        self.files = {mode: [] for mode in MODES}
        self.queue_states = {mode: {} for mode in MODES}
        self._busy = False
        self._quick_active = False
        self._quick_action_id = ""
        self._header_reader = None
        self.worker = None
        self.last_result = None
        self.quick_result = None
        self.converter_window = None
        self.interactive_dialogs = {}
        self._interactive_owner = None
        self._readonly_owners = set()
        self.appearance_dialog = None
        downloads = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        self.conversion_session = ConversionSession(
            Path(data_path).parent / "quick-settings.json" if data_path else None,
            default_folder=Path(downloads or str(Path.home() / "Downloads")) / "青简快捷转换")
        self._converter_settings = Path(data_path).parent / "converter-window.json" if data_path else None
        self.pending_preview = None
        self.nav_buttons = []
        self.profile_store = ProfileStore(data_path)
        self.appearance = AppearanceController(Path(data_path).parent / "appearance.json" if data_path else None, self)
        self._apply_window_geometry()
        self.window_snap = WindowSnapManager(self)
        self.window_snap.set_enabled(self.appearance.snap_enabled)
        self.window_snap.register(self)
        self.appearance.register(self)
        self.appearance.changed.connect(lambda values: self.window_snap.set_enabled(values["snap_enabled"]))
        self.destroyed.connect(self.window_snap.shutdown)
        self.destroyed.connect(self.appearance.shutdown)
        QApplication.instance().aboutToQuit.connect(self.window_snap.shutdown)
        QApplication.instance().aboutToQuit.connect(self.shutdown_interactive)
        self.redaction_store = RedactionMemoryStore(Path(data_path).parent / "redaction-library.json" if data_path else None)
        self.active_scene = ""
        self.active_context = None
        self.last_context = None
        self._word_scene = "word"
        self.word_scene_options = {}
        self.surface_buttons = {}

        central = QWidget()
        self.setCentralWidget(central)
        outer = QHBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        side = QFrame()
        self.sidebar = side
        side.setObjectName("sidebar")
        side.setFixedWidth(196)
        side_layout = QVBoxLayout(side)
        side_layout.setContentsMargins(14, 18, 14, 12)
        side_layout.setSpacing(4)
        brand_row = QHBoxLayout()
        brand_row.setSpacing(10)
        brand_mark = label("简", "brandMark")
        brand_mark.setFixedSize(34, 34)
        brand_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        brand_row.addWidget(brand_mark)
        brand_row.addWidget(label("青简工具箱", "brand"), 1)
        side_layout.addLayout(brand_row)
        side_layout.addSpacing(10)
        for key, title in (("home", "首页"), ("doc", "Word 与公文"), ("table", "Excel 表格"),
                           ("media", "PDF 与图片"), ("file", "文件管理"), ("workflow", "组合流程"),
                           ("all", "全部工具"), ("history", "处理记录"), ("presets", "常用方案")):
            if key == "history":
                side_layout.addSpacing(4)
                divider = QFrame()
                divider.setObjectName("sideDivider")
                side_layout.addWidget(divider)
                side_layout.addSpacing(4)
            control = button(title, lambda checked=False, name=key: self._navigate(name), "surfaceNav")
            control.setCheckable(True)
            control.setFixedHeight(36)
            control.setIcon(sidebar_nav_icon("catalog" if key == "all" else key, 18))
            control.setIconSize(QSize(18, 18))
            side_layout.addWidget(control)
            self.surface_buttons[key] = control
        self.converter_button = button("格式转换浮窗", self.show_converter, "converterLaunch")
        self.converter_button.setFixedHeight(36)
        self.converter_button.setToolTip(shortcut_text("打开独立格式转换浮窗 · Ctrl+Shift+C"))
        self.converter_button.setIcon(sidebar_converter_icon(18))
        side_layout.addWidget(self.converter_button)
        self.context_heading = label("当前工具", "navGroup")
        side_layout.addWidget(self.context_heading)
        self.nav_scroll = QScrollArea()
        self.nav_scroll.setWidgetResizable(True)
        self.nav_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_scroll.setObjectName("navScroll")
        nav_body = QWidget()
        nav_body.setObjectName("navBody")
        nav_layout = QVBoxLayout(nav_body)
        nav_layout.setContentsMargins(0, 0, 5, 0)
        nav_layout.setSpacing(3)
        for index, mode in enumerate(MODES):
            title = ["文档批处理", "网页转 Word", "Word / PDF", "图片裁剪"][index] if index < 4 else TOOLS[mode]["nav"]
            nav = button(title, lambda checked=False, i=index: self.switch_mode(i), "nav")
            nav.setCheckable(True)
            nav_layout.addWidget(nav)
            self.nav_buttons.append(nav)
        nav_layout.addStretch()
        self.nav_scroll.setWidget(nav_body)
        side_layout.addWidget(self.nav_scroll, 1)
        self.sidebar_space = QWidget()
        side_layout.addWidget(self.sidebar_space, 1)
        self.sidebar_space.hide()
        foot_divider = QFrame()
        foot_divider.setObjectName("sideDivider")
        side_layout.addWidget(foot_divider)
        self.extensions_button = _ExtensionsButton("扩展工具 ▾")
        self.extensions_button.setObjectName("extensionsButton")
        self.extensions_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.extensions_button.setFixedHeight(36)
        self.extensions_menu = QMenu(self.extensions_button)
        self.notebook_button = button("青叶工作簿", lambda: self.notebook_requested.emit(), "notebookLaunch")
        self.notebook_button.setParent(side)
        self.notebook_button.hide()
        self.notebook_button.setIcon(sidebar_notebook_icon(18))
        self.extensions_menu.addAction(self.notebook_button.icon(), "青叶工作簿", self.notebook_button.click)
        self.extensions_menu.addAction("水流时钟", self.open_water_clock)
        self.extensions_menu.addAction("外观与窗口吸附", self.show_appearance)
        self.extensions_menu.addAction("使用说明与能力范围", self.show_help)
        self.extensions_menu.addAction("转换格式与字段说明", self.show_conversion_help)
        self.extensions_button.setMenu(self.extensions_menu)
        side_layout.addWidget(self.extensions_button)
        self.status_pill = button("", self.show_help, "statusPill")
        self.status_pill.setFixedHeight(36)
        self._sync_status()
        side_layout.addWidget(self.status_pill)
        outer.addWidget(side)

        self.content_stack = QStackedWidget()
        self.content_stack.setMinimumWidth(0)
        self.content_stack.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.job_page = QWidget()
        self.job_page.setMinimumWidth(0)
        self.job_page.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        self.job_page.setObjectName("jobPage")
        main_layout = QVBoxLayout(self.job_page)
        main_layout.setContentsMargins(28, 25, 26, 20)
        main_layout.setSpacing(16)
        self.content_stack.addWidget(self.job_page)
        host = QWidget()
        host.setMinimumWidth(0)
        host.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Expanding)
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        host_layout.setSpacing(0)
        self.compact_toolbar = QFrame()
        self.compact_toolbar.setObjectName("compactToolbar")
        toolbar = QHBoxLayout(self.compact_toolbar)
        toolbar.setContentsMargins(5, 6, 5, 5)
        toolbar.setSpacing(3)
        self.compact_home = button("首页", lambda: self.show_surface("home"), "surfaceNav")
        self.compact_home.setCheckable(True)
        self.compact_tools = button("工具", name="quiet")
        self.compact_menu = QMenu(self.compact_tools)
        self.compact_menu.addAction("全部工具 / 搜索", lambda: self.show_surface("catalog"))
        self.compact_menu.addSeparator()
        for group in TOOL_GROUPS:
            menu = self.compact_menu.addMenu(group["title"])
            for mode in group["modes"]:
                menu.addAction(TITLES[MODES.index(mode)], lambda checked=False, m=mode: self.switch_mode(MODES.index(m)))
        self.compact_menu.addSeparator()
        self.compact_menu.addAction("常用方案", lambda: self.show_surface("presets"))
        self.compact_menu.addAction("最近任务", lambda: self.show_surface("history"))
        self.compact_menu.addAction("添加文件 / 文件夹 / 链接…", self.choose_smart_sources)
        self.compact_menu.addAction("外观与窗口吸附…", self.show_appearance)
        self.compact_menu.addAction("使用说明", self.show_help)
        self.compact_menu.addAction("转换格式与字段说明", self.show_conversion_help)
        self.compact_menu.addAction("恢复贴边小窗", self.apply_compact_geometry)
        self.compact_menu.addAction("水流时钟", self.open_water_clock)
        self.compact_tools.setMenu(self.compact_menu)
        self.compact_history = button("记录", lambda: self.show_surface("history"), "quiet")
        self.compact_expand = button("展开", self.apply_wide_geometry, "quiet")
        self.compact_converter = button("转换", self.show_converter, "converterLaunch")
        self.compact_converter.setToolTip(shortcut_text("打开独立格式转换浮窗 · Ctrl+Shift+C"))
        self.compact_converter.setAccessibleName("独立格式转换浮窗")
        self.compact_notebook = button("青叶工作簿", lambda: self.notebook_requested.emit(), "notebookLaunch")
        self.compact_notebook.setToolTip(shortcut_text("打开青叶工作簿 · Ctrl+Shift+N"))
        for control in (self.compact_expand, self.compact_home, self.compact_tools, self.compact_history, self.compact_converter, self.compact_notebook):
            toolbar.addWidget(control)
        host_layout.addWidget(self.compact_toolbar)
        self.page_navigation = QFrame()
        self.page_navigation.setObjectName("pageNavigation")
        self.page_navigation_layout = QHBoxLayout(self.page_navigation)
        self.page_navigation_layout.setContentsMargins(28, 12, 26, 0)
        self.page_navigation_layout.setSpacing(10)
        self.back_button = button("← 返回上一级", self.go_back, "pageBack")
        self.back_button.setAccessibleName("返回上一级")
        self.back_button.setToolTip("返回进入此工具前的页面，保留文件和设置 · Alt+←")
        self.page_navigation_layout.addWidget(self.back_button)
        self.parent_label = ElidedLabel()
        self.parent_label.setObjectName("navigationParent")
        self.page_navigation_layout.addWidget(self.parent_label, 1)
        host_layout.addWidget(self.page_navigation)
        host_layout.addWidget(self.content_stack, 1)
        outer.addWidget(host, 1)
        self.main_layout = main_layout
        self.extra_panels = _LazyExtraPanels(self)
        self._build_workspace(main_layout)
        self.home_page = HomePage(settings_path=Path(data_path).parent / "home-settings.json" if data_path else None)
        self._catalog_page = None
        self.presets_page = PresetsPage()
        self.history_page = HistoryPage()
        self.surfaces = {"home": self.home_page, "catalog": QWidget(),
                         "presets": self.presets_page, "history": self.history_page}
        for page in self.surfaces.values():
            self.content_stack.addWidget(page)
        self.home_page.set_pinned_tools(self.profile_store.pinned_tools)
        self.home_page.pinned_changed.connect(self.profile_store.set_pinned_tools)
        self.home_page.show_history_changed.connect(self.profile_store.set_show_home_history)
        self.home_page.quick_tool_requested.connect(self.open_quick_tool)
        self.home_page.history_requested.connect(lambda: self.show_surface("history"))
        self.home_page.open_folder_requested.connect(self._open_folder)
        self.home_page.search_requested.connect(self.focus_tool_search)
        self.home_page.toggle_compact_requested.connect(self.toggle_window_mode)
        self.home_page.toggle_theme_requested.connect(self.toggle_theme)
        self.home_page.sync_theme(self.appearance.theme)
        self.appearance.changed.connect(lambda _: self.home_page.sync_theme(self.appearance.theme))
        self.home_page.catalog_requested.connect(lambda: self.open_tool_group("all"))
        self.home_page.notebook_requested.connect(self.notebook_requested)
        self.presets_page.preset_requested.connect(self.open_preset)
        self.presets_page.delete_requested.connect(self.remove_preset)
        self.history_page.result_requested.connect(self.show_history_result)
        self.history_page.open_folder_requested.connect(self.open_history_folder)
        self.history_page.clear_requested.connect(self.clear_history)
        self.search_shortcut = QShortcut(QKeySequence("Ctrl+K"), self)
        self.search_shortcut.activated.connect(self.focus_tool_search)
        self.back_shortcut = QShortcut(QKeySequence("Alt+Left"), self)
        self.back_shortcut.activated.connect(self.go_back)
        self.notebook_shortcut = QShortcut(QKeySequence("Ctrl+Shift+N"), self)
        self.notebook_shortcut.activated.connect(self.notebook_requested.emit)
        self.converter_shortcut = QShortcut(QKeySequence("Ctrl+Shift+C"), self)
        self.converter_shortcut.setContext(Qt.ShortcutContext.ApplicationShortcut)
        self.converter_shortcut.activated.connect(self.show_converter)
        self.appearance_shortcut = QShortcut(QKeySequence("Ctrl+,"), self)
        self.appearance_shortcut.activated.connect(self.show_appearance)
        for control in self.findChildren(QAbstractSpinBox):
            control.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.PlusMinus)
        if start_home:
            self.show_surface("home")
        else:
            self.refresh_workbench()
            self.switch_mode(0)
        self._ui_ready = True
        self.update_responsive_layout()

    def __getattr__(self, name):
        mode = _CONTROL_MODES.get(name)
        state = self.__dict__
        if (mode and "_mode_panels" in state and mode not in state["_mode_panels"]
                and mode not in state["_building_panels"]):
            self.ensure_mode_panel(mode)
            if name in state:
                return state[name]
        raise AttributeError(name)

    def nativeEvent(self, event_type, message):
        manager = getattr(self, "window_snap", None)
        if manager is not None:
            handled, result = manager.native_event(self, event_type, message)
            if handled:
                return handled, result
        return super().nativeEvent(event_type, message)

    def show_appearance(self):
        if self.appearance_dialog is None or not isValid(self.appearance_dialog):
            self.appearance_dialog = AppearanceDialog(self.appearance, self)
            bind_window_icon(self.appearance_dialog, "toolbox")
        self.appearance_dialog.show()
        self.appearance_dialog.raise_()
        self.appearance_dialog.activateWindow()

    def _apply_window_geometry(self):
        handle = self.windowHandle()
        screen = self.screen().availableGeometry()
        margins = handle.frameMargins() if handle else None
        self.setMinimumSize(compact_window_minimum_size(screen, margins))
        if self.appearance.window_mode == "compact":
            target = compact_window_geometry(screen, margins)
        else:
            saved = self.appearance.wide_geometry
            target = QRect(*saved) if saved else QRect()
            if not any(target.intersects(item.availableGeometry()) for item in QApplication.screens()):
                target = wide_window_geometry(screen, margins)
        self.setGeometry(target)

    def apply_compact_geometry(self):
        saved = self.normalGeometry() if self.isMaximized() else self.geometry()
        remember = self.appearance.window_mode == "wide" and saved.width() >= 640 and saved.height() >= 480
        self.appearance.update_settings(window_mode="compact", wide_geometry=list(saved.getRect()) if remember else None)
        if self.isMaximized():
            self.showNormal()
        self._apply_window_geometry()
        self.update_responsive_layout()

    def apply_wide_geometry(self):
        self.appearance.update_settings(window_mode="wide")
        if self.isMaximized():
            self.showNormal()
        self._apply_window_geometry()
        self.update_responsive_layout()

    def toggle_window_mode(self):
        if self.appearance.window_mode == "compact":
            self.apply_wide_geometry()
        else:
            self.apply_compact_geometry()

    def showEvent(self, event):
        super().showEvent(event)
        if not self._frame_corrected:
            self._frame_corrected = True
            if not self.isMaximized():
                self._apply_window_geometry()

    def changeEvent(self, event):
        super().changeEvent(event)
        if getattr(self, "_ui_ready", False) and event.type() == event.Type.WindowStateChange:
            if (event.oldState() & Qt.WindowState.WindowMaximized and not self.isMaximized()
                    and self.appearance.window_mode == "compact"):
                QTimer.singleShot(0, self._apply_window_geometry)
            QTimer.singleShot(0, self.update_responsive_layout)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if getattr(self, "_ui_ready", False):
            self.update_responsive_layout()

    def _queue_fit_settings(self):
        if hasattr(self, "_fit_settings_timer"):
            self._fit_settings_timer.start()
        else:
            QTimer.singleShot(0, self.fit_settings)

    def update_responsive_layout(self):
        compact = self.width() < 900
        changed = compact != self._layout_compact
        self._layout_compact = compact
        self.sidebar.setVisible(not compact)
        self.compact_toolbar.setVisible(compact)
        # On a high-DPI display a third-width window can be under 300 logical
        # pixels. Keep both highlighted float buttons legible; history remains
        # available from the tools menu at that width.
        self.compact_history.setVisible(self.width() >= 340)
        self.compact_expand.setVisible(self.appearance.window_mode == "compact")
        self.compact_home.setChecked(self.content_stack.currentWidget() == self.home_page)
        if changed:
            self.page_navigation_layout.setContentsMargins(*((12, 6, 12, 0) if compact else (28, 12, 26, 0)))
            self.home_page.set_compact(compact)
            if self._catalog_page is not None:
                self._catalog_page.set_compact(compact)
            if hasattr(self.presets_page, "set_compact"):
                self.presets_page.set_compact(compact)
            if hasattr(self.history_page, "set_compact"):
                self.history_page.set_compact(compact)
            self.main_layout.setContentsMargins(*((12, 8, 12, 10) if compact else (28, 25, 26, 20)))
            self.main_layout.setSpacing(10 if compact else 16)
            self.workspace_scroll.widget().layout().setSpacing(10 if compact else 18)
            self.source_layout.setContentsMargins(*((12, 10, 12, 10) if compact else (18, 15, 18, 15)))
            self.action_layout.setContentsMargins(*((12, 9, 12, 10) if compact else (18, 13, 18, 14)))
            self.settings_card.layout().setContentsMargins(*((12, 12, 12, 12) if compact else (22, 18, 22, 20)))
            self.source_mark.setVisible(not compact)
            self.title.setStyleSheet("font-size: 20px;" if compact else "")
            self.settings_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded if compact else Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            if not hasattr(self, "source_actions"):
                self.source_actions = QGridLayout()
                self.source_actions.setSpacing(6)
            controls = (self.add_url_button, self.add_files_button, self.add_folder_button, self.manage_button)
            for control in controls:
                self.file_top.removeWidget(control)
                self.source_actions.removeWidget(control)
            self._source_actions_signature = None
            if compact:
                self.source_layout.insertLayout(1, self.source_actions)
                for control in controls:
                    control.setStyleSheet("QPushButton { padding: 6px 8px; }")
                self.action_bottom.removeWidget(self.status)
                self.action_layout.insertWidget(2, self.status)
            else:
                self.source_layout.removeItem(self.source_actions)
                for control in controls:
                    self.file_top.addWidget(control)
                    control.setStyleSheet("")
                self.action_layout.removeWidget(self.status)
                self.action_bottom.insertWidget(0, self.status, 1)
            self._queue_fit_settings()
        self.home_page.compact_toggle_button.setVisible(self.appearance.window_mode == "wide")
        self.start_button.setVisible(not (compact and self._busy))
        narrow = compact and self.width() < 360
        self.title.setWordWrap(compact)
        self.local_badge.setVisible(not narrow)
        self.settings_title.setWordWrap(narrow)
        self.empty_hint.setWordWrap(True)
        if compact:
            controls = (self.add_url_button, self.add_files_button, self.add_folder_button, self.manage_button)
            visible = tuple(control for control in controls if not control.isHidden())
            signature = (narrow, visible)
            if signature != self._source_actions_signature:
                self._source_actions_signature = signature
                for control in controls:
                    self.source_actions.removeWidget(control)
                for index, control in enumerate(visible):
                    self.source_actions.addWidget(control, index // 2 if narrow else 0, index % 2 if narrow else index)
        self._update_settings_actions()

    def switch_mode(self, index: int):
        if self.worker or self._busy:
            return
        self.ensure_mode_panel(MODES[index])
        if self.content_stack.currentWidget() is not self.job_page:
            self._tool_parent = self._surface_snapshot()
        self.mode = MODES[index]
        self.active_scene = self._word_scene if self.mode == "word" and self._word_scene != "word" else ""
        self.content_stack.setCurrentWidget(self.job_page)
        self._update_page_navigation()
        group = next((group for group in TOOL_GROUPS if self.mode in group["modes"]), None)
        self._highlight_navigation(group["id"] if group else "all")
        self.context_heading.setText(group["title"] if group else "当前工具")
        self.context_heading.show()
        self.sidebar_space.hide()
        self.nav_scroll.show()
        for i, control in enumerate(self.nav_buttons):
            control.setChecked(i == index)
            control.setVisible(not group or MODES[i] in group["modes"])
        self.title.setText(TITLES[index])
        self.subtitle.setText(DESCRIPTIONS[index])
        self.settings.setCurrentIndex(index)
        self.nav_scroll.ensureWidgetVisible(self.nav_buttons[index], 0, 20)
        self.add_url_button.setVisible(index == 1)
        self.import_button.setVisible(index == 0 or self.mode in EXTRA_ORDER)
        self.export_button.setVisible(index == 0 or self.mode in EXTRA_ORDER)
        self.columns_button.setVisible(self.mode in {"excel_merge", "excel_compare", "excel_clean", "template_fill", "check_materials",
                                                     "excel_audit", "excel_lookup", "excel_print"})
        self.undo_button.setVisible(self.mode == "file_organize")
        self.guide_button.setVisible(self.mode in _guides().GUIDES)
        self.add_files_button.setVisible(self.mode != "check_materials")
        interactive = self.mode in {"content_search", "find_duplicates"}
        self.output_row_widget.setVisible(not interactive)
        self.start_button.setText({"file_organize": "生成预览  →", "content_search": "检索并查看  →",
                                   "find_duplicates": "查找重复文件  →"}.get(self.mode, "开始处理  →"))
        self.result_button.setText("查看结果窗口" if interactive else "查看结果")
        if interactive:
            dialog = self.interactive_dialogs.get(self.mode)
            self.result_button.setEnabled(dialog is not None and isValid(dialog))
            self.status.setText("结果直接在窗口内显示 · 不生成检索或查重清单")
        else:
            self.result_button.setEnabled(bool(self.last_result and self.last_result.get("folder")))
            self.status.setText("就绪 · 每次处理自动创建独立结果文件夹")
        if self.mode == "word" and self.official_panel.enabled.isChecked() and self.official_panel.operation.currentData() == "check":
            self.start_button.setText("开始检查  →")
        self.empty_hint.setText({"excel_compare": "第 1 份为旧表，第 2 份为新表", "document_compare": "第 1 份为旧版，第 2 份为新版",
                                "excel_lookup": "第 1 份为目标表，第 2 份为参考表", "submission_bind": "按文件清单顺序装订，可上移或下移调整"}.get(self.mode, "按清单顺序处理"))
        self.manage_button.setChecked(False)
        self.workspace_scroll.verticalScrollBar().setValue(0)
        self.refresh_table()
        self._queue_fit_settings()
        if index == 2:
            engine = _find_libreoffice()
            self.engine_label.setText("Word 排版引擎：已就绪" if engine else "Word 排版引擎：未检测到，请保留“程序文件/engines”；源码运行可通过启动器补齐。PDF 转 Word 可用。")
        if self._ui_ready:
            self.update_responsive_layout()

    def _navigate(self, key):
        if key == "workflow":
            self.switch_mode(MODES.index(key))
        elif key in self.surfaces:
            self.show_surface(key)
        else:
            self.open_tool_group(key)

    def _highlight_navigation(self, active):
        for key, control in self.surface_buttons.items():
            control.setChecked(key == ("workflow" if active == "flow" else active))

    def _sync_status(self):
        self.status_pill.setText(f"● {'正在处理' if self._busy else '本机就绪'} · v{__version__}")
        self.status_pill.setProperty("busy", self._busy)
        self.status_pill.style().unpolish(self.status_pill)
        self.status_pill.style().polish(self.status_pill)

    def open_quick_tool(self, key):
        if not self.open_scene(key) and key in MODES and not (self.worker or self._busy):
            if key != "word" or self.select_word_context("word"):
                self.switch_mode(MODES.index(key))

    def refresh_workbench(self):
        history, presets = self.profile_store.history, self.profile_store.presets
        self.presets_page.set_presets(presets)
        self.history_page.set_history(history)
        self.home_page.set_recent_history(history, show_history=self.profile_store.show_home_history)

    def _surface_snapshot(self):
        current = self.content_stack.currentWidget()
        name = next((name for name, page in self.surfaces.items() if page is current), "home")
        state = {"surface": name}
        if name == "catalog":
            state.update(group=self.catalog_page.current_group,
                         search=self.catalog_page.search_edit.text(),
                         scroll=self.catalog_page.scroll.verticalScrollBar().value())
        return state

    def _update_page_navigation(self):
        on_tool = self.content_stack.currentWidget() is self.job_page
        on_home = self.content_stack.currentWidget() is self.home_page
        parent = self._tool_parent if on_tool else {"surface": "home"}
        name = parent.get("surface", "home")
        caption = {"home": "首页", "catalog": "全部工具", "presets": "常用方案", "history": "最近任务"}.get(name, "首页")
        if name == "catalog":
            group = next((item for item in TOOL_GROUPS if item["id"] == parent.get("group")), None)
            if group:
                caption = group["title"]
            if parent.get("search"):
                caption += " · 搜索结果"
        self.parent_label.setText(caption)
        self.parent_label.setToolTip("上一级：" + caption)
        self.page_navigation.setVisible(not on_home)
        self.back_button.setEnabled(not (self.worker or self._busy))

    def go_back(self):
        if self.worker or self._busy:
            return False
        if self.content_stack.currentWidget() is self.home_page:
            return False
        state = dict(self._tool_parent) if self.content_stack.currentWidget() is self.job_page else {"surface": "home"}
        name = state.get("surface", "home")
        if name not in self.surfaces:
            name = "home"
        if name == "catalog":
            self.catalog_page.set_group(state.get("group", "all"))
            self.catalog_page.search_edit.setText(state.get("search", ""))
        self.show_surface(name)
        if name == "catalog":
            scroll = self.catalog_page.scroll.verticalScrollBar()
            value = state.get("scroll", 0)
            scroll.setValue(value)
            def restore_scroll():
                if isValid(self) and self.content_stack.currentWidget() is self.catalog_page:
                    scroll.setValue(value)
            QTimer.singleShot(0, restore_scroll)
            self.catalog_page.search_edit.setFocus(Qt.FocusReason.OtherFocusReason)
        return True

    @property
    def catalog_page(self):
        if self._catalog_page is None:
            page = ToolCatalogPage()
            page.set_compact(bool(self._layout_compact))
            for key, control in page.group_buttons.items():
                control.clicked.connect(lambda checked=False, group=key: self._highlight_navigation(group))
            page.tool_requested.connect(lambda mode: self.switch_mode(MODES.index(mode)))
            page.scene_requested.connect(self.open_scene)
            page.conversion_tools_requested.connect(self.show_advanced_conversion)
            placeholder = self.surfaces["catalog"]
            self.content_stack.insertWidget(self.content_stack.indexOf(placeholder), page)
            self.content_stack.removeWidget(placeholder)
            placeholder.deleteLater()
            self._catalog_page = self.surfaces["catalog"] = page
        return self._catalog_page

    def show_surface(self, name):
        if self.worker or self._busy or name not in self.surfaces:
            return
        self.refresh_workbench()
        self.content_stack.setCurrentWidget(self.catalog_page if name == "catalog" else self.surfaces[name])
        self._update_page_navigation()
        self.context_heading.hide()
        self.nav_scroll.hide()
        self.sidebar_space.show()
        self._highlight_navigation(self.catalog_page.current_group if name == "catalog" else name)
        if self._ui_ready:
            self.compact_home.setChecked(name == "home")

    def open_tool_group(self, group_id):
        if self.worker or self._busy:
            return
        self.catalog_page.search_edit.clear()
        self.catalog_page.set_group(group_id)
        self.show_surface("catalog")

    def focus_tool_search(self):
        if self.worker or self._busy:
            return
        self.catalog_page.set_group("all")
        self.show_surface("catalog")
        self.catalog_page.search_edit.setFocus()
        self.catalog_page.search_edit.selectAll()

    def load_scene_example(self, scene_id):
        if self.worker or self._busy:
            return False
        if scene_id == "materials" and self.open_scene(scene_id):
            return self.load_tool_example("check_materials")
        return False

    def open_scene(self, scene_id):
        if self.worker or self._busy:
            return False
        scene = next((item for item in SCENES if item["id"] == scene_id), None)
        if scene is None:
            return False
        if scene["mode"] == "word" and not self.select_word_context(scene_id):
            return False
        self.switch_mode(MODES.index(scene["mode"]))
        self.active_scene = scene_id
        self.title.setText(scene["title"])
        self.subtitle.setText(scene["description"])
        if scene["mode"] == "word":
            tab = next((i for i in range(self.word_tabs.count()) if self.word_tabs.tabText(i) == scene["tab"]), 0)
            self.word_tabs.setCurrentIndex(tab)
        self.status.setText("已载入此场景设置 · 添加文件并核对设置后开始处理")
        return True

    def choose_smart_sources(self):
        if self.worker or self._busy:
            return
        menu = QMenu(self)
        file_action = menu.addAction("选择文件…")
        folder_action = menu.addAction("选择材料文件夹…")
        link_action = menu.addAction("添加网页链接…")
        selected = menu.exec(self.compact_tools.mapToGlobal(self.compact_tools.rect().bottomLeft()))
        if selected == file_action:
            paths, _ = QFileDialog.getOpenFileNames(self, "选择文件，推荐适用操作", "", "办公文件 (*.docx *.doc *.txt *.pdf *.xlsx *.xlsm *.csv *.tsv *.pptx *.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff *.html *.htm *.xhtml *.mht *.mhtml);;全部文件 (*)")
            self.recommend_sources(paths)
        elif selected == folder_action:
            path = QFileDialog.getExistingDirectory(self, "选择材料文件夹，推荐适用操作")
            if path:
                self.recommend_sources([path])
        elif selected == link_action:
            text, accepted = QInputDialog.getMultiLineText(self, "添加网页链接", "每行一个 http:// 或 https:// 链接：")
            if accepted:
                self.recommend_sources([line.strip() for line in text.splitlines() if line.strip()])

    def recommend_sources(self, sources):
        if self.worker or self._busy or not sources:
            return
        dialog = SourceActionDialog(sources, self)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.selected_action:
            self.apply_source_action(dialog.selected_action)

    def apply_source_action(self, action):
        if self.worker or self._busy or action.get("mode") not in MODES:
            return False
        if action.get("scene"):
            if not self.open_scene(action["scene"]):
                return False
        else:
            if action["mode"] == "word" and action.get("tab") and not self.select_word_context(action["id"]):
                return False
            self.switch_mode(MODES.index(action["mode"]))
        if action.get("tab") and action["mode"] == "word":
            for index in range(self.word_tabs.count()):
                if self.word_tabs.tabText(index) == action["tab"]:
                    self.word_tabs.setCurrentIndex(index)
        if action.get("action") and action["mode"] in self.extra_panels:
            self.extra_panels[action["mode"]].set_options({"action": action["action"]})
        if action.get("template_path"):
            self.extra_panels["template_fill"].controls["template_path"].setText(action["template_path"])
        if action.get("files") or action.get("template_path"):
            self.files[self.mode].clear()
            self.queue_states[self.mode].clear()
        self.accept_sources(action.get("files", []))
        if action.get("template_path"):
            self.status.setText("已选择 PPT 模板 · 请添加 Excel / CSV 数据表，核对模板字段后开始")
        return True

    def save_current_preset(self):
        if self.worker or self._busy:
            return
        try:
            values = self.get_options()
            if self.mode == "word":
                validate_options("word", values)
        except Exception as exc:
            QMessageBox.warning(self, "请检查处理规则", str(exc))
            return
        name, accepted = QInputDialog.getText(self, "保存为常用方案", "方案名称", text=self.title.text())
        if not accepted or not name.strip():
            return
        try:
            self.profile_store.save_preset(name.strip(), self.mode, values, self.active_scene)
            self.refresh_workbench()
            self.status.setText("已保存常用方案 · 不保存密码和文件队列")
            self.show_profile_error()
        except Exception as exc:
            QMessageBox.warning(self, "方案保存失败", str(exc))

    def open_preset(self, preset_id):
        if self.worker or self._busy:
            return False
        item = next((item for item in self.profile_store.presets if item["id"] == preset_id), None)
        if item is None:
            return False
        try:
            if item["mode"] == "word":
                self.word_scene_options[self._word_scene] = copy.deepcopy(self.get_options("word"))
            self.apply_options(item["mode"], item["options"])
            if item["mode"] == "word":
                self._word_scene = item.get("scene") or "word"
            self.switch_mode(MODES.index(item["mode"]))
            self.active_scene = item.get("scene", "")
            if self.active_scene in {"official", "redact"}:
                self.word_tabs.setCurrentIndex(1 if self.active_scene == "official" else 2)
            self.status.setText("已载入方案「" + item["name"] + "」· 请添加或核对文件与设置")
            return True
        except Exception as exc:
            QMessageBox.warning(self, "方案无法载入", str(exc))
            return False

    def remove_preset(self, preset_id):
        if self.worker or self._busy:
            return
        self.profile_store.remove_preset(preset_id)
        self.refresh_workbench()
        self.show_profile_error()

    def clear_history(self):
        if self.worker or self._busy:
            return
        self.profile_store.clear_history()
        self.refresh_workbench()
        self.show_profile_error()

    def show_profile_error(self):
        if self.profile_store.last_error:
            QMessageBox.warning(self, "本地配置未保存", self.profile_store.last_error)

    def open_history_folder(self, task_id):
        item = next((item for item in self.profile_store.history if item["id"] == task_id), None)
        if item and item.get("folder"):
            self._open_folder(item["folder"])

    def _open_folder(self, folder):
        if not folder or not Path(folder).is_dir() or not QDesktopServices.openUrl(QUrl.fromLocalFile(folder)):
            QMessageBox.warning(self, "无法打开目录", "请检查结果目录是否已移动或不可访问。")

    def show_history_result(self, task_id):
        item = next((item for item in self.profile_store.history if item["id"] == task_id), None)
        if not item:
            return
        records = [{"输入": item["title"], "输出": path, "状态": "成功"} for path in item["outputs"]]
        cancelled = item["status"] == "已停止"
        # Quick tasks share the original directory with unrelated files. Its
        # generic processing report may belong to another job and must not be read.
        report = Path(item["folder"]) / "处理记录.json" if item.get("folder") and not item.get("scene", "").startswith("quick:") else None
        if report and report.is_file():
            try:
                if report.stat().st_size <= 4 * 1024 * 1024:
                    saved = json.loads(report.read_text(encoding="utf-8-sig"))
                    saved_records = saved.get("结果") if isinstance(saved, dict) else None
                    if isinstance(saved_records, list) and all(isinstance(row, dict) for row in saved_records):
                        records = saved_records
            except (OSError, ValueError):
                pass
        result = {"folder": item["folder"], "records": records, "cancelled": cancelled,
                  "kind": "group", "output_count": item["output_count"], "error_count": item["error_count"],
                  "total": len(records), "fatal": "", "report_error": ""}
        ResultDialog(result, self, title=item["title"] + " · 历史结果").exec()

    def show_tool_guide(self):
        guides_mod = _guides()
        if self.mode not in guides_mod.GUIDES:
            return
        mode = self.mode
        dialog = QDialog(self)
        dialog.setWindowTitle(TOOLS[mode]["title"] + " · 使用说明")
        dialog.resize(720, 610)
        layout = QVBoxLayout(dialog)
        browser = QTextBrowser()
        browser.setOpenExternalLinks(False)
        browser.setHtml(guides_mod.guide_html(mode))
        layout.addWidget(browser)
        actions = QHBoxLayout()
        actions.addWidget(button("关闭", dialog.reject))
        actions.addStretch()
        if mode in {"excel_compare", "excel_clean", "check_materials"} or mode in OFFICE_SPECS:
            practice = button("载入本页示例", name="primary")
            practice.setToolTip("将本页文件清单和设置换成练习数据，再点击开始处理。")
            def load():
                if self.load_tool_example(mode):
                    dialog.accept()
            practice.clicked.connect(load)
            actions.addWidget(practice)
        layout.addLayout(actions)
        dialog.exec()

    def load_tool_example(self, mode):
        if self.worker or self._busy or mode != self.mode:
            return False
        try:
            folder = new_run_directory(Path(self.output_edit.text())) / "上手示例"
            sources, options = _resolve("build_example")(mode, folder)
            self.extra_panels[mode].set_options(options)
            self.files[mode].clear()
            self.queue_states[mode].clear()
            self.accept_sources(sources)
            self.status.setText("已载入示例和对应设置 · 点击开始处理即可查看结果")
            return True
        except Exception as exc:
            QMessageBox.warning(self, "示例载入失败", str(exc))
            return False

    def _show_text_help(self, title, text, *, conversion=False):
        owner = self.converter_window if self.converter_is_visible() else self
        dialog = QDialog(owner)
        dialog.setWindowTitle(title)
        screen = owner.screen().availableGeometry()
        dialog.resize(min(700, screen.width() - 35), min(650, screen.height() - 55))
        layout = QVBoxLayout(dialog)
        viewer = QTextBrowser()
        viewer.setPlainText(text)
        viewer.setOpenExternalLinks(False)
        viewer.setAccessibleName(title)
        layout.addWidget(viewer, 1)
        actions = QHBoxLayout()
        if conversion:
            actions.addWidget(button("转换格式与字段说明", self.show_conversion_help))
        actions.addStretch(1)
        actions.addWidget(button("关闭", dialog.accept))
        layout.addLayout(actions)
        dialog.exec()

    def show_conversion_help(self):
        base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]
        roots = (base / "support", base, base / "程序文件" / "support", base / "程序文件")
        paths = [root / "转换格式说明.txt" for root in roots]
        text = "转换格式说明文件未找到。请保留完整的“程序文件”文件夹。\n\n独立转换：拖入文件或链接，只显示当前输入共同支持的目标格式；点击目标或拖到扇区松开即可开始。\n\nVCF / ICS 需要标准列名。请查看包内的《转换格式说明.txt》及对应样例。"
        for path in paths:
            try:
                if path.is_file() and path.stat().st_size <= 2 * 1024 * 1024:
                    text = path.read_text(encoding="utf-8-sig")
                    break
            except (OSError, UnicodeError):
                continue
        self._show_text_help("转换格式与字段说明", text)

    def show_help(self):
        self._show_text_help("使用说明与能力范围", shortcut_text(
            "青简工具箱 v" + __version__ + "\n\n"
            "默认打开宽屏工作台。点击“贴边小窗”缩至屏幕边缘，点击“展开”返回。窗口模式会自动记住。\n"
            "首页常用工具六宫格可自定义顺序，点击直达工具。Ctrl+K 搜索全部工具。最近处理最多显示四条记录，可直接打开结果目录或隐藏列表。\n\n"
            "格式转换浮窗\n"
            "点击高亮“转换”按钮或 Ctrl+Shift+C 打开。文件拖入圆环中心后点选目标；也可以直接拖到目标扇区松开。常用页最多六项，拖住文件可滚轮切换更多格式；ZIP打包独立按钮，右键可调整本类文件的顺序。支持折叠、置顶和自由拖动，主窗口关闭后浮窗与任务继续运行。\n"
            "本地输入的结果保存在原文件旁；合并任务保存到首个文件所在目录；链接保存位置可更改。原件保留，同名结果自动编号，失败原因在“查看结果”中查看。\n\n"
            "转换范围\n"
            "常用入口面向Office转PDF、旧资料转现代格式、PDF文字与页面、常见图片、网页归档、OFD和压缩包。表格有多工作表、编码或分隔符选择时先显示轻量设置；多图合并前可排序。图片与PDF清晰度可在参数中设置并记住。\n"
            "PDF转Excel/CSV已移除。全部工具中的“更多格式与内容提取”和浮窗“更多工具”保留EPUB、结构数据、通讯录、日历及图片装入文档等低频能力；说明与标准字段见《转换格式说明》。\n"
            "在线网址需要联网；保存完整资源的HTML/MHTML可离线。不执行网页脚本。全文检索和文档导出可选用本机离线 OCR，需系统支持相应语言。请留意扫描页和识别失败提示，重要内容请对照原件复核。PDF页面放入PPT和图片装入文档仍为图片，文字不能直接编辑；PPT导出Word是提取可读取文字。\n\n"
            "原有办公工具\n"
            "从“全部工具”选择任务，添加文件并设置参数后开始。常规结果写入独立文件夹；原地改名需预览，并可通过撤销清单恢复。检查、提取与对账请复核生成的结果清单。\n"
            "公文排版可配置四级标题和版式、仅检查或生成样板；自定义脱敏支持多组替换规则与记忆库。Word/PPT 模板按 {{列名}} 批量填充。\n"
            "对账、清洗、材料核查等页面有“说明示例”。这些原有表格分析工具接收 XLSX/XLSM/CSV/TSV；旧 XLS/ODS 可先通过转换浮窗转为 XLSX 再使用。数据分析输出不保留宏与原版式，公式需先计算并保存缓存。\n\n"
            "外部应用\n"
            "单独安装青叶工作簿或水流时钟后，可从“扩展工具”唤起。按 Ctrl+Shift+N 打开青叶工作簿。\n\n"
            "文件与环境\n"
            "Windows 完整运行包启动时默认执行离线快检。需要完整性复检时，在包目录运行“启动青简工具箱.cmd --verify-all”。\n发布文件夹只保留启动器、使用说明和“程序文件”三项。请完整保留“程序文件/engines”；第三方许可位于“程序文件/support/licenses”。源码首次启动可选择已有 Python 或部署位置，复用满足要求的组件，只补缺失项；初始化后可离线使用。工具不上传文档；在线网页访问会连接相应网站。"
        ), conversion=True)

    def toggle_theme(self):
        next_theme = "dark" if self.appearance.theme == "light" else "light"
        self.appearance.update_settings(theme=next_theme)

    def open_water_clock(self):
        try:
            from .water_clock import launch_clock
            launch_clock()
        except Exception as exc:
            QMessageBox.warning(self, "水流时钟启动失败", str(exc))

    def open_workleaf(self):
        try:
            _resolve("launch_workleaf")()
        except Exception as exc:
            QMessageBox.warning(self, "青叶工作簿启动失败", str(exc))

    def closeEvent(self, event):
        if self._header_reader is not None:
            self._header_reader.requestInterruption()
        if (self._interactive_owner is not None and isValid(self._interactive_owner) and self._interactive_owner.is_busy()) or self.readonly_is_busy():
            QMessageBox.information(self, "任务正在处理中", "请先停止检索或查重任务，等待处理结束后再关闭主窗口。")
            event.ignore()
            return
        if self.converter_is_visible():
            # This QMainWindow remains alive (no WA_DeleteOnClose), so the one
            # shared worker and completion slots survive closing the main UI.
            event.accept()
            return
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, "任务正在处理中", "请点击停止任务，等待当前文件完成后再关闭窗口。")
            event.ignore()
        else:
            event.accept()


def main():
    parser = argparse.ArgumentParser(description="青简工具箱")
    parser.add_argument("--screenshot", help="离屏界面检查：保存页面图片后退出")
    parser.add_argument("--native-screenshot", action="store_true", help="界面检查时使用当前屏幕的原生窗口")
    parser.add_argument("--layout-report", help="将界面检查时的窗口尺寸与布局写入 JSON")
    parser.add_argument("--page", type=int, choices=range(len(MODES)), default=None)
    parser.add_argument("--scene", choices=[item["id"] for item in SCENES], help="打开指定办公场景")
    parser.add_argument("--surface", choices=["home", "catalog", "presets", "history"], help="打开工作台页面")
    parser.add_argument("--self-check", help="运行内置离线功能检查，将报告写入指定文件")
    parser.add_argument("--converter", action="store_true", help="只打开独立格式转换小窗")
    args = parser.parse_args()
    if args.self_check:
        from .selfcheck import run
        return run(Path(args.self_check))
    if args.screenshot and not args.native_screenshot:
        os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    elif args.screenshot and args.native_screenshot:
        os.environ.pop("QT_QPA_PLATFORM", None)
    apply_process_taskbar_identity(
        APP_USER_MODEL_IDS["converter"] if args.converter else
        APP_USER_MODEL_IDS["toolbox"]
    )
    app = QApplication(sys.argv[:1])
    app.setApplicationName("青简工具箱")
    app.setOrganizationName("QingjianLocal")
    app.setWindowIcon(converter_icon() if args.converter else toolbox_icon())
    # Qt's offscreen plugin has no Windows font registry integration. Load the
    # already-installed Windows fonts for headless QA; no font is redistributed.
    if sys.platform == "win32" and not QFontDatabase.families():
        font_folder = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        for font in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf"):
            if (font_folder / font).is_file():
                QFontDatabase.addApplicationFont(str(font_folder / font))
    app.setStyle("Fusion")
    palette = app.palette()
    palette.setColor(QPalette.ColorRole.Highlight, QColor("#5b50e6"))
    palette.setColor(QPalette.ColorRole.HighlightedText, QColor("#ffffff"))
    app.setPalette(palette)
    app.setStyleSheet(STYLE)
    app.setFont(QFont(ui_font_family(), 12 if sys.platform == "darwin" else 10))
    def show_exception(exc_type, exc_value, exc_traceback):
        QMessageBox.critical(None, "操作未完成", f"请检查输入或保存位置后重试。\n{exc_value}")
    sys.excepthook = show_exception
    data_folder = os.environ.get("QINGJIAN_USER_DATA")
    if not data_folder and not args.screenshot:
        data_folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)
    window = Window(start_home=True, data_path=Path(data_folder) / "profile.json" if data_folder else None)
    window.notebook_requested.connect(window.open_workleaf)
    if args.page is not None:
        window.switch_mode(args.page)
    if args.scene:
        window.open_scene(args.scene)
    if args.surface:
        window.show_surface(args.surface)
    if args.converter:
        window.show_converter()
    else:
        window.show()
    if args.screenshot:
        def capture():
            path = Path(args.screenshot)
            path.parent.mkdir(parents=True, exist_ok=True)
            snapshot = window.converter_window.grab() if args.converter else window.grab()
            snapshot.save(str(path))
            if args.layout_report:
                target_window = window.converter_window if args.converter else window
                screen = target_window.screen()
                def rect(value):
                    return dict(x=value.x(), y=value.y(), width=value.width(), height=value.height())
                report = dict(frameGeometry=rect(target_window.frameGeometry()), availableGeometry=rect(screen.availableGeometry()),
                              screenGeometry=rect(screen.geometry()), isMaximized=target_window.isMaximized(), version=__version__,
                              quick_card_count=len(window.home_page.quick_cards),
                              home_group_count=0,
                              home_sections=["quick", "history", "personal"],
                              compact_mode=False if args.converter else window._layout_compact,
                              target="converter" if args.converter else "toolbox")
                report_path = Path(args.layout_report)
                report_path.parent.mkdir(parents=True, exist_ok=True)
                report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
            app.quit()
        QTimer.singleShot(700, capture)
    if os.environ.get("QINGJIAN_GUI_READY_FILE"):
        QTimer.singleShot(0, _write_gui_ready)
    return app.exec()
