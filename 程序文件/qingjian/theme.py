"""Unified Qt stylesheets built from semantic design tokens."""
from __future__ import annotations

from .platform_support import platform_stylesheet
from .theme_tokens import normalize_theme, tokens_for

_BASE_TEMPLATE = """
* {{ font-family: 'Microsoft YaHei UI', 'Microsoft YaHei', sans-serif; }}
QMainWindow {{ background: {bg_app}; }}
QDialog {{ background: {bg_app}; }}
QWidget#workspace, QWidget#jobPage {{ background: {bg_app}; }}
QWidget {{ color: {text_body}; font-size: 13px; }}
QFrame#pageNavigation {{ background: transparent; border: none; }}
QPushButton#pageBack {{
    background: {accent_soft}; border: 1px solid {accent_soft_border}; color: {accent_text};
    border-radius: 10px; padding: 6px 12px; font-size: 12px; font-weight: 600;
}}
QPushButton#pageBack:hover {{ background: {accent_soft_hover}; border-color: {accent_soft_border_hover}; }}
QPushButton#pageBack:disabled {{ background: {bg_subtle}; color: {text_disabled}; border-color: {border_subtle}; }}
QLabel#navigationParent {{ color: {text_subtle}; font-size: 12px; }}
QFrame#sidebar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {bg_sidebar_top}, stop:1 {bg_sidebar_bottom});
    border: none; border-right: 1px solid {border_subtle};
}}
QFrame#compactToolbar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {bg_sidebar_top}, stop:1 {bg_sidebar_bottom});
    border: none; border-bottom: 1px solid {border_subtle};
}}
QFrame#compactToolbar QPushButton, QFrame#compactToolbar QPushButton#notebookLaunch,
QFrame#compactToolbar QPushButton#converterLaunch {{
    padding: 4px 2px; min-height: 20px; border-radius: 9px; font-size: 11px;
}}
QFrame#sidebar QPushButton#surfaceNav, QFrame#sidebar QPushButton#converterLaunch,
QPushButton#extensionsButton {{
    padding: 0px 12px; border-radius: 9px; text-align: left;
}}
QPushButton#extensionsButton {{ color: {text_secondary}; background: transparent; border: none; }}
QPushButton#extensionsButton:hover {{ background: {bg_hover}; color: {accent_text}; }}
QPushButton#extensionsButton::menu-indicator {{ image: none; }}
QPushButton#statusPill {{
    background: {badge_bg}; color: {badge_text}; border: 1px solid {badge_border};
    border-radius: 12px; padding: 0px 5px; font-size: 11px;
}}
QPushButton#statusPill[busy="true"] {{ background: {accent_soft}; color: {accent_text}; border-color: {accent_soft_border}; }}
QPushButton#statusPill:hover {{ border-color: {accent_border}; }}
QWidget#navBody, QScrollArea#navScroll {{ background: transparent; }}
QLabel#brandMark {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {accent}, stop:1 {accent_2});
    color: #ffffff; border-radius: 13px; font-size: 22px; font-weight: 700;
}}
QLabel#brand {{ color: {text_primary}; font-size: 17px; font-weight: 700; }}
QLabel#brandSub {{ color: {text_subtle}; font-size: 10px; }}
QFrame#sideDivider {{ background: {border_subtle}; border: none; max-height: 1px; min-height: 1px; }}
QLabel#navGroup {{ color: {text_subtle}; font-size: 11px; font-weight: 600; padding: 10px 10px 4px; }}
QLabel#sideFoot {{ color: {text_subtle}; font-size: 11px; padding: 0px 8px; }}
QPushButton#notebookLaunch {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {accent}, stop:1 {accent_2});
    border: 1px solid {accent}; color: #ffffff; border-radius: 14px;
    font-size: 13px; font-weight: 600; padding: 10px 12px; text-align: center;
}}
QPushButton#notebookLaunch:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {accent_hover}, stop:1 {accent_hover_2});
    border-color: {accent_hover}; color: #ffffff;
}}
QPushButton#notebookLaunch:pressed {{ background: {accent_pressed}; border-color: {accent_pressed}; color: #ffffff; }}
QPushButton#notebookLaunch:focus {{ border: 2px solid {accent_focus}; }}
QPushButton#converterLaunch {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {conv_btn_top}, stop:1 {conv_btn_bottom});
    border: 1px solid {conv_btn_border}; color: {conv_btn_text};
    border-radius: 14px; font-size: 13px; font-weight: 600; padding: 10px 12px;
}}
QPushButton#converterLaunch:hover {{ background: {conv_btn_hover}; border-color: {accent_soft_border_hover}; color: {accent_text_strong}; }}
QPushButton#converterLaunch:pressed {{ background: {bg_pressed}; }}
QPushButton#converterLaunch:focus {{ border: 2px solid {accent_focus}; }}
QPushButton#surfaceNav {{
    color: {text_secondary}; background: transparent; border: 1px solid transparent; text-align: left;
    padding: 9px 12px; border-radius: 12px; font-size: 13px; font-weight: 500;
}}
QPushButton#surfaceNav:hover {{ background: {bg_hover}; color: {accent_text}; }}
QPushButton#surfaceNav:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent_soft}, stop:1 {accent_soft_2});
    color: {accent_text}; border: 1px solid {accent_soft_border}; font-weight: 600;
}}
QFrame#sidebar QPushButton#surfaceNav:checked {{
    border-left: 3px solid {accent};
}}
QPushButton#nav {{
    color: {text_secondary}; background: transparent; border: none; text-align: left;
    padding: 8px 11px; border-radius: 10px; font-size: 12.5px;
}}
QPushButton#nav:hover {{ background: {bg_hover}; color: {accent_text}; }}
QPushButton#nav:checked {{
    background: {accent_soft}; color: {accent_text};
    border-left: 3px solid {accent}; font-weight: 600;
}}
QPushButton#themeToggle {{
    background: {bg_subtle}; border: 1px solid {border_subtle}; color: {text_secondary};
    border-radius: 10px; padding: 6px 10px; font-size: 12px; font-weight: 500; text-align: left;
}}
QPushButton#themeToggle:hover {{ background: {accent_soft}; border-color: {accent_soft_border}; color: {accent_text}; }}
QLabel#pageTitle {{ font-size: 25px; font-weight: 700; color: {text_primary}; }}
QLabel#subTitle {{ color: {text_muted}; font-size: 12px; }}
QLabel#badge {{
    background: {badge_bg}; color: {badge_text}; border: 1px solid {badge_border};
    border-radius: 12px; padding: 5px 11px; font-size: 11px; font-weight: 600;
}}
QFrame#card, QFrame#actionBar {{
    background: {bg_surface}; border: 1px solid {border}; border-radius: 16px;
}}
QFrame#sourceBar {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {bg_surface}, stop:1 {bg_surface_grad});
    border: 1px solid {border}; border-radius: 16px;
}}
QFrame#sourceBar:hover {{ border-color: {border_strong}; }}
QFrame#sourceBar[dragActive="true"] {{ background: {bg_drag}; border: 1px solid {accent_border}; }}
QLabel#sourceMark {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {source_mark_top}, stop:1 {source_mark_bottom});
    color: {source_mark_text}; border-radius: 14px; font-size: 24px; font-weight: 400;
}}
QLabel#sourceTitle {{ color: {text_heading}; font-size: 13px; font-weight: 600; }}
QLabel#countBadge {{
    background: {bg_tag}; color: {text_secondary}; border-radius: 8px;
    padding: 2px 7px; font-size: 10px; font-weight: 600;
}}
QLabel#sourceSummary {{ color: {text_muted}; font-size: 11px; }}
QLabel#cardTitle {{ font-size: 15px; font-weight: 600; color: {text_heading}; }}
QLabel#muted {{ color: {text_muted}; font-size: 12px; }}
QLabel#notice {{
    background: {bg_subtle}; color: {text_secondary}; border: 1px solid {border_subtle};
    border-radius: 12px; padding: 10px 12px; font-size: 12px;
}}
QPushButton {{
    background: {bg_surface}; border: 1px solid {border_input}; border-radius: 11px;
    padding: 8px 14px; color: {text_secondary};
}}
QPushButton:hover {{ background: {bg_hover}; border-color: {accent_soft_border_hover}; color: {accent_text_strong}; }}
QPushButton:pressed {{ background: {bg_pressed}; }}
QPushButton:focus {{ border-color: {accent_focus}; }}
QPushButton:disabled {{ color: {text_disabled}; background: {bg_input_disabled}; border-color: {border_input_disabled}; }}
QPushButton#quiet {{
    background: transparent; border: 1px solid transparent;
    padding: 7px 10px; color: {text_muted}; font-size: 12px;
}}
QPushButton#quiet:hover, QPushButton#quiet:checked {{ color: {accent_text}; background: {bg_quiet_hover}; border-color: {accent_soft_border}; }}
QPushButton#quiet:pressed {{ background: {bg_quiet_pressed}; }}
QPushButton#quiet:disabled {{ color: {text_disabled}; background: transparent; border-color: transparent; }}
QPushButton#sourceAdd {{
    background: {source_add_bg}; color: {source_add_text}; border-color: {source_add_border};
    font-size: 12px; font-weight: 600; padding: 8px 14px;
}}
QPushButton#sourceAdd:hover {{ background: {source_add_hover}; border-color: {accent_soft_border_hover}; color: {accent_text_strong}; }}
QPushButton#sourceAdd:pressed {{ background: {source_add_pressed}; }}
QPushButton#sourceAdd:disabled {{ color: {text_disabled}; background: {bg_input_disabled}; border-color: {border_input_disabled}; }}
QPushButton#primary {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent}, stop:1 {accent_2});
    color: white; border-color: {accent}; border-radius: 13px;
    font-size: 14px; font-weight: 600; padding: 10px 24px;
}}
QPushButton#primary:hover {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent_hover}, stop:1 {accent_hover_2});
    border-color: {accent_hover};
}}
QPushButton#primary:pressed {{ background: {accent_pressed}; border-color: {accent_pressed}; }}
QPushButton#primary:disabled {{ background: {accent_disabled}; border-color: {accent_disabled}; color: #ffffff; }}
QPushButton#danger {{ color: {danger_text}; border-color: {danger_border}; background: {danger_bg}; }}
QPushButton#danger:hover {{ background: {danger_hover}; border-color: {danger_border_hover}; color: {danger_text_hover}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox, QPlainTextEdit, QDateEdit, QTimeEdit, QDateTimeEdit {{
    background: {bg_input}; border: 1px solid {border_input}; border-radius: 10px; padding: 7px 10px;
    color: {text_body}; selection-background-color: {accent_selection}; selection-color: {accent_selection_text};
}}
QLineEdit:hover, QSpinBox:hover, QDoubleSpinBox:hover, QComboBox:hover, QPlainTextEdit:hover,
QDateEdit:hover, QTimeEdit:hover, QDateTimeEdit:hover {{
    border-color: {border_input_hover};
}}
QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QPlainTextEdit:focus, QComboBox:focus,
QDateEdit:focus, QTimeEdit:focus, QDateTimeEdit:focus {{
    border-color: {accent_border}; background: {bg_input};
}}
QLineEdit:disabled, QSpinBox:disabled, QDoubleSpinBox:disabled, QComboBox:disabled {{
    background: {bg_input_disabled}; color: {text_disabled}; border-color: {border_input_disabled};
}}
QLineEdit#outputPath {{
    border: 1px solid {border_subtle}; background: {bg_subtle}; color: {text_muted};
    padding: 6px 10px; font-size: 11px; border-radius: 9px;
}}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{
    background: {bg_surface}; border: 1px solid {border}; border-radius: 10px;
    color: {text_body}; padding: 4px; selection-background-color: {accent_soft}; selection-color: {accent_text_strong}; outline: 0;
}}
QCheckBox {{ spacing: 9px; padding: 4px 0px; color: {text_check}; }}
QTabWidget::pane {{
    border: 1px solid {border_subtle}; border-top: none; background: {bg_surface};
    border-bottom-left-radius: 14px; border-bottom-right-radius: 14px;
}}
QTabBar::tab {{
    color: {text_muted}; background: transparent; padding: 10px 17px;
    border-bottom: 2px solid {border_tab};
}}
QTabBar::tab:hover {{ color: {accent_text}; background: {bg_hover}; }}
QTabBar::tab:selected {{ color: {accent_text}; border-bottom: 2px solid {accent_border}; font-weight: 600; }}
QTableWidget {{
    border: 1px solid {border_card}; border-radius: 12px; background: {bg_surface};
    alternate-background-color: {bg_alt_row}; color: {text_body};
    selection-background-color: {accent_soft}; selection-color: {accent_text_strong}; gridline-color: {border_grid};
    outline: 0;
}}
QHeaderView::section {{
    border: none; border-bottom: 1px solid {border_card}; color: {text_secondary};
    background: {bg_header}; padding: 8px; font-weight: 600;
}}
QTableWidget::item {{ padding: 5px 8px; border-bottom: 1px solid {border_item}; }}
QTableWidget::item:hover {{ background: {bg_hover}; }}
QTreeWidget#duplicatesTree, QPlainTextEdit#duplicateDetails {{
    background: {bg_surface}; color: {text_body}; alternate-background-color: {bg_alt_row};
    border: 1px solid {border}; border-radius: 14px; padding: 8px;
    selection-background-color: {accent_selection}; selection-color: {accent_selection_text};
}}
QTreeWidget#duplicatesTree::item {{ min-height: 30px; padding: 3px 2px; border-radius: 6px; }}
QTreeWidget#duplicatesTree::item:hover {{ background: {bg_hover}; }}
QTreeWidget#duplicatesTree::item:selected {{ background: {accent_selection}; color: {accent_selection_text}; }}
QTreeWidget#duplicatesTree QHeaderView::section {{
    background: {bg_header}; color: {text_secondary}; border: 0;
    border-bottom: 1px solid {border}; padding: 10px 6px; font-weight: 600;
}}
QListWidget#redactionGroups {{
    background: {bg_surface}; border: 1px solid {border_card}; border-radius: 12px; padding: 5px;
    color: {text_body}; selection-background-color: {accent_soft}; selection-color: {accent_text}; outline: 0;
}}
QListWidget#redactionGroups::item {{ padding: 10px 8px; border-radius: 9px; }}
QListWidget#redactionGroups::item:hover {{ background: {bg_hover}; }}
QListWidget#redactionGroups::item:selected {{ background: {accent_soft}; color: {accent_text}; }}
QTextBrowser {{ background: {bg_surface}; color: {text_body}; border: 1px solid {border_card}; border-radius: 12px; }}
QProgressBar {{ border: none; border-radius: 4px; background: {bg_progress}; text-align: center; }}
QProgressBar::chunk {{
    border-radius: 4px;
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent}, stop:1 {accent_2});
}}
QScrollArea {{ background: transparent; border: none; }}
QScrollBar:vertical {{ background: transparent; width: 7px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {scrollbar}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {scrollbar_hover}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
QScrollBar:horizontal {{ background: transparent; height: 7px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {scrollbar}; border-radius: 3px; min-width: 30px; }}
QScrollBar::handle:horizontal:hover {{ background: {scrollbar_hover}; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal {{ background: none; }}
QMenu {{ background: {bg_surface}; border: 1px solid {border}; border-radius: 12px; padding: 6px; }}
QMenu::item {{ padding: 7px 18px 7px 14px; border-radius: 8px; color: {text_body}; }}
QMenu::item:selected {{ background: {accent_soft}; color: {accent_text_strong}; }}
QMenu::separator {{ height: 1px; background: {border_grid}; margin: 5px 8px; }}
QToolTip {{ background: {tooltip_bg}; color: {tooltip_text}; border: none; border-radius: 8px; padding: 7px 10px; }}
"""

