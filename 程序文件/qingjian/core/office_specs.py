"""Static office tool definitions shared by the catalog and processing modules."""

CONTENT_EXTENSIONS = {".docx", ".pdf", ".xlsx", ".xlsm", ".csv", ".tsv", ".txt", ".md", ".html", ".htm", ".xhtml"}


def _field(key, title, kind="text", default="", **extra):
    return dict(key=key, title=title, kind=kind, default=default, **extra)


DOCUMENT_REVIEW_SPECS = {
    "document_compare": dict(
        title="文档版本比对", nav="文档版本比对", group="材料核查",
        description="对照两份Word、电子PDF或文本，定位文字的新增、删除和修改。",
        note="队列第一份为旧版，第二份为新版。按段落、表格行或PDF页比较文字，输出HTML对照与Excel清单；不比较图片或排版，不识别扫描PDF。",
        extensions={".docx", ".pdf", ".txt", ".md"},
        fields=[_field("ignore_whitespace", "比较时忽略空白差异", "bool", True),
                _field("password", "PDF打开密码", "password", "")]),
    "material_consistency": dict(
        title="跨材料一致性核查", nav="跨材料一致性", group="材料核查",
        description="按指定关键词或正则提取字段，核对各份材料中的取值与预期。",
        note="每个字段在每份文件中都检查；所有命中保留来源。关键词方式读取同一行中关键词后的值，表格相邻单元格用制表符分隔。只执行明确规则，不判断语义；图片不识别。",
        extensions=set(CONTENT_EXTENSIONS),
        fields=[_field("rules", "核查字段（可添加多组）", "rules", [],
                       columns=[("name", "字段名"), ("pattern", "定位关键词或正则"), ("expected", "预期值（可留空）")]),
                _field("match_kind", "定位方式", "choice", "keyword", choices=[("关键词后取值", "keyword"), ("正则提取", "regex")]),
                _field("ignore_whitespace", "比较时忽略空白差异", "bool", True),
                _field("password", "PDF打开密码", "password", ""),
                _field("recursive", "包含子文件夹", "bool", True)]),
    "word_chapters": dict(
        title="Word章节合并与拆分", nav="Word章节整理", group="文档自动化",
        description="按标题级别拆分DOCX，或按文件队列合并成可编辑Word。",
        note="拆分依据Word标题样式或大纲级别，标题前内容另存为前言；合并按队列顺序。常规正文、表格、图片、超链接、基本样式及编号予以保留。复杂分节、页眉页脚、脚注、批注修订、域与交叉引用会明确拦截，请先整理副本。",
        extensions={".docx"},
        fields=[_field("action", "处理方式", "choice", "split", choices=[("按标题级别拆分", "split"), ("按队列顺序合并", "merge")]),
                _field("heading_level", "拆分标题级别", "int", 1, minimum=1, maximum=9, when=("action", ["split"])),
                _field("page_break", "合并时每份文档另起一页", "bool", True, when=("action", ["merge"])),
                _field("recursive", "包含子文件夹", "bool", False)]),
}


