"""Shared mode ordering and supported source formats."""
from .batch import SUPPORTED
from .catalog import EXTRA_ORDER, TOOLS

MODES = ["word", "web", "convert", "image"]
TITLES = ["Word / TXT 批量处理", "网页转 Word", "Word / PDF 互转", "图片批量裁剪"]
DESCRIPTIONS = [
    "统一格式、替换内容与规则脱敏，把重复操作一次做完。",
    "粘贴多个链接，或导入已保存的 HTML / MHTML，归档为图文 Word。",
    "文档转换在本机完成，按用途选择 PDF 的转出方式。",
    "按边距、比例或目标尺寸裁剪，批量生成新的图片。",
]
MODES += EXTRA_ORDER
TITLES += [TOOLS[mode]["title"] for mode in EXTRA_ORDER]
DESCRIPTIONS += [TOOLS[mode]["description"] for mode in EXTRA_ORDER]
SUPPORTED.update({mode: TOOLS[mode]["extensions"] for mode in EXTRA_ORDER})
