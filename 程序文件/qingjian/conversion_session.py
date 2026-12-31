"""Conversion state shared by the floating window, without homepage widgets."""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile


def conversion_outcome(result, previous_ratio):
    """Report source counts and retain the last measured ratio on cancellation."""
    outputs = result.get("outputs", [])
    records = result.get("records", [])
    failures = sum(row.get("status") == "failed" for row in records) or len(result.get("errors") or [])
    successes = sum(row.get("status") == "success" for row in records) or len(outputs)
    if result.get("cancelled") or any(row.get("status") == "cancelled" for row in records):
        state = "已停止"
        ratio = previous_ratio
    elif failures and not outputs:
        state, ratio = "转换失败", 0
    elif failures:
        state, ratio = "部分完成", successes / (successes + failures)
    else:
        state, ratio = "转换完成", 1
    text = f"{state} · 成功 {successes} 项，失败 {failures} 项"
    if result.get("errors") and not outputs:
        text += " · " + str(result["errors"][0])
    elif result.get("warnings"):
        text += " · 部分内容需要复核，请查看结果"
    return text, min(1, max(0, ratio))


class ConversionSession:
    def __init__(self, settings_path=None, *, default_folder=None):
        self.settings_path = Path(settings_path) if settings_path else None
        self.url_folder = Path(default_folder or Path.home() / 'Downloads' / '青简快捷转换')
        self.status_text = ''
        self._running = False
        self.progress_ratio = 0
        self._last_outputs = []
        self._has_result = False
        try:
            if self.settings_path and self.settings_path.is_file() and self.settings_path.stat().st_size < 65536:
                value = json.loads(self.settings_path.read_text(encoding='utf-8')).get('url_folder')
                if isinstance(value, str) and value and '\x00' not in value and Path(value).is_absolute():
                    self.url_folder = Path(value)
        except (OSError, ValueError, TypeError, AttributeError, RecursionError):
            pass

    def set_folder(self, folder):
        folder = Path(folder)
        if not folder.is_absolute():
            raise ValueError('请选择完整的本地保存路径。')
        staged = None
        try:
            if self.settings_path:
                self.settings_path.parent.mkdir(parents=True, exist_ok=True)
                handle, name = tempfile.mkstemp(prefix='.qingjian-quick-', suffix='.tmp', dir=self.settings_path.parent)
                staged = Path(name)
                with os.fdopen(handle, 'w', encoding='utf-8') as stream:
                    json.dump({'url_folder': str(folder)}, stream, ensure_ascii=False)
                os.replace(staged, self.settings_path)
            self.url_folder = folder
        finally:
            if staged:
                staged.unlink(missing_ok=True)

    def notice(self, message):
        self.status_text = str(message)

    def begin(self, action_id, count, title=None):
        self._last_outputs = []
        self._has_result = False
        self.progress_ratio = 0
        self._running = True
        self.notice((title or '格式转换') + f' · 正在处理 {count} 项…')

    def update_progress(self, done, total, message):
        self.progress_ratio = done / max(1, total)
        self.notice(message or f'正在处理 {done} / {total}')

    def finish(self, result):
        self._last_outputs = list(result.get('outputs', []))
        self._has_result = bool(result.get('records') or result.get('errors'))
        message, self.progress_ratio = conversion_outcome(result, self.progress_ratio)
        self._running = False
        self.notice(message)
