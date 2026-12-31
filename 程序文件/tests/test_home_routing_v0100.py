"""Workbench home routes."""

from PySide6.QtWidgets import QApplication

from qingjian.app import Window
from qingjian.workbench import TOOL_ITEMS


def pump():
    for _ in range(4):
        QApplication.processEvents()


def test_home_all_tools_resets_previous_category_and_search(tmp_path):
    window = Window(start_home=True, data_path=tmp_path / "profile.json")
    try:
        window.show()
        assert window.home_page.content.itemAt(0).widget() is window.home_page.hero_frame
        assert window.home_page.content.itemAt(1).widget() is window.home_page.quick_section
        assert window.home_page.content.itemAt(2).widget() is window.home_page.history_section
        assert window.home_page.content.itemAt(3).widget() is window.home_page.personal_panel
        window.open_tool_group("table")
        window.catalog_page.search_edit.setText("核查")
        assert len(window.catalog_page.visible_modes) < len(TOOL_ITEMS)
        window.show_surface("home")
        window.home_page.catalog_button.click()
        pump()
        assert window.content_stack.currentWidget() is window.catalog_page
        assert window.catalog_page.current_group == "all"
        assert window.catalog_page.search_edit.text() == ""
        assert set(window.catalog_page.visible_modes) == set(TOOL_ITEMS)
        assert window.worker is None
    finally:
        window.close()
        window.deleteLater()
        pump()
