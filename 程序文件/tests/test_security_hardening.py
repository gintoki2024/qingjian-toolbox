"""Comprehensive security hardening regression tests (SSRF, application discovery, OCR, XML, ReDoS, DPAPI)."""
from __future__ import annotations

import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from qingjian.core.common import safe_xml_fromstring, validate_safe_regex
from qingjian.core.conversion import convert_office_to_pdf
from qingjian.core.ocr_engine import _run_winrt_ocr, ocr_pdf_page
from qingjian.core.secure_store import decode_private_bytes, encode_private_bytes
from qingjian.core.web_ops import _Reader, _validate_network_target
from qingjian.redaction_memory import RedactionMemoryStore
import qingjian.water_clock as water_clock
import qingjian.workleaf as workleaf


def test_web_ops_ssrf_blocks_loopback_private_and_metadata_ips():
    for blocked in (
        "http://127.0.0.1/admin",
        "http://localhost:8080/api",
        "http://192.168.1.1/",
        "http://10.0.0.5/internal",
        "http://172.16.0.10/metrics",
        "http://169.254.169.254/latest/meta-data/",
        "http://[::1]/secret",
        "http://printer.local/status",
    ):
        with pytest.raises(ValueError, match="SSRF"):
            _validate_network_target(blocked)

    # DNS resolution returning private IP must be blocked too
    fake_addr = [(2, 1, 6, "", ("10.20.30.40", 443))]
    with patch("qingjian.core.web_ops.socket.getaddrinfo", return_value=fake_addr):
        with pytest.raises(ValueError, match="SSRF"):
            _validate_network_target("https://evil.example.com/article")

    # Explicit opt-in allows private targets when requested
    assert _validate_network_target("http://127.0.0.1/ok", allow_private=True) == "http://127.0.0.1/ok"


def test_web_ops_blocks_https_downgrade_and_strips_cross_origin_referer(monkeypatch):
    reader = _Reader("https://news.example.com/post?token=secret", timeout=10)
    reader.base_url = "https://news.example.com/post?token=secret"

    # 1. HTTPS -> HTTP redirect downgrade must be blocked
    downgrade_resp = MagicMock()
    downgrade_resp.status_code = 302
    downgrade_resp.headers = {"Location": "http://news.example.com/login"}
    downgrade_resp.url = "https://news.example.com/post"

    mock_session = MagicMock()
    mock_session.get.return_value = downgrade_resp
    reader.session = mock_session

    public_addr = [(2, 1, 6, "", ("93.184.216.34", 443))]
    with patch("qingjian.core.web_ops.socket.getaddrinfo", return_value=public_addr):
        with pytest.raises(ValueError, match="降级为明文 HTTP"):
            reader._response("https://news.example.com/post?token=secret", {})

    # 2. Cross-origin image fetch must NOT leak Referer with query tokens
    seen_headers = []

    def capture_response(url, headers):
        seen_headers.append((url, dict(headers)))
        resp = MagicMock()
        resp.status_code = 200
        resp.url = url
        resp.headers = {"Content-Type": "image/png", "Content-Length": "4"}
        resp.iter_content.return_value = [b"\x89PNG"]
        resp.__enter__ = lambda s: s
        resp.__exit__ = lambda s, *a: None
        return resp

    monkeypatch.setattr(reader, "_response", capture_response)
    with patch("qingjian.core.web_ops.socket.getaddrinfo", return_value=public_addr):
        reader._download("https://cdn.otherdomain.org/tracker.png", 1024, html=False)
        reader._download("https://news.example.com/pic.png", 1024, html=False)

    assert seen_headers[0][1] == {}  # Cross-origin: Referer omitted
    assert seen_headers[1][1] == {"Referer": "https://news.example.com/post?token=secret"}


