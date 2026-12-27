from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextCursor
from PySide6.QtWidgets import QApplication

from pynote.main_window import MainWindow
from pynote.store import Store


class FormatPainterCrossPageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="pynote-painter-"))
        self.store = Store(self.root / "notes.db", self.root / "backups", self.root / "assets")
        self.store.ensure_seed()
        book = self.store.list_notebooks()[0]["id"]
        self.section = self.store.create_section(book, "格式刷测试")
        self.page1 = self.store.create_page(
            self.section, "源页面", "<p>alpha beta</p>", "alpha beta", at_top=False
        )
        self.page2 = self.store.create_page(
            self.section, "目标页面", "<p>gamma delta</p>", "gamma delta", at_top=False
        )
        self.window = MainWindow(self.store)
        self.window.show()
        self.window.refresh(section_id=self.section, page_id=self.page1)
        self.editor = self.window.editor

    def tearDown(self) -> None:
        self.window.close()
        self.store.close()

    def _select(self, start: int, length: int) -> None:
        cursor = self.editor.editor.textCursor()
        cursor.setPosition(start)
        cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, length)
        self.editor.editor.setTextCursor(cursor)

    def test_locked_painter_survives_page_switch_and_applies_format(self) -> None:
        self._select(1, 5)
        source_format = QTextCharFormat()
        source_format.setFontWeight(QFont.Bold)
        source_format.setForeground(QColor("#c0392b"))
        self.editor.editor.textCursor().mergeCharFormat(source_format)
        self._select(1, 5)
        self.editor._on_format_painter_double_clicked()
        self.assertTrue(self.editor._format_painter_active)
        self.assertTrue(self.editor._format_painter_locked)

        self.window._load_page(self.page2, select=False, flush=True)
        self.assertTrue(self.editor._format_painter_active)
        self.assertTrue(self.editor._format_painter_locked)
        self.assertTrue(self.editor.btn_format_painter.isChecked())

        self._select(1, 5)
        self.editor._apply_format_painter()
        fmt = self.editor.editor.textCursor().charFormat()
        self.assertEqual(fmt.fontWeight(), QFont.Bold)
        self.assertEqual(fmt.foreground().color().name(), "#c0392b")
        self.assertTrue(self.editor._format_painter_active)
        self.assertTrue(self.editor._format_painter_locked)

    def test_single_use_painter_is_cleared_on_page_switch(self) -> None:
        self._select(1, 5)
        self.editor._arm_format_painter(locked=False)
        self.window._load_page(self.page2, select=False, flush=True)
        self.assertFalse(self.editor._format_painter_active)
        self.assertFalse(self.editor.btn_format_painter.isChecked())


if __name__ == "__main__":
    unittest.main()
