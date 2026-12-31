"""Panels and related actions for the toolbox window."""
from __future__ import annotations

import copy
import json
import math
from pathlib import Path

from PySide6.QtCore import Qt, QStandardPaths
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractSpinBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QHBoxLayout,
    QHeaderView, QInputDialog, QLabel, QLineEdit, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
    QScrollArea, QSizePolicy, QStackedWidget, QTabWidget, QTableWidget, QTableWidgetItem,
    QVBoxLayout, QWidget,
)
from shiboken6 import isValid

from .app_widgets import (
    ElidedLabel, FileTable, SettingsStack, SourceBar, StatusLabel, button, card, checkbox, label,
    spin,
)
from .batch import SUPPORTED, is_url, validate_options
from .catalog import EXTRA_ORDER
from .forms import OptionPanel, WorkflowPanel
from .official_panel import OfficialPanel
from .tools import scrub_secrets
from .redaction_editor import SensitiveRuleEditor
from .redaction_memory import MAX_RULES, normalize_rules
from .platform_support import default_document_font, document_font_choices
from .app_modes import MODES


class PanelsControllerMixin:
    def _build_workspace(self, main_layout):
        # Windows can clamp a large window to the available screen at high DPI.
        # Keep the action bar fixed and let the workspace scroll at small sizes.
        self.workspace_scroll = QScrollArea()
        self.workspace_scroll.setWidgetResizable(True)
        self.workspace_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        workspace = QWidget()
        workspace.setObjectName("workspace")
        right = QVBoxLayout(workspace)
        right.setContentsMargins(0, 0, 6, 0)
        right.setSpacing(18)
        self.workspace_scroll.setWidget(workspace)
        main_layout.addWidget(self.workspace_scroll, 1)
        top = QHBoxLayout()
        top.setContentsMargins(2, 0, 2, 3)
        heading = QVBoxLayout()
        heading.setSpacing(7)
        self.title = label("", "pageTitle")
        self.title.setMinimumWidth(0)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.subtitle = label("", "subTitle", True)
        heading.addWidget(self.title)
        heading.addWidget(self.subtitle)
        top.addLayout(heading, 1)
        self.local_badge = label("●  本地处理", "badge")
        top.addWidget(self.local_badge, 0, Qt.AlignmentFlag.AlignTop)
        right.addLayout(top)

        self.source_bar = SourceBar()
        self.source_bar.paths_dropped.connect(self.accept_sources)
        input_layout = QVBoxLayout(self.source_bar)
        input_layout.setContentsMargins(18, 15, 18, 15)
        input_layout.setSpacing(14)
        file_top = QHBoxLayout()
        self.file_top = file_top
        self.source_layout = input_layout
        file_top.setSpacing(8)
        source_mark = label("＋", "sourceMark")
        self.source_mark = source_mark
        source_mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        source_mark.setFixedSize(40, 40)
        file_top.addWidget(source_mark)
        file_top.addSpacing(3)
        source_text = QVBoxLayout()
        source_text.setSpacing(4)
        source_heading = QHBoxLayout()
        source_heading.setSpacing(8)
        source_heading.addWidget(label("处理文件", "sourceTitle"))
        self.count_label = label("未选择", "countBadge")
        source_heading.addWidget(self.count_label)
        source_heading.addStretch()
        source_text.addLayout(source_heading)
        self.source_summary = ElidedLabel()
        self.source_summary.setObjectName("sourceSummary")
        source_text.addWidget(self.source_summary)
        file_top.addLayout(source_text, 1)
        file_top.addSpacing(10)
        self.add_files_button = button("添加文件", self.add_files, "sourceAdd")
        self.add_folder_button = button("文件夹", self.add_folder, "quiet")
        self.add_url_button = button("添加链接", self.add_urls, "sourceAdd")
        self.manage_button = button("文件清单", name="quiet")
        self.manage_button.setCheckable(True)
        self.manage_button.toggled.connect(self.toggle_queue)
        for control in [self.add_url_button, self.add_files_button, self.add_folder_button, self.manage_button]:
            file_top.addWidget(control)
        input_layout.addLayout(file_top)
        self.queue_panel = QWidget()
        queue_layout = QVBoxLayout(self.queue_panel)
        queue_layout.setContentsMargins(0, 0, 0, 0)
        queue_layout.setSpacing(10)
        self.table = FileTable()
        self.table.setMinimumWidth(0)
        self.table.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.table.paths_dropped.connect(self.accept_sources)
        queue_layout.addWidget(self.table)
        queue_actions = QHBoxLayout()
        self.up_button = button("↑ 上移", lambda: self.move_selected(-1), "quiet")
        self.down_button = button("↓ 下移", lambda: self.move_selected(1), "quiet")
        self.clear_button = button("移除所选", self.remove_selected, "quiet")
        for control in (self.up_button, self.down_button, self.clear_button):
            queue_actions.addWidget(control)
        queue_actions.addStretch()
        self.empty_hint = label("按清单顺序处理", "muted")
        queue_layout.addWidget(self.empty_hint)
        queue_layout.addLayout(queue_actions)
        input_layout.addWidget(self.queue_panel)
        self.queue_panel.hide()
        right.addWidget(self.source_bar)

        settings_card, settings_layout = card()
        self.settings_card = settings_card
        settings_top = QHBoxLayout()
        self.settings_top = settings_top
        self.settings_title = label("处理设置", "cardTitle")
        settings_top.addWidget(self.settings_title)
        settings_top.addStretch()
        self.columns_button = button("查看列名", self.show_columns, "quiet")
        self.undo_button = button("撤销原地改名", self.undo_rename, "quiet")
        self.export_button = button("导出规则", self.export_rules, "quiet")
        self.import_button = button("导入规则", self.import_rules, "quiet")
        self.guide_button = button("使用说明 / 示例", self.show_tool_guide, "quiet")
        self.preset_button = button("保存方案", self.save_current_preset, "quiet")
        self.preset_button.setToolTip("保存当前设置到常用方案；不保存密码和文件队列")
        settings_top.addWidget(self.guide_button)
        settings_top.addWidget(self.columns_button)
        settings_top.addWidget(self.undo_button)
        settings_top.addWidget(self.import_button)
        settings_top.addWidget(self.export_button)
        settings_top.addWidget(self.preset_button)
        self.settings_more = button("更多", name="quiet")
        self.settings_more_menu = QMenu(self.settings_more)
        self.settings_more.setMenu(self.settings_more_menu)
        settings_top.addWidget(self.settings_more)
        self.settings_more.hide()
        settings_layout.addLayout(settings_top)
        self.settings = SettingsStack()
        self._mode_panels = {}
        self._building_panels = set()
        for _ in MODES:
            self.settings.addWidget(QWidget())
        self.settings_scroll = QScrollArea()
        self.settings_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.settings_scroll.setWidgetResizable(True)
        self.settings_scroll.setMinimumWidth(0)
        self.settings_scroll.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.settings_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.settings_scroll.setWidget(self.settings)
        settings_layout.addWidget(self.settings_scroll)
        right.addWidget(settings_card)
        right.addStretch(1)

        action_bar = QFrame()
        action_bar.setObjectName("actionBar")
        action_layout = QVBoxLayout(action_bar)
        self.action_layout = action_layout
        action_layout.setContentsMargins(18, 13, 18, 14)
        action_layout.setSpacing(10)
        output_row = QHBoxLayout()
        output_row.setSpacing(10)
        output_row.addWidget(label("保存位置", "muted"))
        docs = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DocumentsLocation)
        self.output_edit = QLineEdit(str(Path(docs or str(Path.home())) / "青简处理结果"))
        self.output_edit.setObjectName("outputPath")
        self.output_edit.setReadOnly(True)
        self.output_edit.setMinimumWidth(0)
        self.choose_output_button = button("更改", self.choose_output, "quiet")
        output_row.addWidget(self.output_edit, 1)
        output_row.addWidget(self.choose_output_button)
        self.output_row_widget = QWidget()
        self.output_row_widget.setLayout(output_row)
        output_row.setContentsMargins(0, 0, 0, 0)
        action_layout.addWidget(self.output_row_widget)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setTextVisible(False)
        self.progress.setFixedHeight(3)
        action_layout.addWidget(self.progress)
        bottom = QHBoxLayout()
        self.action_bottom = bottom
        self.status = StatusLabel()
        self.status.setObjectName("muted")
        self.status.setWordWrap(True)
        self.status.setText("就绪 · 每次处理自动创建独立结果文件夹")
        self.status.setMinimumWidth(0)
        self.status.setMaximumHeight(42)
        self.status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        bottom.addWidget(self.status, 1)
        self.result_button = button("查看结果", self.show_results)
        self.result_button.setEnabled(False)
        self.stop_button = button("停止任务", self.stop_task, "danger")
        self.stop_button.hide()
        self.start_button = button("开始处理  →", self.start_task, "primary")
        for control in [self.result_button, self.stop_button, self.start_button]:
            bottom.addWidget(control)
        action_layout.addLayout(bottom)
        main_layout.addWidget(action_bar)

    def ensure_mode_panel(self, mode: str) -> QWidget:
        if mode in self._mode_panels:
            return self._mode_panels[mode]
        if mode in self._building_panels:
            raise RuntimeError(f"工具面板重复初始化：{mode}")
        index = MODES.index(mode)
        self._building_panels.add(mode)
        try:
            if mode in EXTRA_ORDER:
                panel = WorkflowPanel() if mode == "workflow" else OptionPanel(mode)
                panel.changed.connect(self.fit_settings)
            else:
                panel = getattr(self, f"build_{mode}")()
            for control in panel.findChildren(QAbstractSpinBox):
                control.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.PlusMinus)
            if mode == "word":
                self.word_scene_options["word"] = copy.deepcopy(self.get_options("word"))
                self.restore_redaction_memory()

            # Direct attribute access may build a page while another tool is active.
            current = self.settings.currentIndex()
            placeholder = self.settings.widget(index)
            self.settings.removeWidget(placeholder)
            placeholder.deleteLater()
            self.settings.insertWidget(index, panel)
            self.settings.setCurrentIndex(current)
            self._mode_panels[mode] = panel
            if mode in EXTRA_ORDER:
                self.extra_panels[mode] = panel
            return panel
        finally:
            self._building_panels.remove(mode)

    def _update_settings_actions(self):
        compact = bool(self._layout_compact)
        available = {
            self.guide_button: self.mode in self._resolve("GUIDES"),
            self.columns_button: self.mode in {"excel_merge", "excel_compare", "excel_clean", "template_fill", "check_materials", "excel_audit", "excel_lookup", "excel_print"},
            self.undo_button: self.mode == "file_organize",
            self.import_button: self.mode == "word" or self.mode in EXTRA_ORDER,
            self.export_button: self.mode == "word" or self.mode in EXTRA_ORDER,
            self.preset_button: True,
        }
        self.settings_more_menu.clear()
        for control, enabled in available.items():
            is_guide = control is self.guide_button
            control.setVisible(enabled and (not compact or is_guide))
            if enabled and not (compact and is_guide):
                action = self.settings_more_menu.addAction(control.text(), control.click)
                action.setEnabled(control.isEnabled())
        self.guide_button.setText("说明示例" if compact else "使用说明 / 示例")
        self.settings_more.setVisible(compact)
        self.settings_more.setEnabled(not self._busy)

    def build_word(self) -> QWidget:
        tabs = QTabWidget()
        format_page = QWidget()
        form = QFormLayout(format_page)
        form.setContentsMargins(3, 12, 3, 4)
        form.setHorizontalSpacing(25)
        self.f_enabled = checkbox("统一正文格式", True)
        self.f_headings = checkbox("保留标题样式及字号", True)
        row = QHBoxLayout()
        row.setSpacing(24)
        row.addWidget(self.f_enabled)
        row.addWidget(self.f_headings)
        row.addStretch()
        form.addRow(row)
        self.f_font = QComboBox()
        self.f_font.setEditable(True)
        self.f_font.addItems(document_font_choices(["宋体", "仿宋", "微软雅黑", "黑体", "楷体", "Arial"]))
        self.f_size = spin(12, 5, 72, " 磅")
        font_row = QHBoxLayout()
        font_row.setSpacing(14)
        font_row.addWidget(self.f_font, 2)
        font_row.addWidget(label("字号"))
        font_row.addWidget(self.f_size, 1)
        form.addRow("正文字体", font_row)
        self.f_line = spin(1.5, 0.8, 4, " 倍")
        self.f_margin = spin(2.54, 0.3, 8, " cm", 2)
        layout_row = QHBoxLayout()
        layout_row.setSpacing(14)
        layout_row.addWidget(self.f_line)
        layout_row.addWidget(label("四边页边距"))
        layout_row.addWidget(self.f_margin)
        form.addRow("行距", layout_row)
        form.addRow(label("Word可统一正文、表格和页眉页脚。TXT用于替换、脱敏及空行清理。", "muted", True))
        tabs.addTab(format_page, "通用格式")
        self.official_panel = OfficialPanel()
        self.official_panel.changed.connect(self.official_changed)
        self.official_panel.layout_changed.connect(self._queue_fit_settings)
        self.official_panel.preflight_requested.connect(self.preflight_official)
        self.official_panel.template_requested.connect(self.generate_official_template)
        tabs.addTab(self.official_panel, "公文排版")
        self.word_tabs = tabs

        mask_page = QWidget()
        mask = QVBoxLayout(mask_page)
        mask.setContentsMargins(3, 12, 3, 3)
        row = QHBoxLayout()
        row.addWidget(label("批量粘贴的默认替换文字", "muted"))
        self.m_custom_replacement = QLineEdit("[内容已隐去]")
        self.m_custom_replacement.setMinimumWidth(0)
        row.addWidget(self.m_custom_replacement, 1)
        mask.addLayout(row)
        self.m_custom = SensitiveRuleEditor(default_replacement=self.m_custom_replacement.text)
        self.m_custom_replacement.textChanged.connect(self.m_custom.refresh_default_replacement)
        self.m_custom.changed.connect(self._queue_fit_settings)
        mask.addWidget(self.m_custom)
        self.redaction_remember_button = button("记住当前规则", self.remember_redaction_rules, "sourceAdd")
        self.redaction_library_button = button("规则记忆库", self.open_redaction_library)
        for control in (self.redaction_remember_button, self.redaction_library_button):
            control.setStyleSheet("QPushButton { padding: 5px 8px; }")
            self.m_custom.tools_layout.addWidget(control)
        self.redaction_memory_summary = label("", "muted", True)
        mask.addWidget(self.redaction_memory_summary)
        self.refresh_redaction_memory()
        mask.addWidget(label("常见号码（可选）", "muted"))
        self.m_phone = checkbox("手机号")
        self.m_id = checkbox("身份证号")
        self.m_email = checkbox("邮箱")
        self.mask_replacements = {}
        for key, control, default in (("mask_phone_replacement", self.m_phone, "[手机号已隐去]"),
                                       ("mask_id_replacement", self.m_id, "[证件号码已隐去]"),
                                       ("mask_email_replacement", self.m_email, "[邮箱已隐去]")):
            row = QHBoxLayout()
            control.setMinimumWidth(100)
            row.addWidget(control)
            row.addWidget(label("替换为"))
            edit = QLineEdit(default)
            edit.setPlaceholderText("自定义替换文字；留空即删除")
            self.mask_replacements[key] = edit
            row.addWidget(edit, 1)
            mask.addLayout(row)
        mask.addWidget(label("规则脱敏只覆盖可识别文字。图片、附件、链接地址需人工复核；存在未覆盖的修订等内容时会拦截。", "notice", True))
        tabs.addTab(mask_page, "脱敏")

        replace_page = QWidget()
        replace = QVBoxLayout(replace_page)
        replace.setContentsMargins(3, 10, 3, 3)
        self.rules_table = QTableWidget(0, 3)
        self.rules_table.setHorizontalHeaderLabels(["查找内容", "替换为（留空即删除）", "匹配方式"])
        self.rules_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.rules_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.rules_table.setColumnWidth(2, 100)
        self.rules_table.verticalHeader().hide()
        self.rules_table.verticalHeader().setDefaultSectionSize(32)
        replace.addWidget(self.rules_table)
        rule_row = QHBoxLayout()
        rule_row.addWidget(button("＋ 添加规则", self.add_rule))
        rule_row.addWidget(button("删除所选规则", self.remove_rule))
        rule_row.addStretch()
        rule_row.addWidget(label("从上到下依次执行", "muted"))
        replace.addLayout(rule_row)
        tabs.addTab(replace_page, "查找替换")

        clean_page = QWidget()
        clean = QVBoxLayout(clean_page)
        clean.setContentsMargins(3, 10, 3, 3)
        self.c_blank = checkbox("删除空白段落")
        self.c_metadata = checkbox("清除作者、公司等文档属性")
        self.c_comments = checkbox("删除批注")
        clean_row = QHBoxLayout()
        for control in [self.c_blank, self.c_metadata, self.c_comments]:
            clean_row.addWidget(control)
        clean.addLayout(clean_row)
        self.c_delete = QPlainTextEdit()
        self.c_delete.setPlaceholderText("删除包含指定文字的整段内容，每行一条。请仔细检查；表格中只删除相应段落。")
        clean.addWidget(self.c_delete)
        tabs.addTab(clean_page, "内容清理")
        tabs.currentChanged.connect(lambda _: self.fit_settings())
        return tabs

    def official_changed(self):
        enabled = self.official_panel.enabled.isChecked()
        for control in (self.f_enabled, self.f_font, self.f_size, self.f_line, self.f_margin, self.f_headings):
            control.setEnabled(not enabled)
        if hasattr(self, "status") and self.mode == "word":
            checking = enabled and self.official_panel.operation.currentData() == "check"
            self.start_button.setText("开始检查  →" if checking else "开始处理  →")
            self.status.setText("仅检查 · 不执行格式、脱敏或替换" if checking else "公文排版已启用 · 使用公文页的版式设置" if enabled else "就绪 · 使用通用 Word 处理设置")

    def preflight_official(self):
        if self.worker or self._busy:
            return
        self.start_task(check_official=True)

    def generate_official_template(self):
        if self.worker or self._busy:
            return
        try:
            options = self.official_panel.options()
        except Exception as exc:
            QMessageBox.warning(self, "请检查公文设置", str(exc))
            return
        dialog = QDialog(self)
        dialog.setWindowTitle("生成公文样板")
        dialog.setMinimumWidth(490)
        layout = QVBoxLayout(dialog)
        form = QFormLayout()
        title = QLineEdit()
        title.setPlaceholderText("例如：关于做好有关工作的通知")
        issuer = QLineEdit(options.get("company_name", ""))
        issued = QLineEdit()
        issued.setPlaceholderText("填写实际签发或会议通过日期；留空保留占位")
        form.addRow("公文种类", QLabel(options["doc_type"]))
        form.addRow("标题", title)
        form.addRow("发文单位署名", issuer)
        form.addRow("成文日期", issued)
        layout.addLayout(form)
        layout.addWidget(label("保存到下方选择的结果位置，按标题命名。样板正文为示例，请自行替换。", "muted", True))
        actions = QHBoxLayout()
        actions.addStretch()
        actions.addWidget(button("取消", dialog.reject))
        generate = button("生成样板", name="primary")
        def accept():
            if not title.text().strip():
                QMessageBox.information(dialog, "请填写标题", "输入公文标题后即可生成样板。")
                return
            dialog.accept()
        generate.clicked.connect(accept)
        actions.addWidget(generate)
        layout.addLayout(actions)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            from .core.common import safe_name
            from .core.official_reports import save_official_template
            folder = self._resolve("new_run_directory")(Path(self.output_edit.text()))
            target = folder / (safe_name(title.text(), limit=160) + ".docx")
            save_official_template(target, options, title.text(), issuer.text(), issued.text(), options["doc_type"])
            self.last_result = {"folder": str(folder), "records": [{"状态": "成功", "输入": "生成公文样板", "输出": str(target)}],
                                "total": 1, "cancelled": False, "fatal": "", "report_error": ""}
            self.last_context = None
            self.profile_store.record_task("word", "生成公文样板", self.last_result, "official")
            self.refresh_workbench()
            self.result_button.setEnabled(True)
            self.progress.setValue(100)
            self.status.setText(f"公文样板已生成 · {target.name}")
        except Exception as exc:
            QMessageBox.warning(self, "样板生成失败", str(exc))

    def build_web(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(3, 8, 3, 4)
        layout.addWidget(label("上方“添加链接”支持每行一个网址，也可添加本地 HTML / MHTML 文件。", "muted", True))
        self.w_images = checkbox("保留网页中的图片", True)
        layout.addWidget(self.w_images)
        layout.addWidget(label("支持文章标题、正文、图片、基础列表与表格。在线链接需要联网读取；本地 HTML / MHTML 可离线转换。", "notice", True))
        layout.addWidget(label("登录、验证码或依赖脚本加载的页面可能无法直接提取；可先在浏览器中另存为 HTML。", "muted", True))
        layout.addStretch()
        return page

    def build_convert(self) -> QWidget:
        page = QWidget()
        layout = QFormLayout(page)
        layout.setContentsMargins(3, 10, 3, 4)
        self.p_mode = QComboBox()
        self.p_mode.addItems([
            "可编辑文本 · 重新排版",
            "保留原格式 · 可编辑还原",
            "直接转为公文布局 · GB/T 9704",
            "保留页面外观 · 整页图片",
        ])
        layout.addRow("PDF → Word", self.p_mode)
        self.p_ocr = checkbox("扫描页启用可选离线 OCR（可编辑/原格式/公文模式有效）", False)
        layout.addRow(self.p_ocr)
        self.p_password = QLineEdit()
        self.p_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.p_password.setPlaceholderText("仅加密 PDF 需要；不保存密码")
        layout.addRow("PDF 密码", self.p_password)
        self.engine_label = label("", "muted", True)
        layout.addRow(self.engine_label)
        layout.addRow(label("Word 自动转为 PDF，PDF 自动转为 DOCX，可混合加入队列。支持原格式可编辑还原与一键转为标准公文布局；扫描页可按需开启离线 OCR。", "notice", True))
        return page

    def build_image(self) -> QWidget:
        page = QWidget()
        layout = QFormLayout(page)
        layout.setContentsMargins(3, 10, 3, 4)
        self.i_mode = QComboBox()
        self.i_mode.addItems(["按四边百分比裁剪", "按指定比例裁剪", "按目标尺寸裁剪"])
        layout.addRow("裁剪方式", self.i_mode)
        self.image_stack = QStackedWidget()
        self.image_stack.setFixedHeight(48)
        edge = QWidget()
        edge_layout = QHBoxLayout(edge)
        edge_layout.setContentsMargins(0, 0, 0, 0)
        self.i_margins = {}
        for key, title in [("left", "左"), ("top", "上"), ("right", "右"), ("bottom", "下")]:
            edge_label = label(title)
            edge_label.setFixedWidth(20)
            edge_layout.addWidget(edge_label)
            control = spin(0, 0, 49.9, "%")
            control.setMinimumWidth(68)
            self.i_margins[key] = control
            edge_layout.addWidget(control)
        self.image_stack.addWidget(edge)
        ratio = QWidget()
        ratio_layout = QHBoxLayout(ratio)
        ratio_layout.setContentsMargins(0, 0, 0, 0)
        self.i_ratio_w, self.i_ratio_h = spin(1, 0.1, 1000), spin(1, 0.1, 1000)
        ratio_layout.addWidget(self.i_ratio_w)
        ratio_layout.addWidget(label("∶"))
        ratio_layout.addWidget(self.i_ratio_h)
        self.image_stack.addWidget(ratio)
        size = QWidget()
        size_layout = QHBoxLayout(size)
        size_layout.setContentsMargins(0, 0, 0, 0)
        self.i_width = spin(800, 1, 30000, " px", 0)
        self.i_height = spin(800, 1, 30000, " px", 0)
        size_layout.addWidget(self.i_width)
        size_layout.addWidget(label("×"))
        size_layout.addWidget(self.i_height)
        self.image_stack.addWidget(size)
        layout.addRow("裁剪参数", self.image_stack)
        self.i_mode.currentIndexChanged.connect(self.image_stack.setCurrentIndex)
        self.i_anchor = QComboBox()
        self.i_anchor.addItems(["居中", "左上", "顶部居中", "底部居中"])
        self.i_format = QComboBox()
        self.i_format.addItems(["保留原格式", "PNG", "JPG"])
        row = QHBoxLayout()
        row.addWidget(self.i_anchor)
        row.addWidget(label("输出格式"))
        row.addWidget(self.i_format)
        layout.addRow("对齐位置", row)
        layout.addRow(label("自动校正照片方向并移除输出 EXIF；尺寸模式只缩小、不放大。透明图片转 JPG 时使用白色背景。", "notice", True))
        return page

    def select_word_context(self, scene_id):
        if self._word_scene == scene_id:
            return True
        try:
            self.word_scene_options[self._word_scene] = copy.deepcopy(self.get_options("word"))
            values = copy.deepcopy(self.word_scene_options.get(scene_id, self.word_scene_options["word"]))
            if scene_id not in self.word_scene_options:
                values.update(format_enabled=False, official_enabled=scene_id == "official",
                              mask_phone=scene_id == "redact", mask_id=scene_id == "redact", mask_email=False,
                              custom_sensitive=[], custom_sensitive_rules=[], replacements=[], delete_paragraphs=[],
                              clean_metadata=False, remove_comments=False, remove_blank_paragraphs=False)
            self.apply_word_options(values)
            self._word_scene = scene_id
            return True
        except Exception as exc:
            QMessageBox.warning(self, "请检查当前规则", str(exc))
            return False

    def apply_options(self, mode, values):
        """Validate an entire saved configuration before mutating its controls."""
        if not isinstance(values, dict):
            raise ValueError("方案设置格式无效。")
        if mode == "word":
            validate_options(mode, values)
            self.apply_word_options(values)
        elif mode in self.extra_panels:
            self.extra_panels[mode].set_options(values)
        elif mode == "web":
            if not isinstance(values.get("include_images", True), bool):
                raise ValueError("网页图片设置无效。")
            self.w_images.setChecked(values.get("include_images", True))
        elif mode == "convert":
            pdf_modes = ["text", "preserve", "official", "appearance"]
            if values.get("pdf_mode", "text") not in pdf_modes or not isinstance(values.get("password", ""), str):
                raise ValueError("文档转换设置无效。")
            self.p_mode.setCurrentIndex(pdf_modes.index(values.get("pdf_mode", "text")))
            self.p_ocr.setChecked(bool(values.get("use_ocr", False)))
            self.p_password.setText(values.get("password", ""))
        elif mode == "image":
            choices = (("mode", self.i_mode, ["margins", "ratio", "size"]),
                       ("anchor", self.i_anchor, ["center", "top-left", "top", "bottom"]),
                       ("format", self.i_format, ["original", "png", "jpg"]))
            numbers = {**self.i_margins, "ratio_w": self.i_ratio_w, "ratio_h": self.i_ratio_h,
                       "width": self.i_width, "height": self.i_height}
            for key, _, allowed in choices:
                if key in values and values[key] not in allowed:
                    raise ValueError("图片方案包含未知选项。")
            for key, control in numbers.items():
                if key in values and (isinstance(values[key], bool) or not isinstance(values[key], (int, float))
                    or not math.isfinite(values[key]) or not control.minimum() <= values[key] <= control.maximum()):
                    raise ValueError("图片裁剪参数超出允许范围。")
            for key, control, allowed in choices:
                if key in values:
                    control.setCurrentIndex(allowed.index(values[key]))
            for key, control in numbers.items():
                if key in values:
                    control.setValue(values[key])
        else:
            raise ValueError("方案使用了未知工具。")

    def fit_settings(self):
        if not isValid(self) or not isValid(self.settings):
            return
        current = self.settings.currentWidget()
        if current is not None:
            current.layout().activate() if current.layout() else None
            height = current.sizeHint().height()
            if isinstance(current, QTabWidget):
                height = current.currentWidget().sizeHint().height() + current.tabBar().sizeHint().height() + 8
            target_h = max(210, height)
            scroll_h = target_h + (20 if self._layout_compact else 0)
            if self.settings.height() != target_h:
                self.settings.setFixedHeight(target_h)
            if self.settings_scroll.height() != scroll_h:
                self.settings_scroll.setFixedHeight(scroll_h)

    def toggle_queue(self, expanded):
        self.queue_panel.setVisible(expanded and bool(self.files[self.mode]))
        self.manage_button.setText("收起清单" if expanded else "文件清单")

    def refresh_table(self):
        files = self.files[self.mode]
        states = self.queue_states[self.mode]
        self.queue_states[self.mode] = states = {source: states[source] for source in files if source in states}
        self.table.setUpdatesEnabled(False)
        try:
            self.table.setRowCount(len(files))
            for index, source in enumerate(files):
                name = source if is_url(source) else Path(source).name
                kind = "链接" if is_url(source) else ("文件夹" if Path(source).is_dir() else Path(source).suffix.upper().lstrip("."))
                state, success, detail = states.get(source, ("待处理", None, source))
                for col, value in enumerate([name, kind, state]):
                    item = QTableWidgetItem(value)
                    item.setToolTip(source)
                    self.table.setItem(index, col, item)
                self.table.item(index, 2).setToolTip(detail)
                if success is not None:
                    self.table.item(index, 2).setForeground(QColor("#327e66" if success else "#b54e4e"))
            self.table.setFixedHeight(40 + 38 * min(5, max(1, len(files))))
        finally:
            self.table.setUpdatesEnabled(True)
        self.count_label.setText(f"{len(files)} 个项目" if files else "未选择")
        if files:
            names = [source if is_url(source) else Path(source).name for source in files]
            summary = "  ·  ".join(names[:2]) + (f"  等 {len(files)} 项" if len(files) > 2 else "")
        elif self.mode == "check_materials":
            summary = "拖入待检查的文件夹，或点击右侧添加"
        elif self.mode == "web":
            summary = "添加网页链接，或拖入已保存的 HTML"
        else:
            summary = "拖入文件到这里，或点击右侧添加"
        self.source_summary.setText(summary)
        self.source_summary.setToolTip("\n".join(files) if files else summary)
        self.manage_button.setEnabled(bool(files))
        if not files:
            self.manage_button.setChecked(False)
            self.queue_panel.hide()

    def accept_sources(self, values: list[str]):
        if self.worker or self._busy:
            return
        existing = self.files[self.mode]
        keys = {str(Path(s).resolve()).casefold() if not is_url(s) else s for s in existing}
        skipped = 0
        for value in values:
            path = Path(value) if not is_url(value) else None
            if path and path.is_dir() and self.mode not in EXTRA_ORDER:
                # Folder drops are shallow, consistent with the folder picker default.
                try:
                    children = [str(p) for p in sorted(path.iterdir()) if p.is_file()]
                except OSError as exc:
                    QMessageBox.warning(self, "无法读取文件夹", f"请检查目录权限或连接状态。\n{exc}")
                    continue
                self.accept_sources(children)
                keys = {str(Path(s).resolve()).casefold() if not is_url(s) else s for s in existing}
                continue
            extensions = SUPPORTED[self.mode]
            valid = (self.mode == "web" and is_url(value)) or bool(path and (
                (path.is_dir() and self.mode in EXTRA_ORDER) or
                (path.is_file() and self.mode != "check_materials" and
                 (extensions is None or path.suffix.lower() in extensions) and not path.name.startswith("~$"))))
            if not valid:
                skipped += 1
                continue
            canonical = value if is_url(value) else str(path.resolve())
            key = canonical if is_url(value) else canonical.casefold()
            if key not in keys:
                existing.append(canonical)
                keys.add(key)
        self.refresh_table()
        self.status.setText(f"已加入 {len(existing)} 个项目" + (f" · 忽略 {skipped} 个不支持的项目" if skipped else ""))

    def add_files(self):
        extensions = SUPPORTED[self.mode]
        extension = " ".join("*" + e for e in sorted(extensions)) if extensions else "*"
        paths, _ = QFileDialog.getOpenFileNames(self, "添加待处理文件", "", f"支持的文件 ({extension})")
        self.accept_sources(paths)

    def add_folder(self):
        folder = QFileDialog.getExistingDirectory(self, "选择文件夹" if self.mode in EXTRA_ORDER else "选择文件夹（读取当前层级）")
        if folder:
            self.accept_sources([folder])

    def add_urls(self):
        text, accepted = QInputDialog.getMultiLineText(self, "批量添加网页链接", "每行一个 http:// 或 https:// 链接：")
        if accepted:
            self.accept_sources([line.strip() for line in text.splitlines() if line.strip()])

    def remove_selected(self):
        if self.worker or self._busy:
            return
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for row in rows:
            del self.files[self.mode][row]
        self.refresh_table()

    def move_selected(self, direction):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        if not rows or self.worker or self._busy:
            return
        selected = set(rows)
        files = self.files[self.mode]
        for row in rows if direction < 0 else reversed(rows):
            target = row + direction
            if 0 <= target < len(files) and target not in selected:
                files[row], files[target] = files[target], files[row]
                selected.remove(row)
                selected.add(target)
        self.refresh_table()
        self.table.clearSelection()
        for row in selected:
            self.table.selectRow(row) if len(selected) == 1 else self.table.item(row, 0).setSelected(True)

    def choose_output(self):
        value = QFileDialog.getExistingDirectory(self, "选择保存目录", self.output_edit.text())
        if value:
            self.output_edit.setText(value)

    def add_rule(self, checked=False, rule=None):
        row = self.rules_table.rowCount()
        self.rules_table.insertRow(row)
        rule = rule or {"find": "", "replace": "", "regex": False}
        for col, key in enumerate(["find", "replace"]):
            self.rules_table.setItem(row, col, QTableWidgetItem(str(rule.get(key, ""))))
        mode = QComboBox()
        mode.addItems(["普通文字", "正则"])
        mode.setCurrentIndex(int(bool(rule.get("regex"))))
        self.rules_table.setCellWidget(row, 2, mode)

    def remove_rule(self):
        for row in sorted({i.row() for i in self.rules_table.selectedIndexes()}, reverse=True):
            self.rules_table.removeRow(row)

    def refresh_redaction_memory(self):
        count = len(self.redaction_store.groups)
        group = self.redaction_store.find_group(self.redaction_store.restore_id)
        self.redaction_memory_summary.setTextFormat(Qt.TextFormat.PlainText)
        if self.redaction_store.last_error:
            text = "规则记忆库暂不可用，打开记忆库可查看原因。"
        elif group:
            text = f"本机已记住 {count} 组 · 下次启动后自动载入：{group['name']}"
        else:
            text = f"本机已记住 {count} 组 · 点击“记住当前规则”，下次可直接使用。"
        self.redaction_memory_summary.setText(text)
        self.redaction_memory_summary.setToolTip(self.redaction_store.last_error or "只保存自定义替换规则；手机号、格式、公文及文件清单等设置各自保留。")
        self._queue_fit_settings()

    def restore_redaction_memory(self):
        """Restore explicit custom rules into the redaction scene only."""
        group = self.redaction_store.find_group(self.redaction_store.restore_id)
        if group:
            values = copy.deepcopy(self.word_scene_options["word"])
            values.update(format_enabled=False, official_enabled=False, mask_phone=True, mask_id=True, mask_email=False,
                          custom_sensitive=[], custom_sensitive_rules=group["rules"], replacements=[], delete_paragraphs=[],
                          clean_metadata=False, remove_comments=False, remove_blank_paragraphs=False)
            self.word_scene_options["redact"] = values

    def remember_redaction_rules(self):
        return self.save_redaction_memory()

    def save_redaction_memory(self):
        if self.worker or self._busy:
            return
        try:
            rules = normalize_rules(self.m_custom.rules())
            if not rules:
                raise ValueError("请先在表格中填写至少一组替换规则。")
            name, accepted = QInputDialog.getText(self, "记住当前规则", "给这组常用规则起个名字：", text="常用脱敏规则")
            if not accepted:
                return
            group = self.redaction_store.save_group(name, rules)
            try:
                self.redaction_store.set_restore_group(group["id"])
            except (ValueError, OSError) as exc:
                self.refresh_redaction_memory()
                QMessageBox.warning(self, "规则已保存，自动载入未设置", str(exc))
                return
            self.refresh_redaction_memory()
            self.status.setText(f"已记住“{group['name']}”的 {len(rules)} 条规则 · 下次启动后进入脱敏场景自动载入")
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "规则未记住", str(exc))

    def apply_redaction_memory_rules(self, rules, append=False):
        if self.worker or self._busy:
            return False
        try:
            rules = normalize_rules(rules)
            if append:
                result = self.m_custom.append_rules(rules)
                self.status.setText(f"已追加 {result['added']} 条记忆规则 · 跳过 {result['duplicates']} 条完全重复的规则")
            else:
                self.m_custom.set_rules(rules)
                self.status.setText(f"已载入 {len(rules)} 条记忆规则 · 可继续编辑，核对后开始处理")
            return True
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "规则未载入", str(exc))
            return False

    def open_redaction_library(self):
        if self.worker or self._busy:
            return
        from .redaction_library import RedactionLibraryDialog
        dialog = RedactionLibraryDialog(self.redaction_store, self.m_custom.rules, self,
                                        apply_rules=self.apply_redaction_memory_rules)
        dialog.exec()
        self.refresh_redaction_memory()

    def get_options(self, mode=None) -> dict:
        mode = mode or self.mode
        if mode in self.extra_panels:
            return self.extra_panels[mode].options()
        if mode == "word":
            sensitive, sensitive_rules = self.m_custom.option_rules()
            rules = []
            for row in range(self.rules_table.rowCount()):
                find = self.rules_table.item(row, 0).text()
                replace = self.rules_table.item(row, 1).text()
                if find or replace:
                    rules.append({"find": find, "replace": replace,
                                  "regex": self.rules_table.cellWidget(row, 2).currentIndex() == 1})
            return {"format_enabled": self.f_enabled.isChecked(), "font_name": self.f_font.currentText(),
                    "font_size": self.f_size.value(), "line_spacing": self.f_line.value(),
                    "margin_cm": self.f_margin.value(), "preserve_headings": self.f_headings.isChecked(),
                    "official_enabled": self.official_panel.enabled.isChecked(),
                    "official": self.official_panel.options(),
                    "mask_phone": self.m_phone.isChecked(), "mask_id": self.m_id.isChecked(),
                    "mask_email": self.m_email.isChecked(),
                    "custom_sensitive": sensitive, "custom_sensitive_rules": sensitive_rules,
                    "custom_sensitive_replacement": self.m_custom_replacement.text(),
                    **{key: edit.text() for key, edit in self.mask_replacements.items()},
                    "replacements": rules,
                    "delete_paragraphs": [s.strip() for s in self.c_delete.toPlainText().splitlines() if s.strip()],
                    "clean_metadata": self.c_metadata.isChecked(), "remove_comments": self.c_comments.isChecked(),
                    "remove_blank_paragraphs": self.c_blank.isChecked(), "include_headers": True}
        if mode == "web":
            return {"include_images": self.w_images.isChecked(), "timeout": 20, "max_images": 40}
        if mode == "convert":
            return {"pdf_mode": ["text", "preserve", "official", "appearance"][self.p_mode.currentIndex()],
                    "use_ocr": self.p_ocr.isChecked(),
                    "password": self.p_password.text(), "dpi": 144}
        return {"mode": ["margins", "ratio", "size"][self.i_mode.currentIndex()],
                **{key: control.value() for key, control in self.i_margins.items()},
                "ratio_w": self.i_ratio_w.value(), "ratio_h": self.i_ratio_h.value(),
                "width": int(self.i_width.value()), "height": int(self.i_height.value()),
                "anchor": ["center", "top-left", "top", "bottom"][self.i_anchor.currentIndex()],
                "format": ["original", "png", "jpg"][self.i_format.currentIndex()], "quality": 92}

    def apply_word_options(self, values: dict):
        if not isinstance(values, dict):
            raise ValueError("Word规则应为字段和值组成的对象。")
        bool_fields = ("format_enabled", "preserve_headings", "mask_phone", "mask_id", "mask_email",
                       "remove_blank_paragraphs", "clean_metadata", "remove_comments", "include_headers", "official_enabled")
        for key in bool_fields:
            if key in values and not isinstance(values[key], bool):
                raise ValueError(f"{key}应为是或否。")
        for key, control in (("font_size", self.f_size), ("line_spacing", self.f_line), ("margin_cm", self.f_margin)):
            if key in values:
                value = values[key]
                if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not control.minimum() <= value <= control.maximum():
                    raise ValueError(f"{key}不是界面允许范围内的数字。")
        if "font_name" in values and (not isinstance(values["font_name"], str) or not values["font_name"].strip()):
            raise ValueError("字体名称应为非空文字。")
        for key in ("custom_sensitive", "delete_paragraphs"):
            if key in values and (not isinstance(values[key], list) or any(not isinstance(item, str) for item in values[key])):
                raise ValueError(f"{key}应为文字列表。")
        custom_rules = values.get("custom_sensitive_rules", [])
        if not isinstance(custom_rules, list) or any(not isinstance(rule, dict) or not isinstance(rule.get("find"), str)
                or not rule["find"] or not isinstance(rule.get("replace", ""), str) for rule in custom_rules):
            raise ValueError("自定义脱敏规则需要填写原内容和替换文字。")
        normalize_rules(custom_rules)
        if len(values.get("custom_sensitive", [])) + len(custom_rules) > MAX_RULES:
            raise ValueError(f"每次最多使用 {MAX_RULES} 条自定义脱敏规则，请分组处理。")
        if any(not item for item in values.get("custom_sensitive", [])):
            raise ValueError("统一替换词不能为空。")
        for key in (*self.mask_replacements, "custom_sensitive_replacement"):
            if key in values and not isinstance(values[key], str):
                raise ValueError("脱敏替换内容应为文字。")
        from .core.official_ops import validate_official_options
        official_options = validate_official_options(values.get("official", {}))
        rules = values.get("replacements", [])
        if not isinstance(rules, list) or any(not isinstance(rule, dict) or not isinstance(rule.get("find"), str)
                or not isinstance(rule.get("replace", ""), str) or not isinstance(rule.get("regex", False), bool) for rule in rules):
            raise ValueError("查找替换规则格式无效。")
        for key, control in [("format_enabled", self.f_enabled), ("preserve_headings", self.f_headings),
                             ("mask_phone", self.m_phone), ("mask_id", self.m_id), ("mask_email", self.m_email),
                             ("remove_blank_paragraphs", self.c_blank), ("clean_metadata", self.c_metadata),
                             ("remove_comments", self.c_comments)]:
            if key in values:
                control.setChecked(bool(values[key]))
        for key, control in [("font_size", self.f_size), ("line_spacing", self.f_line), ("margin_cm", self.f_margin)]:
            if key in values:
                control.setValue(float(values[key]))
        self.f_font.setCurrentText(str(values.get("font_name", default_document_font("宋体"))))
        for key, edit in self.mask_replacements.items():
            if key in values:
                edit.setText(values[key])
        if "custom_sensitive_replacement" in values:
            self.m_custom_replacement.setText(values["custom_sensitive_replacement"])
        self.m_custom.set_content(values.get("custom_sensitive", []), custom_rules)
        self.c_delete.setPlainText("\n".join(values.get("delete_paragraphs", [])))
        self.rules_table.setRowCount(0)
        for rule in values.get("replacements", []):
            self.add_rule(rule=rule)
        self.official_panel.set_options(official_options, enabled=values.get("official_enabled", False))

    def export_rules(self):
        path, _ = QFileDialog.getSaveFileName(self, "保存处理规则", self.title.text() + "规则.json", "JSON (*.json)")
        if path:
            try:
                values = {"version": 2, "tool": self.mode, "options": scrub_secrets(self.get_options())}
                Path(path).write_text(json.dumps(values, ensure_ascii=False, indent=2), encoding="utf-8")
                self.status.setText("已导出规则 · 不保存密码；规则可能含自定义词与本机路径")
            except Exception as exc:
                QMessageBox.warning(self, "规则保存失败", str(exc))

    def import_rules(self):
        path, _ = QFileDialog.getOpenFileName(self, "导入处理规则", "", "JSON (*.json)")
        if path:
            try:
                if Path(path).stat().st_size > 1024 * 1024:
                    raise ValueError("规则文件超过 1 MB。")
                values = json.loads(Path(path).read_text(encoding="utf-8-sig"))
                if not isinstance(values, dict):
                    raise ValueError("规则文件需要是 JSON 对象。")
                if "tool" in values:
                    mode, values = values["tool"], values.get("options", {})
                    if mode not in MODES or (mode != "word" and mode not in EXTRA_ORDER):
                        raise ValueError("规则使用了当前版本不支持的工具。")
                else:
                    mode = "word"  # Compatible with the original Word-only rules.
                if mode == "word":
                    validate_options("word", values)
                    self.apply_word_options(values)
                else:
                    self.extra_panels[mode].set_options(values)
                self.switch_mode(MODES.index(mode))
                self.status.setText("已导入规则，请核对设置后开始处理")
            except Exception as exc:
                QMessageBox.warning(self, "规则导入失败", str(exc))
