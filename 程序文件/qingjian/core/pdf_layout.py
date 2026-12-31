"""Layout-preserving and official-document (GB/T 9704) PDF-to-Word builders."""
from __future__ import annotations

import re
import sys
from statistics import median
from typing import Any

from ..platform_support import default_document_font

_OFFICIAL_BREAK_PATTERNS = (
    re.compile(r"^[一二三四五六七八九十百千万零〇]+、"),
    re.compile(r"^[（(][一二三四五六七八九十百千万零〇]+[）)]"),
    re.compile(r"^\d+\.(?!\d)"),
    re.compile(r"^[（(]\d+[）)]"),
    re.compile(r"^第[一二三四五六七八九十百千万零〇\d]+条"),
    re.compile(r"^附件[：:\d\s]"),
    re.compile(r"^\d{4}年\d{1,2}月\d{1,2}日$"),
)

_SENTENCE_END = frozenset("。！？；：.!?;:”’）)")


def _cjk(ch: str) -> bool:
    return "\u2e80" <= ch <= "\u9fff" or "\uf900" <= ch <= "\ufaff"


def _map_pdf_font(fontname: str) -> tuple[str, bool, bool]:
    raw = str(fontname or "")
    lower = raw.lower()
    bold = any(tag in lower for tag in ("bold", "heavy", "black", "demi", "semibold", "simhei", "heiti"))
    italic = any(tag in lower for tag in ("italic", "oblique"))
    if any(tag in lower for tag in ("fangsong", "仿宋", "stfangsong")):
        family = default_document_font("仿宋")
    elif any(tag in lower for tag in ("kaiti", "kai", "楷体", "stkaiti")):
        family = default_document_font("楷体")
    elif any(tag in lower for tag in ("heiti", "simhei", "黑体", "stheiti")):
        family = default_document_font("黑体")
    elif any(tag in lower for tag in ("yahei", "msyh", "pingfang", "微软雅黑")):
        family = default_document_font("微软雅黑")
    elif any(tag in lower for tag in ("xiaobiao", "小标宋")):
        family = default_document_font("方正小标宋简体")
    else:
        family = default_document_font("宋体")
    return family, bold, italic


def _to_rgb(color: Any) -> tuple[int, int, int] | None:
    if color is None:
        return None
    if isinstance(color, (int, float)):
        val = max(0, min(255, int(round(float(color) * 255))))
        return (val, val, val)
    if isinstance(color, (list, tuple)):
        if len(color) == 1:
            val = max(0, min(255, int(round(float(color[0]) * 255))))
            return (val, val, val)
        if len(color) == 3:
            return tuple(max(0, min(255, int(round(float(c) * 255)))) for c in color)
        if len(color) == 4:
            c, m, y, k = [float(v) for v in color]
            r = int(round(255 * (1 - c) * (1 - k)))
            g = int(round(255 * (1 - m) * (1 - k)))
            b = int(round(255 * (1 - y) * (1 - k)))
            return (max(0, min(255, r)), max(0, min(255, g)), max(0, min(255, b)))
    return None


