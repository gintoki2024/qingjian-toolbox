"""Phase 1 regression checks for data integrity and interactive task lifetime."""
import csv
import subprocess
import threading
import time
import zipfile
from unittest.mock import Mock

import pytest
from openpyxl import Workbook
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QDialog, QMessageBox, QPlainTextEdit

from qingjian import home_content_ui
from qingjian.app import Window
from qingjian.converter_dialogs import ConversionOptionsDialog
from qingjian.converter_hub import _safe_options
from qingjian.core import common, conversion, format_data, format_tables, ocr_engine
from qingjian.core.search_session import search_documents, validate_search_options


def _wait_for_ui(predicate):
    limit = time.monotonic() + 8
    while not predicate() and time.monotonic() < limit:
        QApplication.processEvents()
        time.sleep(.005)
    assert predicate()


@pytest.fixture
def phase_window(tmp_path):
    window = Window(data_path=tmp_path / "user" / "profile.json")
    yield window
    window.shutdown_interactive()
    _wait_for_ui(lambda: window._interactive_owner is None and window._header_reader is None)
    for dialog in window.interactive_dialogs.values():
        dialog.close()
        dialog.deleteLater()
    window.window_snap.shutdown()
    window.appearance.shutdown()
    window.close()
    window.deleteLater()


def test_column_reader_async_result_and_failure(phase_window, tmp_path, monkeypatch):
    window = phase_window
    path = tmp_path / "列.csv"
    path.write_text("标题", encoding="utf8")
    window.files[window.mode] = [str(path)]
    monkeypatch.setattr(window, "get_options", lambda: {"header_row": 2})
    errors = []
    monkeypatch.setattr(QMessageBox, "warning", lambda _, title, message: errors.append((title, message)))
    release = threading.Event()
    started = threading.Event()

    def read(source, sheet, row):
        assert threading.current_thread() is not threading.main_thread()
        assert source == path and row == 2
        started.set()
        assert release.wait(4)
        return ["标题", "金额"]

    monkeypatch.setattr("qingjian.core.excel_ops.read_headers", read)
    try:
        window.show_columns()
        _wait_for_ui(started.is_set)
        assert window._header_reader.isRunning()
    finally:
        release.set()
    _wait_for_ui(lambda: window._header_reader is None)
    dialog = next(d for d in window.findChildren(QDialog) if d.windowTitle() == "表格列名（可复制）")
    text = dialog.findChild(QPlainTextEdit)
    assert text.isReadOnly() and "标题，金额" in text.toPlainText()
    dialog.close()

    def fail(*args):
        raise OSError("文件不可读")

    monkeypatch.setattr("qingjian.core.excel_ops.read_headers", fail)
    window.show_columns()
    _wait_for_ui(lambda: bool(errors))
    assert errors == [("列名读取失败", "文件不可读")]


def test_search_ocr_checks_slot_on_start_and_restart(phase_window, tmp_path):
    window = phase_window
    source = tmp_path / "检索.txt"
    source.write_text("正文", encoding="utf8")
    options = {"query": "正文", "use_ocr": True}
    window.set_busy(True)
    assert not window.open_interactive_tool("content_search", [source], options)
    dialog = window.interactive_dialogs["content_search"]
    assert not dialog.is_busy()
    window.set_busy(False)
    assert dialog.start_search()
    assert window._busy and window._interactive_owner is dialog
    _wait_for_ui(lambda: not window._busy)
    assert window._interactive_owner is None and not dialog.is_busy()
    window.set_busy(True)
    assert not dialog.start_search()
    window.set_busy(False)


def test_home_settings_error_and_retry(tmp_path):
    path = tmp_path / "home.json"
    path.write_bytes(b"broken")
    panel = home_content_ui.PersonalHomePanel(path)
    try:
        panel.show()
        QApplication.processEvents()
        assert "设置无法读取" in panel.notice.text()
        assert panel.retry_button.isVisible() and panel.retry_button.text() == "重试"
        assert not panel.empty.isVisible()
        assert path.read_bytes() == b"broken"
        path.write_text('{"schema": 1, "settings": {"display_mode": "quotes"}}', encoding="utf-8")
        panel.retry_button.click()
        assert panel.retry_button.isHidden()
        assert panel.settings["display_mode"] == "quotes"
        assert panel.collapsed and panel.empty.isHidden() and panel.notice.isHidden()
        panel.collapse_button.click()
        assert panel.empty.isVisible() and panel.notice.isHidden()
    finally:
        panel.close()
        panel.deleteLater()


