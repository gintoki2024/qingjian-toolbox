"""Lazy-loaded converter window and quick-action controller mixin for MainWindow."""
from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QInputDialog

from .icons import bind_window_icon


class ConverterControllerMixin:
    """Owns the floating converter lifecycle and lazy imports of converter UI/workers."""

    def show_converter(self):
        if self.converter_window is None:
            from .converter_ui import ConverterWindow
            self.converter_window = ConverterWindow(self._converter_settings)
            self.converter_window.apply_theme(self.appearance.theme)
            self.appearance.changed.connect(self._sync_converter_theme)
            self.window_snap.register(self.converter_window)
            self.appearance.register(self.converter_window)
            bind_window_icon(self.converter_window, "converter")
            self.converter_window.submitted.connect(self.request_conversion)
            self.converter_window.advanced_requested.connect(self.show_advanced_conversion)
            self.converter_window.options_requested.connect(self.choose_conversion_options)
            self.converter_window.cancel_requested.connect(self.stop_task)
            self.converter_window.results_requested.connect(self.show_quick_results)
            self.converter_window.folder_requested.connect(self.open_quick_folder)
            self.converter_window.choose_folder_requested.connect(self.choose_converter_folder)
            self.converter_window.help_requested.connect(self.show_conversion_help)
            self.converter_window.dock_requested.connect(self.dock_converter)
            QApplication.instance().aboutToQuit.connect(self.converter_window.shutdown)
            if self.worker is not None and self._quick_active:
                self.worker.progress.connect(self.converter_window.update_progress)
                self.converter_window.progress.show()
        self.converter_window.set_url_folder(self.conversion_session.url_folder)
        self.converter_window.set_busy(self._busy, own_job=self._quick_active)
        if self._quick_active:
            self.converter_window.notice(self.conversion_session.status_text)
        elif self.quick_result and not self.converter_window._has_result:
            # Reopening the float restores the last conversion result.
            self.converter_window._last_outputs = list(self.conversion_session._last_outputs)
            self.converter_window._has_result = True
            self.converter_window.set_busy(False)
            self.converter_window.notice(self.conversion_session.status_text)
        self.converter_window.show_window()

    def _sync_converter_theme(self, settings):
        if self.converter_window is not None:
            self.converter_window.apply_theme(settings.get("theme", "light"))

    def converter_is_visible(self):
        return self.converter_window is not None and self.converter_window.isVisible()

    def dock_converter(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        if self.converter_window is not None:
            self.converter_window.save_position()
            self.converter_window.hide()

    def choose_converter_folder(self):
        if self._busy:
            return
        session = self.conversion_session
        folder = QFileDialog.getExistingDirectory(self.converter_window or self, "链接转换结果保存位置", str(session.url_folder))
        if folder:
            try:
                session.set_folder(folder)
                self.update_converter_folder(session.url_folder)
            except OSError as exc:
                self._quick_notice("保存位置未能记住，请检查目录权限：" + str(exc))

    def update_converter_folder(self, folder):
        if self.converter_window is not None:
            self.converter_window.set_url_folder(folder)

    def _quick_notice(self, message):
        self.conversion_session.notice(message)
        if self.converter_window is not None:
            self.converter_window.notice(message)

    def _conversion_dialog(self, dialog):
        self.window_snap.register(dialog)
        self.appearance.register(dialog)
        self.set_busy(True)
        try:
            return dialog.exec() == QDialog.DialogCode.Accepted
        finally:
            self.set_busy(False)

    def request_conversion(self, action_id, sources, options=None, *, force_options=False):
        """Only ambiguous operations need a lightweight preflight dialog."""
        if self.worker or self._busy:
            self._quick_notice("已有任务正在处理，完成后可继续转换。")
            return False
        if not sources:
            self._quick_notice("请先放入文件，再选择转换目标。")
            return False
        if not self.converter_window:
            self.show_converter()
        preferences = self.converter_window.preferences
        chosen = dict(preferences.options(sources) if options is None else options)
        key = str(action_id).removeprefix('convert:')
        extensions = {Path(str(s)).suffix.lower() for s in sources}
        needs_review = options is None and (
            (key in {'csv', 'tsv'} and bool(extensions & {'.xls', '.xlsx', '.ods'})) or
            (bool(extensions & {'.csv', '.tsv'}) and key != 'pack_zip') or
            (key in {'images_pdf', 'images_docx', 'images_pptx'} and len(sources) > 1)
        )
        if needs_review or force_options:
            from .converter_dialogs import ConversionOptionsDialog
            dialog = ConversionOptionsDialog(action_id, list(sources), chosen, self.converter_window)
            try:
                if not self._conversion_dialog(dialog):
                    return False
                chosen, sources = dialog.options(), dialog.ordered_sources()
                try:
                    preferences.remember_options(sources, chosen)
                except OSError as exc:
                    self._quick_notice("参数仅用于本次，默认值未能保存：" + str(exc))
            finally:
                dialog.deleteLater()
        return self.start_quick_action(action_id, sources, options=chosen)

    def choose_conversion_options(self):
        if self.worker or self._busy or self.converter_window is None:
            return
        sources = list(self.converter_window.sources)
        if not sources:
            self._quick_notice("先拖入文件，再选择目标和参数。")
            return
        from .converter_hub import available_targets
        targets = available_targets(sources)
        if not targets:
            self.show_advanced_conversion(sources)
            return
        titles = [row['title'] for row in targets]
        title, ok = QInputDialog.getItem(self.converter_window, "转换参数", "先选择本次转换目标", titles, 0, False)
        if ok:
            self.request_conversion(targets[titles.index(title)]['id'], sources, force_options=True)

    def show_advanced_conversion(self, sources=None):
        if self.worker or self._busy:
            self._quick_notice("已有任务正在处理，完成后可继续转换。")
            return
        if not sources:
            sources, _ = QFileDialog.getOpenFileNames(self, "更多格式与内容提取 · 选择文件", "", "所有文件 (*)")
        if not sources:
            return
        from .converter_dialogs import AdvancedConversionDialog
        owner = self.converter_window if self.converter_is_visible() else self
        dialog = AdvancedConversionDialog(list(sources), owner)
        action = ''
        try:
            if self._conversion_dialog(dialog):
                action = dialog.selected_action()
        finally:
            dialog.deleteLater()
        if action:
            self.request_conversion(action, list(sources))

    def start_quick_action(self, action_id, sources, options=None):
        if self.worker or self._busy:
            self._quick_notice("已有任务正在处理，完成后可继续转换。")
            return False
        from .converter_ui import target_title as conversion_target_title
        from .quick_actions import MAX_INPUTS as QUICK_MAX_INPUTS, QuickActionWorker, validate_sources as validate_quick_sources
        panel = self.conversion_session
        if not isinstance(action_id, str) or not sources:
            self._quick_notice("请选择有效的快捷通道和待处理内容。")
            return False
        if len(sources) > QUICK_MAX_INPUTS:
            self._quick_notice(f"一次快捷转换最多处理 {QUICK_MAX_INPUTS} 项，请分批拖入。")
            return False
        if not any(not validate_quick_sources(action_id, [source]) for source in sources):
            self._quick_notice("\n".join(validate_quick_sources(action_id, sources)[:3]))
            return False
        if not self.converter_is_visible():
            self.show_converter()
        self._quick_active = True
        self._quick_action_id = action_id
        self._quick_title = conversion_target_title(action_id)
        if action_id.startswith('convert:'):
            from .converter_hub import available_targets
            self._quick_title = next((row['title'] for row in available_targets(sources, scope='all')
                                      if row['id'] == action_id), self._quick_title)
        self.last_context = None
        self.active_context = None
        panel.begin(action_id, len(sources), title=self._quick_title)
        if self.converter_window is not None:
            self.converter_window.begin(action_id, len(sources), title=self._quick_title)
        self.set_busy(True)
        self.worker = QuickActionWorker(action_id, list(sources), panel.url_folder, self, options=options)
        self.worker.progress.connect(panel.update_progress)
        if self.converter_window is not None:
            self.worker.progress.connect(self.converter_window.update_progress)
        self.worker.completed.connect(self.on_quick_complete)
        self.worker.finished.connect(self.on_worker_finished)
        self.worker.start()
        return True

    def on_quick_complete(self, result):
        self._raw_conversion_result = copy.deepcopy(result)
        panel = self.conversion_session
        panel.finish(result)
        if self.converter_window is not None:
            self.converter_window.finish(result)
        records = [{"输入": row.get("source", ""), "输出": row.get("output", ""),
                    "状态": {"success": "成功", "failed": "失败", "cancelled": "已停止"}.get(row.get("status"), "失败"),
                    "原因": row.get("error", ""), "提示": row.get("warnings", []),
                    "处理统计": row.get("changes", 0)} for row in result.get("records", [])]
        outputs = result.get("outputs", [])
        folder = str(Path(outputs[0]).parent) if outputs else ""
        self.last_result = {"kind": "quick", "folder": folder, "records": records,
                            "cancelled": result.get("cancelled", False), "total": result.get("total", len(records)),
                            "fatal": "；".join(str(value) for value in result.get("errors", [])) if not records else "", "report_error": ""}
        self.last_context = None
        self.quick_result = copy.deepcopy(self.last_result)
        mode = {"web_to_word": "web", "to_text": "document_export", "image_to_jpg": "image_pack", "image_to_png": "image_pack"}.get(self._quick_action_id, "convert")
        self.profile_store.record_task(mode, "快捷 · " + self._quick_title, self.last_result, "quick:" + self._quick_action_id)
        self.refresh_workbench()
        self.result_button.setEnabled(bool(records))
        self.status.setText(panel.status_text)
        self.progress.setValue(round(100 * panel.progress_ratio))

    def open_quick_folder(self):
        outputs = self.conversion_session._last_outputs
        if outputs:
            first = Path(outputs[0])
            folder = first if first.is_dir() else first.parent
            if folder.is_dir():
                QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))

    def show_quick_results(self):
        raw = getattr(self, '_raw_conversion_result', None)
        if raw:
            from .converter_dialogs import ConversionResultDialog
            owner = self.converter_window if self.converter_is_visible() else self
            dialog = ConversionResultDialog(raw, owner)
            # The original worker's finished event must release the shared slot
            # before a retry can start. Defer the request until this dialog closes.
            retry = []
            dialog.retry_requested.connect(lambda action, sources, options: retry.append((action, sources, options)))
            self.window_snap.register(dialog)
            self.appearance.register(dialog)
            dialog.exec()
            dialog.deleteLater()
            if retry:
                action, sources, options = retry[-1]
                QTimer.singleShot(0, lambda: self.request_conversion(action, sources, options))
        elif self.quick_result:
            from .results_view import ResultDialog
            owner = self.converter_window if self.converter_is_visible() else self
            ResultDialog(self.quick_result, owner, title="快捷转换 · 结果详情").exec()
