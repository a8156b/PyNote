from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication

from pynote.main_window import MainWindow
from pynote.store import Store


class PageOpsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-page-ops-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        self.store.ensure_seed()
        self.window = MainWindow(self.store)
        self.window.show()
        self.page_id = self.window.active_page_id
        self.section_id = self.window.active_section_id

    def tearDown(self) -> None:
        self.window.close()
        self.store.close()

    def test_split_page_at_cursor(self) -> None:
        editor = self.window.editor.editor
        editor.setPlainText("第一段\n第二段")
        cursor = editor.textCursor()
        cursor.setPosition(3)
        editor.setTextCursor(cursor)
        before = len(self.store.list_pages(self.section_id))
        self.window.split_current_page()
        pages = self.store.list_pages(self.section_id)
        self.assertEqual(len(pages), before + 1)
        self.assertIn("第一段", self.store.get_page(self.page_id)["text"])
        self.assertNotIn("第二段", self.store.get_page(self.page_id)["text"])
        new_page = next(page for page in pages if page["id"] != self.page_id and "拆分" in page["title"])
        self.assertIn("第二段", new_page["text"])

    def test_merge_next_text_page(self) -> None:
        section = self.store.create_section(self.window.active_notebook_id, "合并测试")
        first = self.store.create_page(section, "首页", "<p>第一页</p>", "第一页", at_top=False)
        second = self.store.create_page(section, "下一页", "<p>第二页</p>", "第二页", at_top=False)
        self.window.refresh(section_id=section, page_id=first)
        with patch("pynote.main_window.confirm", return_value=True):
            self.window.merge_next_page()
        merged = self.store.get_page(first)
        self.assertIn("第一页", merged["text"])
        self.assertIn("第二页", merged["text"])
        self.assertEqual(self.store.get_page(second)["deleted"], 1)


if __name__ == "__main__":
    unittest.main()