EXCEL_ADVANCED_SPECS = {
    "excel_audit": dict(title="数字勾稽与计算检查", nav="数字勾稽检查", group="表格处理", extensions={".xlsx"},
        description="按自定义规则检查行内合计、比例和指定单元格关系，定位数字与公式异常。",
        note="行内规则如 {合计} = {收入}+{补贴}；单元格规则如 [B8] = SUM([B2:B7])，左右分别填写。仅用已保存的公式缓存，不重算；空值、错误值和缺缓存单独报告。",
        fields=[_field("sheet", "工作表名称", placeholder="留空读取第一张可见页"),
                _field("header_row", "表头所在行", "int", 1, minimum=1, maximum=1000),
                _field("rules", "勾稽规则", "rules", [], columns=[("name", "规则名称"), ("left", "左侧算式"), ("right", "右侧算式")]),
                _field("numeric_tolerance", "数值允许误差", "float", 0.01, minimum=0, maximum=1e12, decimals=6),
                _field("recursive", "包含子文件夹", "bool", True)]),
    "excel_lookup": dict(title="多表匹配与字段回填", nav="多表匹配回填", group="表格处理", extensions={".xlsx", ".xlsm", ".csv", ".tsv"},
        description="按联合主键把参考表中的多个字段回填到目标表，保留冲突与未匹配清单。",
        note="队列第一份为目标表，第二份为参考表。重复键、空键不强行匹配；默认只填空值。结果为标准值表，不保留原样式、公式、图表或宏，原文件不改动。",
        fields=[_field("key_mappings", "主键对应关系", "rules", [], columns=[("target", "目标表列名"), ("source", "参考表列名")]),
                _field("fill_mappings", "回填字段对应关系", "rules", [], columns=[("target", "目标列名（可新增）"), ("source", "参考表列名")]),
                _field("sheet_target", "目标工作表"), _field("sheet_reference", "参考工作表"),
                _field("header_row", "表头所在行", "int", 1, minimum=1, maximum=1000),
                _field("trim_keys", "主键忽略首尾空白", "bool", True),
                _field("overwrite", "允许覆盖冲突原值（仍记录原值）", "bool", False)]),
    "excel_print": dict(title="表格打印排版与PDF", nav="表格打印排版", group="表格处理", extensions={".xlsx"},
        description="批量生成设置纸张、方向、重复表头和页边距的打印副本，可同时导出PDF。",
        note="仅处理XLSX，保留原件和公式缓存。PDF使用已保存的静态值，不运行宏或更新外链；缺公式缓存、含活动连接或不兼容结构时明确提示。",
        fields=[_field("sheet", "工作表名称", placeholder="留空调整所有可见工作表"),
                _field("paper", "纸张", "choice", "A4", choices=[("A4", "A4"), ("A3", "A3"), ("Letter", "LETTER")]),
                _field("orientation", "方向", "choice", "portrait", choices=[("纵向", "portrait"), ("横向", "landscape")]),
                _field("fit_width", "缩放为一页宽（高度不限）", "bool", True),
                _field("repeat_rows", "每页重复表头行", "text", "1:1", placeholder="例如 1:2；留空取消"),
                _field("print_area", "打印区域", "text", "", placeholder="例如 A1:H60；留空保留原设置"),
                _field("margin_cm", "四边页边距（厘米）", "float", 1.5, minimum=0, maximum=5, decimals=2),
                _field("output_pdf", "同时生成PDF", "bool", False),
                _field("recursive", "包含子文件夹", "bool", True)]),
}


OFFICE_PREPARE_SPECS = {
    "submission_preflight": dict(title="报送前隐藏信息检查", nav="报送前检查", group="材料核查",
        extensions={".docx", ".xlsx", ".xlsm", ".pptx"},
        description="检查批注、修订、身份属性、隐藏内容、外链和嵌入对象，按选项生成清理副本。",
        note="原件始终保留。隐藏业务内容、外链、宏及自定义属性只报告，不自动删除；不执行宏或访问外链。数字签名文件只检查。复杂结构修订不支持自动接受/拒绝时会跳过该文件。",
        fields=[_field("action", "处理方式", "choice", "inspect", choices=[("只检查并输出清单", "inspect"), ("检查并生成清理副本", "clean")]),
                _field("clear_properties", "清除作者、最后修改人、公司等身份属性", "bool", False, when=("action", ["clean"])),
                _field("remove_comments", "移除批注（含表格备注/线程批注）", "bool", False, when=("action", ["clean"])),
                _field("revision_action", "Word已有修订", "choice", "keep", choices=[("保留修订", "keep"), ("接受已有修订", "accept"), ("拒绝已有修订", "reject")], when=("action", ["clean"])),
                _field("remove_ppt_notes", "清空PPT演讲者备注文字", "bool", False, when=("action", ["clean"])),
                _field("recursive", "包含子文件夹", "bool", True)]),
    "ppt_prepare": dict(title="PPT批量整理与检查", nav="PPT整理检查", group="文档自动化", extensions={".pptx"},
        description="检查字体、显式字号、隐藏页、备注和页面比例，按需统一文本字体、字号并添加页码。",
        note="仅处理普通文本框和表格文字；母版、布局、图表、SmartArt和嵌入对象保留。未指定字体/字号时保持原值；字体是否安装、替换后是否溢出需在PowerPoint中复核。隐藏页保留且参与连续编号。数字签名文件只检查。",
        fields=[_field("action", "处理方式", "choice", "inspect", choices=[("只检查", "inspect"), ("检查并生成整理副本", "prepare")]),
                _field("font_name", "统一字体", "text", "", placeholder="留空保持，例如：微软雅黑", when=("action", ["prepare"])),
                _field("font_size", "统一字号（磅，0表示保持）", "float", 0, minimum=0, maximum=400, decimals=1, when=("action", ["prepare"])),
                _field("min_font_size", "字号检查下限（磅）", "float", 12, minimum=1, maximum=400, decimals=1),
                _field("max_font_size", "字号检查上限（磅）", "float", 40, minimum=1, maximum=400, decimals=1),
                _field("add_page_numbers", "添加或更新青简页码", "bool", False, when=("action", ["prepare"])),
                _field("page_number_start", "起始页码", "int", 1, minimum=0, maximum=1000000, when=("action", ["prepare"])),
                _field("recursive", "包含子文件夹", "bool", True)]),
}


