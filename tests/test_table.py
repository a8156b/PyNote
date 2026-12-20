from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtGui import QColor, QTextCursor, QTextLength
from PySide6.QtWidgets import QApplication

from pynote.main_window import MainWindow
from pynote.store import Store


class TableTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-table-test-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        self.store.ensure_seed()
        self.window = MainWindow(self.store)
        self.window.show()
        self.editor = self.window.editor

    def tearDown(self) -> None:
        self.window.close()
        self.store.close()

    def _table_page(self) -> None:
        self.editor.editor.setHtml(
            '<table border="1"><tr><td>A</td><td>B</td></tr>'
            "<tr><td>C</td><td>D</td></tr></table>"
        )
        cursor = self.editor.editor.textCursor()
        cursor.setPosition(1)
        self.editor.editor.setTextCursor(cursor)
        self.app.processEvents()

    def _select_cells(self, start: int, end: int) -> None:
        cursor = self.editor.editor.textCursor()
        cursor.setPosition(start)
        cursor.setPosition(end, QTextCursor.KeepAnchor)
        self.editor.editor.setTextCursor(cursor)
        self.app.processEvents()

    def test_insert_and_delete_rows_columns(self) -> None:
        self._table_page()
        self.editor.table_insert_row_below()
        self.assertEqual(self.editor._current_table()[0].rows(), 3)
        self.editor.table_insert_column_right()
        self.assertEqual(self.editor._current_table()[0].columns(), 3)
        self.editor.table_delete_row()
        self.editor.table_delete_column()
        self.editor.table_delete_column()
        self.editor.table_delete_column()
        cursor = self.editor.editor.textCursor()
        cursor.setPosition(1)
        self.editor.editor.setTextCursor(cursor)
        self.app.processEvents()
        table, _cell, _cursor = self.editor._current_table()
        self.assertEqual(table.rows(), 2)
        self.assertEqual(table.columns(), 1)

    def test_merge_and_split_cells(self) -> None:
        self._table_page()
        self._select_cells(1, 4)
        self.editor.table_merge_selected()
        cursor = self.editor.editor.textCursor()
        cursor.setPosition(1)
        self.editor.editor.setTextCursor(cursor)
        self.app.processEvents()
        table, cell, _ = self.editor._current_table()
        self.assertEqual((cell.rowSpan(), cell.columnSpan()), (1, 2))
        self.editor.table_split_cell()
        cursor = self.editor.editor.textCursor()
        cursor.setPosition(1)
        self.editor.editor.setTextCursor(cursor)
        self.app.processEvents()
        table, cell, _ = self.editor._current_table()
        self.assertEqual((cell.rowSpan(), cell.columnSpan()), (1, 1))

    def test_header_style_and_cell_background(self) -> None:
        self._table_page()
        self.editor.table_header_style()
        table, _cell, _cursor = self.editor._current_table()
        fmt = table.cellAt(0, 0).format()
        self.assertEqual(fmt.background().color().name(), self.window.theme.c["accent_soft"])
        with patch(
            "pynote.editor_table.QColorDialog.getColor",
            return_value=QColor("#ffeeaa"),
        ):
            self.editor.table_cell_background()
        fmt = table.cellAt(0, 0).format()
        self.assertEqual(fmt.background().color().name(), "#ffeeaa")

    def test_column_width(self) -> None:
        self._table_page()
        with patch("pynote.editor_table.QInputDialog.getInt", return_value=(160, True)):
            self.editor.table_set_column_width()
        table, _cell, _cursor = self.editor._current_table()
        widths = table.format().columnWidthConstraints()
        self.assertEqual(len(widths), 2)
        self.assertEqual(widths[0].type(), QTextLength.FixedLength)
        self.assertEqual(int(widths[0].rawValue()), 160)


if __name__ == "__main__":
    unittest.main()
