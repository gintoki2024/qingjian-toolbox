"""End-to-end tests for layout-preserving and official-document (GB/T 9704) PDF-to-Word modes."""
from __future__ import annotations

import sys
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.shared import Cm, Pt
import pytest

from qingjian.core.conversion import pdf_to_word


def _make_sample_pdf(path: Path) -> Path:
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen import canvas

    font_name = "Helvetica"
    for candidate in (Path("C:/Windows/Fonts/msyh.ttc"), Path("C:/Windows/Fonts/simsun.ttc"), Path("C:/Windows/Fonts/simhei.ttf")):
        if candidate.is_file():
            try:
                pdfmetrics.registerFont(TTFont("TestCJK", str(candidate), subfontIndex=0))
                font_name = "TestCJK"
                break
            except Exception:
                continue

    w, h = A4
    c = canvas.Canvas(str(path), pagesize=A4)
    # Centered title
    c.setFont(font_name, 20)
    c.drawCentredString(w / 2, h - 72, "关于开展专项核查工作的通知" if font_name == "TestCJK" else "Official Notice Title")
    # Level 1 heading
    c.setFont(font_name, 14)
    c.drawString(72, h - 120, "一、工作目标" if font_name == "TestCJK" else "1. Objectives")
    # Level 2 heading
    c.setFont(font_name, 13)
    c.drawString(72, h - 148, "（一）重点任务" if font_name == "TestCJK" else "(1) Key Tasks")
    # Body paragraph with 2-char indent
    c.setFont(font_name, 12)
    c.drawString(96, h - 178, "各部门要高度重视本次核查工作，确保材料真实准确。" if font_name == "TestCJK" else "All departments must verify materials accurately.")
    # Right-aligned date
    c.drawRightString(w - 72, h - 240, "2026年11月27日" if font_name == "TestCJK" else "2026-11-27")
    c.showPage()
    c.save()
    return path


def test_pdf_to_word_preserve_mode_keeps_alignment_and_font_sizes(tmp_path):
    pdf_path = _make_sample_pdf(tmp_path / "sample.pdf")
    out_path = tmp_path / "preserved.docx"
    result = pdf_to_word(pdf_path, out_path, {"pdf_mode": "preserve"})
    assert result["changes"] == 1
    assert out_path.is_file()

    doc = Document(out_path)
    texts = [p.text.strip() for p in doc.paragraphs if p.text.strip()]
    assert len(texts) >= 4
    # First paragraph (title) should be centered and larger than body
    title_p = next(p for p in doc.paragraphs if p.text.strip())
    assert title_p.alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert title_p.runs[0].font.size.pt >= 18.0
    # Last paragraph (date) should be right-aligned
    last_p = [p for p in doc.paragraphs if p.text.strip()][-1]
    assert last_p.alignment == WD_ALIGN_PARAGRAPH.RIGHT


def test_pdf_to_word_official_mode_applies_gb9704_layout(tmp_path):
    pdf_path = _make_sample_pdf(tmp_path / "official_src.pdf")
    out_path = tmp_path / "official.docx"
    result = pdf_to_word(pdf_path, out_path, {"pdf_mode": "official"})
    assert result["changes"] == 1
    assert out_path.is_file()

    doc = Document(out_path)
    sec = doc.sections[0]
    assert abs(sec.top_margin.cm - 3.7) < 0.05
    assert abs(sec.bottom_margin.cm - 3.5) < 0.05
    assert abs(sec.left_margin.cm - 2.8) < 0.05
    assert abs(sec.right_margin.cm - 2.6) < 0.05

    non_empty = [p for p in doc.paragraphs if p.text.strip()]
    assert len(non_empty) >= 4
    # Title should be 22pt centered
    assert non_empty[0].alignment == WD_ALIGN_PARAGRAPH.CENTER
    assert non_empty[0].runs[0].font.size == Pt(22)
    # Level 2 heading must NEVER use 楷体_GB2312
    for p in non_empty:
        for run in p.runs:
            assert run.font.name != "楷体_GB2312"


def test_pdf_to_word_invalid_mode_raises(tmp_path):
    pdf_path = _make_sample_pdf(tmp_path / "bad.pdf")
    with pytest.raises(ValueError):
        pdf_to_word(pdf_path, tmp_path / "bad.docx", {"pdf_mode": "unknown"})