PDF_OFFICE_SPECS = {
    "pdf_finish": dict(title="PDF压缩与标记", nav="PDF压缩与标记", group="文档与图片", extensions={".pdf"},
        description="压缩重复内容、旋转页面，批量添加页码、水印和书签。",
        note="原件保留；压缩不删除图片、不降低清晰度，体积不保证减小。页码和水印为叠加标记，不用于脱敏。含数字签名的PDF不生成修改副本；加密PDF需正确密码，输出副本不加密。",
        fields=[_field("compress", "无损压缩", "bool", True),
                _field("rotation", "顺时针旋转", "choice", 0, choices=[("不旋转", 0), ("90°", 90), ("180°", 180), ("270°", 270)]),
                _field("pages", "旋转页码", default="", placeholder="留空全部；例如 1-3,5"),
                _field("add_page_numbers", "添加页脚页码", "bool", False),
                _field("page_number_start", "页码起始值", "int", 1, minimum=1, maximum=1000000),
                _field("watermark", "水印文字", default="", placeholder="留空不加，例如：内部资料"),
                _field("watermark_opacity", "水印不透明度", "float", 0.15, minimum=0.01, maximum=1, decimals=2),
                _field("bookmarks", "新增书签", "rules", [], columns=[("title", "书签名称"), ("page", "PDF实际页序号")]),
                _field("password", "PDF打开密码", "password", ""), _field("recursive", "包含子文件夹", "bool", True)]),
    "submission_bind": dict(title="报送材料装订", nav="报送材料装订", group="文档自动化",
        extensions={".pdf", ".docx", ".xlsx", ".pptx", ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"},
        description="按文件队列汇编材料，生成封面、目录、书签、连续页码和来源清单。",
        note="文件清单的上下顺序决定装订顺序；Office先由本地引擎转PDF。正文保留原纸型，图片按A4适配，多页TIFF逐页加入；不识别图片文字。任一材料失败时不发布缺页汇编。双面装订可补空白页，目录页码按整册实际页序计算。",
        fields=[_field("book_title", "材料册标题", default="报送材料汇编"),
                _field("subtitle", "副标题或报送单位", default=""),
                _field("cover", "生成封面", "bool", True), _field("contents", "生成目录", "bool", True),
                _field("add_page_numbers", "添加连续页码", "bool", True),
                _field("duplex_blank", "双面装订：每份材料从正面开始", "bool", False),
                _field("password", "PDF打开密码", "password", ""), _field("recursive", "包含子文件夹", "bool", False)]),
}


TOOL_SPECS = {}
MODULE_MAP = {}
for module_name, specs in (
    ("document_review", DOCUMENT_REVIEW_SPECS),
    ("excel_advanced", EXCEL_ADVANCED_SPECS),
    ("office_prepare", OFFICE_PREPARE_SPECS),
    ("pdf_office", PDF_OFFICE_SPECS),
):
    for mode, spec in specs.items():
        if mode in TOOL_SPECS:
            raise RuntimeError("工具名称重复：" + mode)
        TOOL_SPECS[mode] = spec
        MODULE_MAP[mode] = module_name