@pytest.fixture
def phase_workbook(tmp_path):
    source = tmp_path / '多表.xlsx'
    book = Workbook()
    book.active.title = '空表'
    for title, state in [('公开', 'visible'), ('内部', 'hidden'), ('机密', 'veryHidden')]:
        sheet = book.create_sheet(title)
        sheet.sheet_state = state
        sheet.append(['姓名'])
        sheet.append([title])
    book.save(source)
    return source


def test_phase_export_scope_and_empty(phase_workbook, tmp_path):
    target = tmp_path / '公开.csv'
    result = format_tables.convert(phase_workbook, target, {'sheet_mode': 'all'})
    assert result['outputs'] == [target] and result['output_sheets'] == ['公开']
    assert '公开' in target.read_text(encoding='utf-8-sig')
    assert any('2 张隐藏工作表' in note and '包含隐藏工作表' in note for note in result['warnings'])
    assert '工作表“空表”为空，已跳过导出。' in result['warnings']
    options = _safe_options({'sheet_mode': 'all', 'include_hidden_sheets': True})
    result = format_tables.convert(phase_workbook, tmp_path / '全部.tsv', options)
    assert result['output_sheets'] == ['公开', '内部', '机密']
    for name in ('内部', '机密'):
        with pytest.raises(ValueError, match='包含隐藏工作表'):
            format_tables.convert(phase_workbook, tmp_path / '拒绝.csv', {'sheet': name})
        with pytest.raises(ValueError, match='包含隐藏工作表'):
            format_data.read_table(phase_workbook, options={'sheet': name})
        assert format_data.read_table(phase_workbook, options={**options, 'sheet': name}) == [{'姓名': name}]
    empty = tmp_path / '空.csv'
    with pytest.raises(ValueError, match='均为空'):
        format_tables.convert(phase_workbook, empty, {'sheet': '空表'})
    assert not empty.exists()


def test_phase_sheet_preview(phase_workbook):
    dialog = ConversionOptionsDialog('convert:csv', [phase_workbook], {'sheet_mode': 'selected'})
    try:
        deadline = time.monotonic() + 4
        while dialog._preview_pending and time.monotonic() < deadline:
            QApplication.processEvents()
            QTest.qWait(5)
        assert '隐藏工作表 2 张' in dialog.preview_note.text()
        assert dialog.options()['include_hidden_sheets'] is False
        assert dialog.sheet_combo.count() == 2
        dialog.include_hidden_sheets.setChecked(True)
        assert dialog.sheet_combo.count() == 4
        dialog.sheet_combo.setCurrentIndex(3)
        assert dialog.sheet_combo.currentText() == '机密（隐藏）'
        assert dialog.options()['sheet'] == '机密'
        assert dialog.options()['include_hidden_sheets'] is True
        dialog.include_hidden_sheets.setChecked(False)
        assert dialog.sheet_combo.count() == 2
    finally:
        dialog.reject()
        dialog.deleteLater()


def test_phase_cached_formula_and_explicit_text(tmp_path):
    book = Workbook()
    book.active.append(['结果'])
    book.active.append(['=1+1'])
    book.create_sheet('内部').sheet_state = 'hidden'
    source = tmp_path / '公式.xlsx'
    book.save(source)
    with pytest.raises(ValueError, match='A2 含有未缓存'):
        format_data.read_table(source)
    assert format_data.read_table(source, options={'formula_mode': 'text'}) == [{'结果': '=1+1'}]
    cached = tmp_path / '缓存.xlsx'
    with zipfile.ZipFile(source) as src, zipfile.ZipFile(cached, 'w') as dst:
        for name in src.namelist():
            data = src.read(name)
            if name == 'xl/worksheets/sheet1.xml':
                data = data.replace(b'</f><v></v>', b'</f><v>2</v>')
            dst.writestr(name, data)
    assert format_data.read_table(cached) == [{'结果': 2}]