def _group_rich_lines(words: list[dict], page_width: float) -> list[dict]:
    """Group pdfplumber words (with style attrs) into visual lines with geometry."""
    lines_raw: list[list[dict]] = []
    for word in sorted(words, key=lambda item: (round(float(item["top"]), 1), float(item["x0"]))):
        tolerance = max(2.0, (float(word["bottom"]) - float(word["top"])) * 0.28)
        if lines_raw and abs(float(word["top"]) - float(lines_raw[-1][0]["top"])) <= tolerance:
            lines_raw[-1].append(word)
        else:
            lines_raw.append([word])

    if not lines_raw:
        return []

    left_candidates = [min(float(w["x0"]) for w in line) for line in lines_raw]
    right_candidates = [max(float(w["x1"]) for w in line) for line in lines_raw]
    left_edge = min(left_candidates)
    right_edge = max(right_candidates)
    content_width = max(1.0, right_edge - left_edge)

    rich_lines: list[dict] = []
    for line in lines_raw:
        ordered = sorted(line, key=lambda item: float(item["x0"]))
        x0 = float(ordered[0]["x0"])
        x1 = float(ordered[-1]["x1"])
        top = min(float(w["top"]) for w in ordered)
        bottom = max(float(w["bottom"]) for w in ordered)
        sizes = [float(w.get("size") or (float(w["bottom"]) - float(w["top"]))) for w in ordered]
        dom_size = max(6.0, min(72.0, float(median(sizes))))

        runs: list[dict] = []
        full_text = ""
        prev_word = None
        for w in ordered:
            text = str(w.get("text", ""))
            if not text:
                continue
            prefix = ""
            if prev_word is not None:
                gap = float(w["x0"]) - float(prev_word["x1"])
                if not (_cjk(full_text[-1]) and _cjk(text[0]) and gap < 6):
                    prefix = " "
            full_text += prefix + text
            family, bold, italic = _map_pdf_font(w.get("fontname", ""))
            size = max(6.0, min(72.0, float(w.get("size") or dom_size)))
            rgb = _to_rgb(w.get("non_stroking_color"))
            style_key = (family, round(size, 1), bold, italic, rgb)
            if runs and runs[-1]["key"] == style_key:
                runs[-1]["text"] += prefix + text
            else:
                runs.append({
                    "key": style_key, "text": prefix + text,
                    "font": family, "size": size, "bold": bold, "italic": italic, "rgb": rgb,
                })
            prev_word = w

        center_x = (x0 + x1) / 2.0
        line_w = x1 - x0
        if abs(center_x - page_width / 2.0) <= 14.0 and line_w < content_width * 0.82:
            alignment = "center"
        elif (right_edge - x1) <= 14.0 and (x0 - left_edge) > content_width * 0.35:
            alignment = "right"
        else:
            alignment = "left"

        indent_pt = 0.0
        if alignment == "left":
            delta = x0 - left_edge
            if dom_size * 0.8 <= delta <= dom_size * 3.8:
                indent_pt = delta

        rich_lines.append({
            "top": top, "bottom": bottom, "x0": x0, "x1": x1,
            "size": dom_size, "alignment": alignment, "indent_pt": indent_pt,
            "text": full_text.strip(), "runs": runs,
            "left_edge": left_edge, "right_edge": right_edge,
        })
    return rich_lines


def _is_structural_break(text: str) -> bool:
    stripped = text.strip()
    if not stripped:
        return True
    if any(pat.match(stripped) for pat in _OFFICIAL_BREAK_PATTERNS):
        return True
    if stripped.endswith("：") and len(stripped) <= 32:
        return True
    return False


def _merge_lines_to_paragraphs(rich_lines: list[dict], *, official_mode: bool = False) -> list[dict]:
    """Merge wrapped PDF lines that belong to the same logical paragraph."""
    paragraphs: list[dict] = []
    for line in rich_lines:
        if not paragraphs:
            paragraphs.append({**line, "runs": list(line["runs"]), "space_before": 0.0})
            continue
        prev = paragraphs[-1]
        vgap = line["top"] - prev["bottom"]
        same_align = prev["alignment"] == "left" and line["alignment"] == "left"
        similar_size = abs(prev["size"] - line["size"]) <= 1.5
        prev_near_right = (prev["right_edge"] - prev["x1"]) <= max(prev["size"] * 2.5, 28.0)
        curr_not_indented = (line["x0"] - line["left_edge"]) <= max(line["size"] * 0.9, 10.0)
        prev_open_sentence = not prev["text"] or prev["text"][-1] not in _SENTENCE_END
        should_merge = (
            same_align
            and similar_size
            and -4.0 <= vgap <= prev["size"] * 0.9
            and prev_near_right
            and curr_not_indented
            and not _is_structural_break(line["text"])
            and (not official_mode or prev_open_sentence or not _is_structural_break(prev["text"]))
        )
        if should_merge:
            sep = "" if (prev["text"] and line["text"] and _cjk(prev["text"][-1]) and _cjk(line["text"][0])) else " "
            prev["text"] += sep + line["text"]
            prev["bottom"] = line["bottom"]
            prev["x1"] = line["x1"]
            if sep and line["runs"]:
                first_run = dict(line["runs"][0])
                first_run["text"] = sep + first_run["text"]
                merged_runs = [first_run, *line["runs"][1:]]
            else:
                merged_runs = line["runs"]
            for run in merged_runs:
                if prev["runs"] and prev["runs"][-1]["key"] == run["key"]:
                    prev["runs"][-1]["text"] += run["text"]
                else:
                    prev["runs"].append(dict(run))
        else:
            space_before = max(0.0, min(24.0, vgap)) if vgap > prev["size"] * 0.4 else 0.0
            paragraphs.append({**line, "runs": list(line["runs"]), "space_before": space_before})
    return paragraphs


