"""Reusable Qt widgets, helpers, and BatchWorker extracted from app.py."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import traceback
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QDoubleSpinBox, QFrame, QHeaderView, QLabel,
    QPushButton, QSizePolicy, QStackedWidget, QTableWidget, QVBoxLayout,
)

from .batch import dispatch, new_run_directory, output_path, write_report
from .icons import toolbox_icon


def label(text: str, name: str | None = None, wrap: bool = False) -> QLabel:
    value = QLabel(text)
    if name:
        value.setObjectName(name)
    value.setWordWrap(wrap)
    if wrap:
        value.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
    return value


def button(text: str, callback=None, name: str | None = None) -> QPushButton:
    value = QPushButton(text)
    value.setCursor(Qt.CursorShape.PointingHandCursor)
    if callback:
        value.clicked.connect(callback)
    if name:
        value.setObjectName(name)
    return value


def _write_gui_ready():
    """Signal the selected launcher after Qt has entered its event loop.

    An ordinary launch never writes a marker. The launcher chooses a unique
    absolute path under its own log directory, rather than the source folder.
    """
    selected = os.environ.get("QINGJIAN_GUI_READY_FILE", "")
    if not selected:
        return
    path = Path(selected)
    if not path.is_absolute() or not path.parent.is_dir():
        print("界面已打开，但启动确认路径无效。", file=sys.stderr, flush=True)
        return
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", prefix=".qj-ready-", suffix=".tmp",
                                         dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump({"schema_version": 1, "pid": os.getpid(), "python": sys.executable,
                       "platform": sys.platform}, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    except OSError:
        traceback.print_exc()
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                traceback.print_exc()


def card() -> tuple[QFrame, QVBoxLayout]:
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(22, 18, 22, 20)
    layout.setSpacing(16)
    return frame, layout


def checkbox(text: str, checked: bool = False) -> QCheckBox:
    control = QCheckBox(text)
    control.setChecked(checked)
    return control


def spin(value: float, low: float, high: float, suffix: str = "", decimals: int = 1):
    control = QDoubleSpinBox()
    control.setDecimals(decimals)
    control.setRange(low, high)
    control.setValue(value)
    control.setSuffix(suffix)
    control.setMinimumWidth(100)
    return control


def icon() -> QIcon:
    return toolbox_icon()


class BatchWorker(QThread):
    file_started = Signal(int)
    file_done = Signal(int, bool, str)
    progress = Signal(int, int)
    completed = Signal(object)

    def __init__(self, mode: str, files: list[str], options: dict, base: Path):
        super().__init__()
        self.mode, self.files, self.options, self.base = mode, files, options, base

    def run(self):
        records = []
        folder = None
        fatal = ""
        report_error = ""
        try:
            folder = new_run_directory(self.base)
            for index, source in enumerate(self.files):
                if self.isInterruptionRequested():
                    break
                self.file_started.emit(index)
                target = output_path(self.mode, source, folder, self.options, index)
                record = {"输入": source, "输出": str(target), "状态": "成功"}
                try:
                    result = dispatch(self.mode, source, target, self.options)
                    warnings = result.get("warnings", [])
                    record.update({"处理统计": result.get("changes", 0), "提示": warnings})
                    record["输出"] = result.get("primary_output", str(target))
                    if result.get("reports"):
                        record["检查报告"] = result["reports"]
                        record["公文统计"] = result.get("official_summary", {})
                    text = "完成 · 请复核" if warnings else "完成"
                    self.file_done.emit(index, True, text)
                except Exception as exc:
                    record.update({"状态": "失败", "原因": str(exc), "输出": ""})
                    self.file_done.emit(index, False, str(exc))
                records.append(record)
                self.progress.emit(index + 1, len(self.files))
        except Exception as exc:
            fatal = str(exc)
        if folder:
            try:
                write_report(folder, records, self.isInterruptionRequested())
            except Exception as exc:
                report_error = str(exc)
        self.completed.emit({"folder": str(folder) if folder else "", "records": records,
                             "cancelled": self.isInterruptionRequested(), "fatal": fatal,
                             "report_error": report_error, "total": len(self.files)})


class FileTable(QTableWidget):
    paths_dropped = Signal(list)

    def __init__(self):
        super().__init__(0, 3)
        self.setHorizontalHeaderLabels(["文件 / 网页", "类型", "状态"])
        self.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.setColumnWidth(1, 80)
        self.setColumnWidth(2, 150)
        self.verticalHeader().hide()
        self.verticalHeader().setDefaultSectionSize(38)
        self.setShowGrid(False)
        self.setAlternatingRowColors(True)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setAcceptDrops(True)
        self.setMinimumHeight(82)

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dragMoveEvent(self, event):
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()

    def dropEvent(self, event):
        self.paths_dropped.emit([u.toLocalFile() if u.isLocalFile() else u.toString()
                                 for u in event.mimeData().urls()])
        event.setDropAction(Qt.DropAction.CopyAction)
        event.accept()


class StatusLabel(QLabel):
    """Retain the complete message when the fixed footer wraps long errors."""

    def setText(self, text):
        super().setText(text)
        self.setToolTip(text)


class ElidedLabel(QLabel):
    """Keep the source summary on one line without widening the workspace."""

    def __init__(self, text=""):
        super().__init__()
        self.full_text = text
        self._last_elide_key = None
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.setText(text)

    def setText(self, text):
        self.full_text = text
        self._last_elide_key = None
        self._elide()

    def _elide(self):
        width = max(0, self.contentsRect().width())
        key = (self.full_text, width)
        if key == self._last_elide_key:
            return
        self._last_elide_key = key
        super().setText(self.fontMetrics().elidedText(
            self.full_text, Qt.TextElideMode.ElideMiddle, width))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._elide()


class SettingsStack(QStackedWidget):
    def minimumSizeHint(self):
        size = super().minimumSizeHint()
        # A workflow has its own responsive, scrolling step editor. Hidden
        # pages such as image cropping must not impose their width on it.
        current = self.currentWidget()
        if current is not None and type(current).__name__ == "WorkflowPanel":
            size.setWidth(0)
        return size


class SourceBar(QFrame):
    """Accept file drops while the optional queue stays out of the way."""

    paths_dropped = Signal(list)

    def __init__(self):
        super().__init__()
        self.setObjectName("sourceBar")
        self.setAcceptDrops(True)

    def _drag_state(self, active):
        active = bool(active)
        if bool(self.property("dragActive")) == active:
            return
        self.setProperty("dragActive", active)
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls() and self.acceptDrops():
            self._drag_state(True)
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls() and self.acceptDrops():
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()

    def dragLeaveEvent(self, event):
        self._drag_state(False)
        event.accept()

    def dropEvent(self, event):
        self._drag_state(False)
        if self.acceptDrops() and event.mimeData().hasUrls():
            self.paths_dropped.emit([u.toLocalFile() if u.isLocalFile() else u.toString()
                                     for u in event.mimeData().urls()])
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