@pytest.mark.parametrize('suffix', ['csv', 'tsv'])
def test_phase_csv_safety_and_encoding(tmp_path, suffix):
    for value in (-1, '-123', '-12.34', '-1.5e3', '文本'):
        assert format_tables.sanitize_csv_value(value) == value
    for value in ('=1+1', '+1', '@x', '-1+1'):
        assert format_tables.sanitize_csv_value(value) == "'" + value
    source = tmp_path / '数据.json'
    source.write_text('[{"=标题":"-cmd","字段":"+2"}]', encoding='utf-8')
    target = tmp_path / ('数据.' + suffix)
    dialog = ConversionOptionsDialog('convert:' + suffix, [source], {'encoding': 'gb18030', 'delimiter': ';'})
    try:
        result = format_data.convert(source, target, _safe_options(dialog.options()))
    finally:
        dialog.reject()
        dialog.deleteLater()
    assert result['warnings']
    with target.open(encoding='gb18030') as stream:
        assert list(csv.reader(stream, delimiter=';')) == [["'=标题", '字段'], ["'-cmd", "'+2"]]
    ordinary = tmp_path / '原表.csv'
    ordinary.write_text('@列,数值\n=1+1,-3\n', encoding='utf-8')
    output = tmp_path / ('普通.' + suffix)
    assert format_tables.convert(ordinary, output)['warnings']
    with output.open(encoding='utf-8-sig') as stream:
        assert list(csv.reader(stream, delimiter=',' if suffix == 'csv' else '\t')) == [["'@列", '数值'], ["'=1+1", '-3']]


def _search_mixed_pdf(path, scanned_pages=1):
    from PIL import Image
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    pdf = Canvas(str(path))
    pdf.drawString(40, 750, "alpha")
    pdf.showPage()
    image = ImageReader(Image.new("RGB", (20, 20), "white"))
    for _ in range(scanned_pages):
        pdf.drawImage(image, 40, 600)
        pdf.showPage()
    pdf.save()


def test_search_mixed_pdf_coverage_and_ocr_failure(tmp_path, monkeypatch):
    from qingjian.core import document_export, ocr_engine

    path = tmp_path / "mixed.pdf"
    _search_mixed_pdf(path)
    report = search_documents([path], {"query": "alpha"})
    assert report.hit_count == 1 and not report.errors
    assert any("第2页" in note and "扫描" in note and "未启用 OCR" in note for note in report.warnings)

    calls = []

    def unavailable(source, index, *, password, cancel):
        calls.append((source, index, cancel))
        raise ocr_engine.OcrUnavailableError("缺少语言包")

    def stop():
        return False

    monkeypatch.setattr(ocr_engine, "ocr_pdf_page", unavailable)
    options = {"query": "alpha", "use_ocr": True}
    report = search_documents([path], options, cancel=stop)
    assert report.hit_count == 1 and not report.errors
    assert any("第2页" in note and "缺少语言包" in note for note in report.warnings)
    notes = []
    chunks = list(document_export._pdf_text(path, options, notes, stop))
    assert "不执行 OCR" not in "".join(chunks + notes)
    assert calls == [(path, 1, stop)] * 2


def test_search_cancel_between_scanned_pages(tmp_path, monkeypatch):
    from pdfplumber.page import Page

    path = tmp_path / "scans.pdf"
    _search_mixed_pdf(path, 5)
    pages = []
    extract = Page.extract_text

    def tracked(page):
        pages.append(page.page_number)
        return extract(page)

    monkeypatch.setattr(Page, "extract_text", tracked)
    report = search_documents([path], {"query": "alpha"}, cancel=lambda: len(pages) >= 2)
    assert report.cancelled and pages == [1, 2]
    assert report.hit_count == 1 and report.files[0].partial
    assert any("第2页" in warning for warning in report.warnings)


def test_search_excel_cached_visible_and_explicit_modes(tmp_path):
    from zipfile import ZipFile
    from openpyxl import Workbook

    book = Workbook()
    book.active.append(["=40+2"])
    secret = book.create_sheet("hidden")
    secret.sheet_state = "veryHidden"
    secret.append(["classified"])
    source = tmp_path / "source.xlsx"
    book.save(source)
    book.close()
    path = tmp_path / "cache.xlsx"
    with ZipFile(source) as original, ZipFile(path, "w") as modified:
        for name in original.namelist():
            data = original.read(name)
            if name == "xl/worksheets/sheet1.xml":
                data = data.replace(b"<v></v>", b"<v>42</v>")
            modified.writestr(name, data)
    options = {"query": "42\n40+2\nclassified"}
    report = search_documents([path], options)
    assert report.hit_count == 1 and report.files[0].hits[0].text == "42"
    assert any("跳过" in note and "隐藏工作表" in note for note in report.warnings)
    report = search_documents([path], dict(options, excel_value_mode="formula", include_hidden_sheets=True))
    assert [hit.text for hit in report.files[0].hits] == ["=40+2", "classified"]
    assert not report.warnings