@pytest.mark.parametrize("variable, executable, launch", [
    ("QINGJIAN_WORKLEAF_PATH", "WorkLeaf.exe", workleaf.launch_workleaf),
    ("QINGJIAN_WATERCLOCK_PATH", "WaterflowClock.exe", water_clock.launch_clock),
])
def test_external_apps_ignore_implicit_working_directory_and_script_override(
    monkeypatch, tmp_path, variable, executable, launch
):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setattr(workleaf, "_restore_windows_workleaf", lambda: False)
    monkeypatch.setattr(water_clock, "_restore_windows_clock", lambda: False)
    monkeypatch.chdir(tmp_path)
    (tmp_path / executable).write_bytes(b"UNTRUSTED")
    script = tmp_path / "untrusted.cmd"
    script.touch()
    monkeypatch.setenv(variable, str(script))
    monkeypatch.delenv("LOCALAPPDATA", raising=False)
    monkeypatch.delenv("ProgramFiles", raising=False)
    with patch("shutil.which", return_value=executable), patch("subprocess.Popen") as popen:
        with pytest.raises(FileNotFoundError, match=variable):
            launch()
        popen.assert_not_called()


def test_ocr_uses_encoded_command_and_private_temp_dir(monkeypatch, tmp_path):
    img = tmp_path / "sample.png"
    img.write_bytes(b"fake")
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = cmd
        captured["env"] = kwargs.get("env", {})
        res = MagicMock()
        res.returncode = 0
        res.stdout = "识别内容"
        return res

    monkeypatch.setattr(sys, "platform", "win32")
    with patch("qingjian.core.ocr_engine.subprocess.run", side_effect=fake_run):
        out = _run_winrt_ocr(img)
    assert out == "识别内容"
    assert "-EncodedCommand" in captured["cmd"]
    assert "-ExecutionPolicy" not in captured["cmd"]
    assert "-File" not in captured["cmd"]
    assert captured["env"]["QINGJIAN_OCR_IMAGE"] == str(img.resolve())


def test_safe_xml_regex_and_libreoffice_allowlist(tmp_path):
    with pytest.raises(ValueError, match="外部实体或文档类型"):
        safe_xml_fromstring(b'<!DOCTYPE foo [<!ENTITY xxe "boom">]><root>&xxe;</root>')
    with pytest.raises(ValueError, match="大小上限"):
        safe_xml_fromstring(b"<root/>", max_bytes=3)
    assert safe_xml_fromstring(b"<root><item>ok</item></root>").tag == "root"

    with pytest.raises(ValueError, match="嵌套量词"):
        validate_safe_regex("(a+)+$")
    with pytest.raises(ValueError, match="上限"):
        validate_safe_regex("a" * 2500)
    assert validate_safe_regex(r"姓名[：:]\s*(\S+)").search("姓名：张三").group(1) == "张三"

    from docx import Document

    fake_docx = tmp_path / "doc.docx"
    Document().save(fake_docx)
    evil_bin = tmp_path / "cmd.exe"
    evil_bin.write_bytes(b"MZ")
    with pytest.raises(ValueError, match="文件名无效"):
        convert_office_to_pdf(fake_docx, tmp_path / "out.pdf", {"libreoffice_path": str(evil_bin)})


def test_secure_store_dpapi_opt_in_roundtrip(monkeypatch, tmp_path):
    if sys.platform != "win32":
        pytest.skip("DPAPI is Windows-only")
    raw = b'{"secret":"alice=person_a"}'
    protected = encode_private_bytes(raw, encrypt=True)
    assert protected.startswith(b"QJDPAPI1:")
    assert b"person_a" not in protected
    assert decode_private_bytes(protected) == raw

    monkeypatch.setenv("QINGJIAN_ENCRYPT_REDACTION", "1")
    lib_path = tmp_path / "redaction-library.json"
    store = RedactionMemoryStore(lib_path)
    store.save_group("机密名单", [{"find": "绝密代号Alpha", "replace": "***"}])
    disk_bytes = lib_path.read_bytes()
    assert disk_bytes.startswith(b"QJDPAPI1:")
    assert b"Alpha" not in disk_bytes

    reloaded = RedactionMemoryStore(lib_path)
    assert len(reloaded.groups) == 1
    assert reloaded.groups[0]["rules"][0]["find"] == "绝密代号Alpha"
