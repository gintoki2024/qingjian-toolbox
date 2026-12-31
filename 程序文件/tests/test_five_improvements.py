"""Tests covering the five architecture, UI, concurrency, cross-platform, and OCR improvements."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

from PIL import Image
import pytest

from qingjian.core.document_export import run_document_export
from qingjian.core.ocr_engine import OcrUnavailableError, detect_ocr_backends, ocr_image, ocr_status
from qingjian.platform_support import default_document_font, platform_description, shortcut_text
from qingjian.theme import DARK_STYLE, STYLE, build_stylesheet
from qingjian.theme_tokens import DARK_TOKENS, LIGHT_TOKENS, normalize_theme, tokens_for
from qingjian.window_appearance import AppearanceController, AppearanceDialog


def test_unified_qss_tokens_and_dark_theme_persistence(desktop_application, tmp_path):
    assert set(LIGHT_TOKENS) == set(DARK_TOKENS)
    assert normalize_theme("DARK") == "dark"
    assert normalize_theme("invalid") == "light"
    assert tokens_for("dark")["bg_app"] != tokens_for("light")["bg_app"]
    assert DARK_TOKENS["bg_app"] in DARK_STYLE
    assert LIGHT_TOKENS["bg_app"] in STYLE

    path = tmp_path / "appearance.json"
    controller = AppearanceController(path)
    dialog = AppearanceDialog(controller)
    dialog.show()
    try:
        dark_index = dialog.theme_combo.findData("dark")
        assert dark_index >= 0
        dialog.theme_combo.setCurrentIndex(dark_index)
        assert controller.theme == "dark"
        assert DARK_TOKENS["bg_app"] in desktop_application.styleSheet()
        dialog.accept()
        persisted = json.loads(path.read_text(encoding="utf-8"))
        assert persisted["theme"] == "dark"
    finally:
        controller.update_settings(theme="light")
        controller.shutdown()

    # Restore light stylesheet for subsequent tests
    desktop_application.setStyleSheet(build_stylesheet("light"))


def test_app_lazy_imports_do_not_eagerly_load_heavy_modules():
    project = Path(__file__).resolve().parents[1]
    code = (
        "import sys; "
        "import qingjian.app; "
        "loaded = [m for m in ('qingjian.converter_ui', 'qingjian.redaction_library', 'qingjian.water_clock', 'qingjian.search_ui', 'qingjian.duplicates_ui') if m in sys.modules]; "
        "print(','.join(loaded))"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=str(project), capture_output=True, text=True, check=True)
    assert proc.stdout.strip() == ""


def test_cross_platform_support_module_present_and_safe():
    assert platform_description()
    assert default_document_font("仿宋") in {"仿宋", "STFangsong"}
    assert "Ctrl+Shift+C" in shortcut_text("Ctrl+Shift+C") or "⌘+Shift+C" in shortcut_text("Ctrl+Shift+C")


def test_optional_ocr_status_and_image_export(tmp_path):
    status = ocr_status()
    assert isinstance(status["backends"], list)
    assert status["backends"] == detect_ocr_backends()
    assert "rapidocr-onnxruntime" in status["install_hint"]

    img_path = tmp_path / "scan_sample.png"
    Image.new("RGB", (120, 40), color="white").save(img_path)

    with patch("qingjian.core.ocr_engine.ocr_image", return_value="青简离线识别正文"):
        result = run_document_export([img_path], tmp_path / "out", {"action": "text", "use_ocr": True})
    txt_outputs = [Path(p) for p in result["outputs"] if str(p).endswith(".txt")]
    assert len(txt_outputs) == 1
    exported = txt_outputs[0].read_text(encoding="utf-8")
    assert "青简离线识别正文" in exported

    # Default use_ocr=False skips images cleanly without calling OCR
    skipped = run_document_export([img_path], tmp_path / "out_skip", {"action": "text", "use_ocr": False})
    assert not [p for p in skipped["outputs"] if str(p).endswith(".txt")]
    assert skipped["warnings"]

    # Graceful error when no backend is available
    with patch("qingjian.core.ocr_engine.detect_ocr_backends", return_value=[]):
        with pytest.raises(OcrUnavailableError):
            ocr_image(img_path)