_WORKBENCH_TEMPLATE = """
QWidget#wbPage, QWidget#wbCanvas, QScrollArea#wbScroll {{ background: transparent; border: none; }}
QPushButton#wbCapsule {{
    color: {text_secondary}; background: {bg_surface}; border: 1px solid {border};
    padding: 6px 10px; border-radius: 13px; font-size: 12px;
}}
QPushButton#wbCapsule:hover, QPushButton#wbCapsule:focus {{ color: {accent_text}; border-color: {accent_border}; }}
QPushButton#wbCapsule:pressed {{ background: {accent_soft}; }}
QPushButton#wbQuickCard {{
    background: {bg_surface}; border: 1px solid {border_card}; border-radius: 14px; padding: 0px;
}}
QPushButton#wbQuickCard:hover, QPushButton#wbQuickCard:focus {{
    border-color: {accent_border}; background: {bg_surface_hover_grad};
}}
QPushButton#wbQuickCard:pressed {{ background: {accent_soft}; }}
QFrame#wbHistoryRow {{
    background: {bg_surface}; border: 1px solid {border}; border-radius: 10px; padding: 0px;
}}
QFrame#wbHistoryRow QLabel#wbGroupTitle {{ font-size: 12px; }}
QLabel#wbStatus {{
    font-size: 11px; color: {text_secondary}; background: {bg_tag}; padding: 2px 6px; border-radius: 7px;
}}
QLabel#wbStatus[status="完成"] {{ color: {badge_text}; background: {badge_bg}; }}
QLabel#wbStatus[status="部分完成"] {{ color: {text_notice_warm}; background: {bg_subtle}; }}
QLabel#wbStatus[status="失败"] {{ color: {danger_text}; background: {danger_bg}; }}
QFrame#wbHero {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {bg_hero_start}, stop:1 {bg_hero_end});
    border: 1px solid {accent_soft_border}; border-radius: 18px;
}}
QLabel#wbHeroTitle {{ color: {text_primary}; font-size: 18px; font-weight: 700; background: transparent; }}
QLabel#wbHeroSub {{ color: {text_muted}; font-size: 12px; background: transparent; }}
QPushButton#wbQuickSearch {{
    background: {bg_surface}; border: 1px solid {border}; color: {text_muted};
    border-radius: 12px; padding: 7px 14px; font-size: 12px; text-align: left;
}}
QPushButton#wbQuickSearch:hover {{ border-color: {accent_border}; color: {accent_text}; background: {bg_surface}; }}
QLabel#wbEyebrow {{ color: {accent_text}; font-size: 12px; font-weight: 600; }}
QLabel#wbTitle {{ color: {text_primary}; font-size: 27px; font-weight: 700; }}
QLabel#wbSubtitle {{ color: {text_muted}; font-size: 13px; }}
QLabel#wbSection {{ color: {text_heading}; font-size: 15px; font-weight: 700; }}
QLabel#wbSmall {{ color: {text_subtle}; font-size: 11px; }}
QFrame#wbQuickBar {{ background: {bg_surface}; border: 1px solid {border}; border-radius: 16px; }}
QFrame#wbQuickBar[dragActive="true"] {{ background: {bg_drag}; border-color: {accent_border}; }}
QAbstractButton#wbTaskCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {bg_surface}, stop:1 {bg_surface_grad});
    border: 1px solid {border_card}; border-radius: 16px;
}}
QAbstractButton#wbTaskCard:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {bg_surface}, stop:1 {bg_surface_hover_grad});
    border-color: {accent_soft_border_hover};
}}
QAbstractButton#wbTaskCard:focus {{ border: 2px solid {accent_focus}; }}
QAbstractButton#wbTaskCard:pressed {{ background: {accent_soft}; border-color: {accent_border}; }}
QAbstractButton#wbTaskCard[compact="true"] {{ border-radius: 14px; }}
QLabel#wbCardTitle {{ color: {text_heading}; font-size: 14.5px; font-weight: 600; }}
QLabel#wbCardText {{ color: {text_muted}; font-size: 12px; }}
QLabel#wbTag {{
    color: {text_muted}; background: {bg_tag}; border-radius: 7px;
    padding: 2px 7px; font-size: 10px; font-weight: 600;
}}
QLabel#wbCountPill {{
    color: {accent_text}; background: {accent_soft}; border: 1px solid {accent_soft_border};
    border-radius: 9px; padding: 1px 7px; font-size: 10px; font-weight: 600;
}}
QLabel#wbArrow {{ color: {text_subtle}; font-size: 18px; }}
QPushButton#wbAdd {{ background: {accent}; color: #ffffff; border: 1px solid {accent}; border-radius: 12px; padding: 8px 16px; }}
QPushButton#wbAdd:hover {{ background: {accent_hover}; }}
QPushButton#wbLink {{ border: none; background: transparent; color: {accent_text}; font-size: 12px; font-weight: 600; padding: 4px 0px; }}
QPushButton#wbLink:hover {{ color: {accent_text_strong}; }}
QPushButton#wbFilter {{
    background: {bg_surface}; border: 1px solid {border}; color: {text_muted};
    padding: 6px 12px; border-radius: 14px;
}}
QPushButton#wbFilter:hover {{ background: {bg_hover}; border-color: {accent_soft_border_hover}; color: {accent_text}; }}
QPushButton#wbFilter:checked {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {accent_soft}, stop:1 {accent_soft_2});
    color: {accent_text}; border-color: {accent_soft_border}; font-weight: 600;
}}
QFrame#wbSummary {{ background: {bg_surface}; border: 1px solid {border}; border-radius: 16px; }}
QPushButton#wbRow {{ text-align: left; background: {bg_row}; color: {text_secondary}; border: 1px solid {border_row}; padding: 10px 13px; border-radius: 12px; }}
QPushButton#wbRow:hover {{ background: {accent_soft}; color: {accent_text}; border-color: {accent_soft_border}; }}
QLabel#wbEmpty {{ color: {text_subtle}; font-size: 12px; padding: 10px 0px; }}
QLineEdit#wbSearch {{
    padding: 11px 16px; border: 1px solid {border_input}; border-radius: 20px; background: {bg_input}; color: {text_body};
}}
QLineEdit#wbSearch:hover {{ border-color: {border_input_hover}; }}
QLineEdit#wbSearch:focus {{ border-color: {accent_border}; background: {bg_input}; }}
QFrame#wbFacts {{ border: 1px solid {border_subtle}; background: {bg_subtle}; border-radius: 12px; }}
QLabel#wbFact {{ color: {text_muted}; font-size: 11px; padding: 3px 0px; }}
QPushButton#wbGroupCard {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {bg_surface}, stop:1 {bg_surface_grad});
    border: 1px solid {border}; border-radius: 16px; text-align: left;
}}
QPushButton#wbGroupCard:hover {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {bg_surface}, stop:1 {bg_surface_hover_grad});
    border-color: {accent_soft_border_hover};
}}
QPushButton#wbGroupCard:focus {{ border: 2px solid {accent_focus}; }}
QPushButton#wbGroupCard:pressed {{ background: {accent_soft}; }}
QLabel#wbGroupTitle {{ color: {text_heading}; font-size: 14px; font-weight: 600; }}
QLabel#wbGroupText {{ color: {text_muted}; font-size: 11px; }}
QLabel#wbNoResults {{ color: {text_muted}; padding: 30px 10px; font-size: 13px; }}

/* Unified PersonalHomePanel ("我的一隅") styles for both light & dark modes */
QFrame#personalHome {{
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {bg_surface}, stop:1 {bg_surface_grad});
    border: 1px solid {border_card}; border-radius: 18px;
}}
QFrame#personalHome QLabel {{ background: transparent; border: none; }}
QLabel#personalTitle {{ color: {text_heading}; font-size: 13px; font-weight: 700; }}
QLabel#personalMeta {{ color: {text_subtle}; font-size: 10.5px; }}
QLabel#personalNotice {{ color: {text_notice_warm}; font-size: 10.5px; }}
QLabel#personalEmpty {{ color: {text_muted}; font-size: 11.5px; padding: 6px; }}
QLabel#personalQuote {{ color: {text_body}; padding: 12px 18px; }}
QFrame#personalQuoteBox {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {bg_quote_start}, stop:1 {bg_quote_end});
    border: 1px solid {border_subtle}; border-radius: 14px;
}}
QFrame#personalReminders {{ background: transparent; border: none; }}
QWidget#personalImage {{ background: {bg_subtle}; color: {text_muted}; }}
QWidget#personalImageBar {{ background: transparent; border: none; }}
QWidget#personalImageBar QLabel {{ color: {text_secondary}; }}
QToolButton#personalAction {{
    border: none; border-radius: 9px; background: transparent;
    color: {text_muted}; padding: 3px 8px; font-size: 11px;
}}
QToolButton#personalAction:hover {{ background: {accent_soft}; color: {accent_text}; }}
QToolButton#personalAction:pressed {{ background: {bg_pressed}; }}
QToolButton#personalAction:disabled {{ color: {text_disabled}; }}
QWidget#personalImageBar QToolButton#personalAction {{
    color: {accent_text}; background: {bg_img_btn};
    border-radius: 10px; min-width: 18px; font-size: 12px;
}}
QWidget#personalImageBar QToolButton#personalAction:hover {{ background: {bg_surface}; color: {accent_text_strong}; }}
QWidget#personalImageBar QToolButton#personalAction:disabled {{ color: {text_disabled}; background: {bg_img_btn_disabled}; }}
QFrame#personalTabs {{ background: {bg_tab_track}; border: 1px solid {border_subtle}; border-radius: 12px; }}
QToolButton#personalTab {{
    border: none; border-radius: 9px; background: transparent;
    color: {text_muted}; padding: 3px 12px; font-size: 11px;
}}
QToolButton#personalTab:hover {{ color: {accent_text}; }}
QToolButton#personalTab:checked {{ background: {bg_surface}; color: {accent_text}; font-weight: 600; }}
QFrame#personalDivider {{ background: {border_subtle}; border: none; }}
"""


def build_workbench_stylesheet(theme: str = "light") -> str:
    return _WORKBENCH_TEMPLATE.format(**tokens_for(theme))


def build_stylesheet(theme: str = "light") -> str:
    mode = normalize_theme(theme)
    tokens = tokens_for(mode)
    return platform_stylesheet(_BASE_TEMPLATE.format(**tokens) + "\n" + _WORKBENCH_TEMPLATE.format(**tokens))


STYLE = build_stylesheet("light")
DARK_STYLE = build_stylesheet("dark")
