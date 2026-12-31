"""Tasks and related actions for the toolbox window."""
from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import Qt, QThread, QTimer
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QHBoxLayout, QHeaderView, QMessageBox, QPlainTextEdit,
    QTableWidget, QTableWidgetItem, QVBoxLayout,
)
from shiboken6 import isValid

from .app_widgets import button, label
from .batch import validate_options
from .catalog import EXTRA_ORDER
from .tools import validate_tool_options
from .icons import bind_window_icon
from .app_modes import MODES


class _HeaderReader(QThread):
    def __init__(self, parent, requests):
        super().__init__(parent)
        self.requests = requests
        self.lines = []
        self.error = None

    def run(self):
        try:
            from .core.excel_ops import read_headers
            for source, sheet, row in self.requests:
                if self.isInterruptionRequested():
                    return
                columns = read_headers(source, sheet, row)
                self.lines.append(source.name + "\n" + "，".join(columns))
        except Exception as exc:
            self.error = str(exc) or type(exc).__name__


class TasksControllerMixin:
    def interactive_is_visible(self):
        return any(isValid(dialog) and dialog.isVisible() for dialog in self.interactive_dialogs.values())

    def open_interactive_tool(self, mode, files, options):
        dialog = self.interactive_dialogs.get(mode)
        if dialog is not None and isValid(dialog) and dialog.is_busy():
            dialog.raise_()
            dialog.activateWindow()
            return False
        if dialog is None or not isValid(dialog):
            if mode == "content_search":
                from .search_ui import DocumentSearchDialog
                dialog = DocumentSearchDialog([Path(value) for value in files], options)
                dialog.completed.connect(lambda result: self._interactive_completed(dialog, result))
                # Recheck on every restart, including after the dialog is reused.
                dialog.execution_available = lambda: isValid(self) and (
                    not dialog.options.get("use_ocr") or (not self._busy and self.worker is None)
                )
            else:
                from .duplicates_ui import DuplicatesDialog
                dialog = DuplicatesDialog([Path(value) for value in files], options)
                dialog.scan_finished.connect(lambda result: self._interactive_completed(dialog, result))
                dialog.batch_finished.connect(lambda result: self._interactive_completed(dialog, result))
                # Read-only scan can run concurrently; move/trash batch still reserves the write slot.
                dialog.scan_available = lambda: isValid(self)
                dialog.execution_available = lambda: isValid(self) and not self._busy and self.worker is None
            bind_window_icon(dialog, "search" if mode == "content_search" else "duplicates")
            dialog.busy_changed.connect(lambda busy, owner=dialog, tool=mode: self._interactive_busy(owner, busy, tool=tool))
            self.interactive_dialogs[mode] = dialog
        else:
            dialog.sources = [Path(value) for value in files]
            dialog.options = copy.deepcopy(options)
        self.appearance.register(dialog)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()
        self.result_button.setEnabled(True)
        return dialog.start_search() if mode == "content_search" else dialog.start_scan()

    def _interactive_busy(self, owner, busy, *, tool=None):
        if not isValid(self):
            return
        is_write = bool(getattr(owner, "is_write_busy", lambda: False)())
        if busy:
            uses_ocr = tool == "content_search" and owner.options.get("use_ocr")
            if is_write or uses_ocr:
                self._interactive_owner = owner
                self.set_busy(True)
                self.progress.setValue(0)
                self.status.setText(("正在检索（启用 OCR）" if uses_ocr else "重复文件正在整理") + " · 可在结果窗口停止任务")
            else:
                self._readonly_owners.add(owner)
                if not self._busy:
                    self.status.setText("只读检索/查重正在后台运行 · 主界面与转换可继续使用")
        else:
            self._readonly_owners.discard(owner)
            if self._interactive_owner is owner:
                self._interactive_owner = None
                self.set_busy(False)
                self.progress.setValue(100)
                self.status.setText(owner.status_label.text() or "结果已在窗口内显示 · 点击文件查看详情")
            elif not self._busy:
                self.status.setText(owner.status_label.text() or "结果已在窗口内显示 · 点击文件查看详情")

    def readonly_is_busy(self):
        self._readonly_owners = {owner for owner in self._readonly_owners if isValid(owner) and owner.is_busy()}
        return bool(self._readonly_owners)

    def _interactive_completed(self, owner, result):
        if isValid(self) and not owner.is_busy():
            # Result bodies remain in memory, outside recent-task history.
            self.status.setText("结果已在窗口内显示 · 点击文件查看详情")

    def shutdown_interactive(self):
        if self._header_reader is not None:
            self._header_reader.requestInterruption()
            self._header_reader.wait()
        for dialog in self.interactive_dialogs.values():
            if isValid(dialog) and dialog.is_busy():
                dialog.cancel_task()
        for dialog in self.interactive_dialogs.values():
            if isValid(dialog):
                worker = getattr(dialog, "worker", None)
                if worker is not None and worker.isRunning():
                    worker.wait()

    def show_columns(self):
        if self._header_reader is not None:
            return
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        sources = [self.files[self.mode][i] for i in rows] if rows else self.files[self.mode][:2]
        if not sources:
            path, _ = QFileDialog.getOpenFileName(self, "选择一个表格查看列名", "", "表格 (*.xlsx *.xlsm *.csv *.tsv)")
            if not path:
                return
            sources = [path]
        try:
            options = self.get_options()
            requests = []
            for index, source in enumerate(sources[:2]):
                key = "sheet"
                if self.mode == "excel_compare":
                    key = "sheet_left" if index == 0 else "sheet_right"
                requests.append((Path(source), options.get(key, ""), options.get("header_row", 1)))
            reader = _HeaderReader(self, requests)
            reader.finished.connect(self._headers_ready)
            self._header_reader = reader
            self.columns_button.setEnabled(False)
            reader.start()
        except Exception as exc:
            self._header_reader = None
            self.columns_button.setEnabled(not self._busy)
            QMessageBox.warning(self, "列名读取失败", str(exc))

    def _headers_ready(self):
        reader = self._header_reader
        self._header_reader = None
        reader.deleteLater()
        self.columns_button.setEnabled(not self._busy)
        if reader.isInterruptionRequested():
            return
        if reader.error:
            QMessageBox.warning(self, "列名读取失败", reader.error)
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("表格列名（可复制）")
        dialog.resize(650, 330)
        body = QVBoxLayout(dialog)
        text = QPlainTextEdit("\n\n".join(reader.lines))
        text.setReadOnly(True)
        body.addWidget(text)
        body.addWidget(button("关闭", dialog.accept))
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.open()

    def undo_rename(self):
        if self.worker:
            return
        path, _ = QFileDialog.getOpenFileName(self, "选择本工具生成的撤销改名清单", "", "JSON (*.json)")
        if path:
            self.launch_tool("undo_rename", [path], {})

    def set_busy(self, busy: bool):
        self._busy = busy
        self._sync_status()
        if self.converter_window is not None:
            self.converter_window.set_busy(busy, own_job=self._quick_active)
        controls = self.nav_buttons + list(self.surface_buttons.values()) + [self.content_stack.widget(i) for i in range(1, self.content_stack.count())] + [self.add_files_button, self.add_folder_button, self.add_url_button,
            self.clear_button, self.choose_output_button, self.settings, self.import_button,
            self.export_button, self.start_button, self.up_button, self.down_button, self.columns_button, self.undo_button, self.guide_button, self.preset_button]
        for control in controls:
            control.setEnabled(not busy)
        # Personal content remains usable while a background conversion runs.
        self.home_page.setEnabled(True)
        self.home_page.quick_section.setEnabled(not busy)
        self.table.setAcceptDrops(not busy)
        self.source_bar.setAcceptDrops(not busy)
        self.source_bar._drag_state(False)
        self.manage_button.setEnabled(bool(self.files[self.mode]))
        self.stop_button.setVisible(busy)
        self.stop_button.setEnabled(busy)
        for control in (self.compact_home, self.compact_tools, self.compact_history):
            control.setEnabled(not busy)
        self.back_button.setEnabled(not busy)
        if self._ui_ready:
            self.update_responsive_layout()

    def start_task(self, checked=False, *, check_official=False):
        if self.worker or self._busy:
            return
        files = self.files[self.mode].copy()
        if not files:
            QMessageBox.information(self, "还没有待处理项目", "请先添加文件或网页链接。")
            return
        try:
            options = self.get_options()
            if check_official:
                options["official_enabled"] = True
                options["official"]["operation"] = "check"
            if self.mode in EXTRA_ORDER:
                validate_tool_options(self.mode, options, files)
            else:
                validate_options(self.mode, options)
            if self.mode in {"word", "convert"} and any(Path(f).suffix.lower() in (
                    {".doc"} if self.mode == "word" else {".doc", ".docx", ".rtf"}) for f in files):
                if not self._resolve("find_libreoffice")():
                    raise ValueError("未找到 Word 排版引擎。请保留“程序文件/engines”，或使用源码启动器自检补齐后重试。")
        except Exception as exc:
            QMessageBox.warning(self, "请检查处理设置", str(exc))
            return
        if self.mode in {"content_search", "find_duplicates"}:
            self.open_interactive_tool(self.mode, files, options)
            return
        self.queue_states[self.mode].clear()
        self.refresh_table()
        self.progress.setValue(0)
        self.status.setText("正在准备结果文件夹…")
        self.active_context = {"mode": self.mode, "options": copy.deepcopy(options), "files": files.copy(),
                               "scene": self.active_scene, "title": self.title.text()}
        if self.mode in EXTRA_ORDER:
            if self.mode == "file_organize":
                self.set_busy(True)
                self.worker = self._resolve("PreviewWorker")(files, options, Path(self.output_edit.text()))
                self.worker.progress.connect(self.on_tool_progress)
                self.worker.completed.connect(self.store_preview)
                self.worker.finished.connect(self.on_worker_finished)
                self.worker.start()
            else:
                self.launch_tool(self.mode, files, options)
            return
        self.set_busy(True)
        self.worker = self._resolve("BatchWorker")(self.mode, files, options, Path(self.output_edit.text()))
        self.worker.file_started.connect(self.on_file_started)
        self.worker.file_done.connect(self.on_file_done)
        self.worker.progress.connect(self.on_progress)
        self.worker.completed.connect(self.on_complete)
        self.worker.finished.connect(self.on_worker_finished)
        self.worker.start()

    def launch_tool(self, mode, files, options, folder=None):
        self.active_context = {"mode": mode, "options": copy.deepcopy(options), "files": list(files),
                               "scene": self.active_scene, "title": "撤销原地改名" if mode == "undo_rename" else self.title.text()}
        self.set_busy(True)
        self.progress.setValue(0)
        self.status.setText("正在处理 · 结果与核查清单将写入本次文件夹")
        self.worker = self._resolve("ToolWorker")(mode, files, options, Path(self.output_edit.text()), folder)
        self.worker.progress.connect(self.on_tool_progress)
        self.worker.completed.connect(self.on_complete)
        self.worker.finished.connect(self.on_worker_finished)
        self.worker.start()

    def store_preview(self, result):
        self.pending_preview = result

    def review_preview(self):
        result, self.pending_preview = self.pending_preview, None
        if not result:
            return
        if result["fatal"]:
            QMessageBox.warning(self, "无法生成预览", result["fatal"])
        elif result["cancelled"] or not result["plan"]:
            self.status.setText("预览已取消或没有匹配文件")
        else:
            dialog = QDialog(self)
            dialog.setWindowTitle("文件改名与归档预览")
            dialog.resize(1000, 570)
            layout = QVBoxLayout(dialog)
            rename = result["options"].get("action") == "rename"
            layout.addWidget(label(f"共 {len(result['plan'])} 个文件 · " +
                                   ("执行后修改源文件名，并保存撤销清单" if rename else "将复制到结果目录，保留原件"), "cardTitle", True))
            table = QTableWidget(len(result["plan"]), 2)
            table.setHorizontalHeaderLabels(["当前路径", "处理后路径"])
            table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            for row, item in enumerate(result["plan"]):
                for column, key in enumerate(("source", "target")):
                    cell = QTableWidgetItem(str(item[key]))
                    cell.setToolTip(str(item[key]))
                    table.setItem(row, column, cell)
            layout.addWidget(table)
            actions = QHBoxLayout()
            actions.addStretch()
            actions.addWidget(button("取消", dialog.reject))
            actions.addWidget(button("执行以上改名" if rename else "执行以上复制归档", dialog.accept, "primary"))
            layout.addLayout(actions)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                options = dict(result["options"], _plan=result["plan"])
                self.launch_tool("file_organize", result["sources"], options, result["folder"])
                return
            self.status.setText("已取消预览，源文件未变更")
        if result.get("folder"):
            try:
                Path(result["folder"]).rmdir()  # Only remove an empty preview folder.
            except OSError:
                pass

    def on_file_started(self, index):
        self.queue_states[self.mode][self.files[self.mode][index]] = ("处理中…", None, "处理中…")
        self.table.item(index, 2).setText("处理中…")
        self.table.item(index, 2).setToolTip("处理中…")
        self.status.setText(f"正在处理 {index + 1} / {self.table.rowCount()} · 可继续使用电脑")

    def on_file_done(self, index, success, message):
        self.queue_states[self.mode][self.files[self.mode][index]] = (
            message if success else "失败 · 查看结果", success, message)
        item = self.table.item(index, 2)
        item.setText(message if success else "失败 · 查看结果")
        item.setForeground(QColor("#327e66" if success else "#b54e4e"))
        item.setToolTip(message)

    def on_progress(self, done, total):
        self.progress.setValue(round(done / max(1, total) * 100))

    def on_tool_progress(self, done, total, message):
        self.on_progress(done, total)
        self.status.setText(message or "正在处理…")

    def stop_task(self):
        if self._interactive_owner is not None and isValid(self._interactive_owner) and self._interactive_owner.is_busy():
            self._interactive_owner.cancel_task()
            self.stop_button.setEnabled(False)
            self.status.setText("正在停止 · 等待当前文件读取或整理结束")
            return
        if self.worker:
            self.worker.requestInterruption()
            self.stop_button.setEnabled(False)
            self.status.setText("停止请求已收到 · 当前文件完成后停止")
            if self._quick_active:
                self.conversion_session.notice("正在停止，已完成的结果会保留…")
                if self.converter_window is not None:
                    self.converter_window.cancel_button.setEnabled(False)
                    self.converter_window.notice("正在停止，已完成的结果会保留…")

    def on_complete(self, result):
        self.last_result = result
        self.last_context = copy.deepcopy(self.active_context)
        context = self.active_context or {"mode": self.mode, "title": self.title.text(), "scene": self.active_scene}
        self.profile_store.record_task(context["mode"], context["title"], result, context.get("scene", ""))
        self.active_context = None
        self.refresh_workbench()
        self.result_button.setEnabled(bool(result["folder"]))
        records = result["records"]
        successes = sum(r["状态"] == "成功" for r in records)
        failures = len(records) - successes
        if result["fatal"]:
            self.status.setText("任务未完成：" + result["fatal"])
        elif result.get("kind") == "group":
            self.status.setText(("已停止" if result["cancelled"] else "处理完成") +
                                f" · 生成 {result['output_count']} 个结果，异常 {result['error_count']} 项 · 查看结果及核查清单")
        else:
            self.status.setText(("已停止" if result["cancelled"] else "处理完成") +
                                f" · 成功 {successes} 项，失败 {failures} 项 · 点击查看结果")
        if result.get("kind") == "group":
            message = "已停止 · 查看结果" if result["cancelled"] else ("有异常 · 查看结果" if failures else "完成 · 查看结果")
            for row in range(self.table.rowCount()):
                self.table.item(row, 2).setText(message)
                self.queue_states[self.mode][self.files[self.mode][row]] = (message, None, message)
        if result["report_error"]:
            QMessageBox.warning(self, "处理记录保存失败", result["report_error"])
        if self.profile_store.last_error:
            self.status.setText(self.status.text() + " · 最近任务未能保存，本次结果仍可查看")
            self.status.setToolTip(self.status.text() + "\n" + self.profile_store.last_error)

    def on_worker_finished(self):
        finished = self.worker
        self.worker = None
        self._quick_active = False
        self.set_busy(False)
        if finished:
            finished.deleteLater()
        if self.pending_preview is not None:
            QTimer.singleShot(0, self.review_preview)

    def show_results(self):
        if self.mode in {"content_search", "find_duplicates"}:
            dialog = self.interactive_dialogs.get(self.mode)
            if dialog is not None and isValid(dialog):
                dialog.show()
                dialog.raise_()
                dialog.activateWindow()
            return
        if not self.last_result:
            return
        dialog = self._resolve("ResultDialog")(self.last_result, self, retryable=bool(self.failed_sources()))
        dialog.retry_requested.connect(lambda: QTimer.singleShot(0, self.retry_failed))
        dialog.exec()

    def failed_sources(self):
        if not self.last_context or not self.last_result or self.last_result.get("kind") == "group":
            return []
        sources = set(self.last_context["files"])
        return [row["输入"] for row in self.last_result.get("records", [])
                if row.get("状态") == "失败" and row.get("输入") in sources]

    def retry_failed(self):
        if self.worker or self._busy:
            return False
        failed = self.failed_sources()
        if not failed:
            return False
        context = copy.deepcopy(self.last_context)
        try:
            if context["mode"] == "word":
                self.word_scene_options[self._word_scene] = copy.deepcopy(self.get_options("word"))
            self.apply_options(context["mode"], context["options"])
            if context["mode"] == "word":
                self._word_scene = context.get("scene") or "word"
            self.switch_mode(MODES.index(context["mode"]))
            self.active_scene = context.get("scene", "")
            self.files[self.mode] = failed
            self.queue_states[self.mode].clear()
            self.refresh_table()
            self.start_task()
            return True
        except Exception as exc:
            QMessageBox.warning(self, "重试未开始", str(exc))
            return False