def extract_layout_events(words: list[dict], page_width: float, *, official_mode: bool = False) -> list[tuple[float, float, str, Any]]:
    """Return reading-order paragraph events carrying rich style & geometry."""
    rich_lines = _group_rich_lines(words, page_width)
    paragraphs = _merge_lines_to_paragraphs(rich_lines, official_mode=official_mode)
    return [(p["top"], p["x0"], "rich_text", p) for p in paragraphs]


def add_rich_paragraph(document, para_data: dict) -> None:
    """Write a layout-preserving editable paragraph into a python-docx Document."""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    paragraph = document.add_paragraph()
    align_map = {
        "center": WD_ALIGN_PARAGRAPH.CENTER,
        "right": WD_ALIGN_PARAGRAPH.RIGHT,
        "left": WD_ALIGN_PARAGRAPH.LEFT,
    }
    paragraph.alignment = align_map.get(para_data["alignment"], WD_ALIGN_PARAGRAPH.LEFT)
    pf = paragraph.paragraph_format
    pf.space_before = Pt(para_data.get("space_before", 0.0))
    pf.space_after = Pt(2)
    if para_data.get("indent_pt", 0.0) > 0:
        pf.first_line_indent = Pt(para_data["indent_pt"])

    for item in para_data["runs"]:
        run = paragraph.add_run(item["text"])
        run.bold = bool(item["bold"])
        run.italic = bool(item["italic"])
        run.font.name = item["font"]
        run.font.size = Pt(item["size"])
        rpr = run._r.get_or_add_rPr()
        rfonts = rpr.find(qn("w:rFonts"))
        if rfonts is None:
            rfonts = OxmlElement("w:rFonts")
            rpr.insert(0, rfonts)
        rfonts.set(qn("w:eastAsia"), item["font"])
        rgb = item.get("rgb")
        if rgb and rgb != (0, 0, 0):
            run.font.color.rgb = RGBColor(*rgb)


def apply_official_layout_to_document(document, options: dict | None = None) -> dict:
    """Apply GB/T 9704 official document layout directly onto a converted Document."""
    from .official_ops import apply_official_format

    body_font = "仿宋_GB2312" if sys.platform == "win32" else default_document_font("仿宋")
    title_font = "方正小标宋简体" if sys.platform == "win32" else default_document_font("方正小标宋简体")
    h1_font = "黑体" if sys.platform == "win32" else default_document_font("黑体")
    h2_font = "楷体" if sys.platform == "win32" else default_document_font("楷体")

    official_opts = {
        "operation": "format",
        "preset": "general",
        "title_font": title_font,
        "title_size": 22.0,
        "body_font": body_font,
        "body_size": 16.0,
        "line_spacing": 28.0,
        "first_line_indent_chars": 2.0,
        "margin_top_cm": 3.7,
        "margin_bottom_cm": 3.5,
        "margin_left_cm": 2.8,
        "margin_right_cm": 2.6,
        "page_number": "odd_even",
        "remove_blank_paragraphs": True,
        "headings": [
            {"level": 1, "sequence": "一、", "font": h1_font, "size": 16.0, "keywords": ""},
            {"level": 2, "sequence": "（一）", "font": h2_font, "size": 16.0, "keywords": ""},
            {"level": 3, "sequence": "1.", "font": body_font, "size": 16.0, "keywords": ""},
            {"level": 4, "sequence": "（1）", "font": body_font, "size": 16.0, "keywords": ""},
        ],
    }
    if isinstance(options, dict) and isinstance(options.get("official"), dict):
        official_opts.update(options["official"])
    return apply_official_format(document, official_opts)