@pytest.mark.parametrize("invalid", [{"use_ocr": 1}, {"include_hidden_sheets": "false"}, {"excel_value_mode": []}])
def test_search_invalid_scope_options(invalid):
    with pytest.raises(ValueError):
        validate_search_options({"query": "demo", **invalid})


def test_phase1_pdfium_session_and_lock(monkeypatch, tmp_path):
    import pypdfium2 as pdfium
    from PIL import Image

    lock = common.PDFIUM_LOCK
    assert lock is conversion.PDFIUM_LOCK is ocr_engine.PDFIUM_LOCK
    with lock, lock:
        assert lock._is_owned()

    def check_locked(value):
        def checked(*args, **kwargs):
            assert lock._is_owned()
            return value
        return checked

    class Document:
        __len__ = check_locked(2)
        close = check_locked(None)

        def __getitem__(self, index):
            assert lock._is_owned()
            page = Mock()
            page.get_size.side_effect = check_locked((100, 100))
            page.close.side_effect = check_locked(None)
            bitmap = Mock()
            bitmap.to_pil.side_effect = check_locked(Image.new("RGB", (10, 10)))
            bitmap.close.side_effect = check_locked(None)
            page.render.side_effect = check_locked(bitmap)
            return page

    def batch(paths, cancel=None):
        assert not lock._is_owned()
        assert len(paths) == 2 and all(path.is_file() for path in paths)
        return ["one", "two"]

    opened = Mock(side_effect=check_locked(Document()))
    monkeypatch.setattr(pdfium, "PdfDocument", opened)
    monkeypatch.setattr(ocr_engine, "_private_ocr_temp_dir", lambda: tmp_path)
    monkeypatch.setattr(ocr_engine, "_run_winrt_ocr_batch", batch)
    pdf = tmp_path / "source.pdf"
    pdf.write_bytes(b"%PDF-")
    assert ocr_engine.ocr_pdf(pdf, backend="winrt_ocr") == [(1, "one"), (2, "two")]
    opened.assert_called_once()
    assert conversion._validate_pdf(pdf) == 2
    with pytest.raises(common.CancelledError):
        ocr_engine.ocr_pdf_page(pdf, 0, cancel=lambda: True)
    assert opened.call_count == 2


def test_phase1_winrt_batch_start_and_cancel(monkeypatch, tmp_path):
    monkeypatch.setattr(ocr_engine.sys, "platform", "win32")
    popen = Mock()
    proc = popen.return_value
    proc.returncode = 0
    proc.communicate.side_effect = [subprocess.TimeoutExpired("ocr", 0.1), ('["one","two"]', "")]
    monkeypatch.setattr(ocr_engine.subprocess, "Popen", popen)
    paths = [tmp_path / "1.png", tmp_path / "2.png"]
    assert ocr_engine._run_winrt_ocr_batch(paths) == ["one", "two"]
    popen.assert_called_once()
    assert popen.call_args.args[0][0] == "powershell.exe"
    assert "-EncodedCommand" in popen.call_args.args[0]
    assert proc.communicate.call_args.kwargs["input"] is None

    stop = Mock()
    monkeypatch.setattr(ocr_engine, "_terminate_process_tree", stop)
    proc.communicate.side_effect = subprocess.TimeoutExpired("ocr", 0.1)
    cancelled = iter([False, False, True])
    with pytest.raises(common.CancelledError):
        ocr_engine._run_winrt_ocr_batch(paths, cancel=lambda: next(cancelled))
    stop.assert_called_once_with(proc)


def test_phase1_winrt_chinese_language_probe(monkeypatch):
    monkeypatch.setattr(ocr_engine.sys, "platform", "win32")
    monkeypatch.setattr(ocr_engine.shutil, "which", lambda name: "test-shell")
    run = Mock(return_value=Mock(returncode=1))
    monkeypatch.setattr(ocr_engine.subprocess, "run", run)
    try:
        assert not ocr_engine._has_winrt_ocr()
        assert not ocr_engine._has_winrt_ocr()
        run.assert_called_once()
        assert "zh-Hans-CN" in run.call_args.args[0][-1]
        assert "IsLanguageSupported" in run.call_args.args[0][-1]
    finally:
        ocr_engine._probe_winrt_ocr.cache_clear()
