"""表格增强：增删行列、合并/拆分、列宽、表头和单元格背景。"""
from __future__ import annotations

from PySide6.QtGui import QColor, QFont, QTextCharFormat, QTextLength
from PySide6.QtWidgets import QColorDialog, QInputDialog


class TableMixin:
    """依赖宿主的 editor 和主题。"""

    def _current_table(self):
        cursor = self.editor.textCursor()
        table = cursor.currentTable()
        if table is None:
            return None, None, cursor
        return table, table.cellAt(cursor), cursor

    def _in_table(self) -> bool:
        return self.editor.textCursor().currentTable() is not None

    def _focus_table_cell(self, table, row: int, column: int) -> None:
        if table is None or table.rows() <= 0 or table.columns() <= 0:
            return
        cell = table.cellAt(
            max(0, min(int(row), table.rows() - 1)),
            max(0, min(int(column), table.columns() - 1)),
        )
        self.editor.setTextCursor(cell.firstCursorPosition())
        self.editor.setFocus()

    def _selected_table_cells(self, table, cell, cursor):
        selected = cursor.selectedTableCells()
        if selected and len(selected) >= 4 and selected[0] >= 0:
            first_row, row_count, first_column, column_count = selected
            return (
                int(first_row),
                int(first_column),
                max(1, int(row_count)),
                max(1, int(column_count)),
            )
        return int(cell.row()), int(cell.column()), max(1, int(cell.rowSpan())), max(1, int(cell.columnSpan()))

    def table_insert_row_above(self) -> None:
        table, cell, _cursor = self._current_table()
        if table is not None:
            row = cell.row()
            column = cell.column()
            table.insertRows(row, 1)
            self._focus_table_cell(table, row, column)

    def table_insert_row_below(self) -> None:
        table, cell, _cursor = self._current_table()
        if table is not None:
            row = cell.row() + cell.rowSpan()
            column = cell.column()
            table.insertRows(row, 1)
            self._focus_table_cell(table, row, column)

    def table_delete_row(self) -> None:
        table, cell, _cursor = self._current_table()
        if table is not None and table.rows() > 1:
            row = cell.row()
            column = cell.column()
            table.removeRows(row, 1)
            self._focus_table_cell(table, row, column)

    def table_insert_column_left(self) -> None:
        table, cell, _cursor = self._current_table()
        if table is not None:
            column = cell.column()
            row = cell.row()
            table.insertColumns(column, 1)
            self._focus_table_cell(table, row, column)

    def table_insert_column_right(self) -> None:
        table, cell, _cursor = self._current_table()
        if table is not None:
            column = cell.column() + cell.columnSpan()
            row = cell.row()
            table.insertColumns(column, 1)
            self._focus_table_cell(table, row, column)

    def table_delete_column(self) -> None:
        table, cell, _cursor = self._current_table()
        if table is not None and table.columns() > 1:
            row = cell.row()
            column = cell.column()
            table.removeColumns(column, 1)
            self._focus_table_cell(table, row, column)

    def table_merge_selected(self) -> None:
        table, cell, cursor = self._current_table()
        if table is None:
            return
        row, column, row_span, column_span = self._selected_table_cells(table, cell, cursor)
        if row_span > 1 or column_span > 1:
            table.mergeCells(row, column, row_span, column_span)
            self.editor.setFocus()

    def table_split_cell(self) -> None:
        table, cell, _cursor = self._current_table()
        if table is None:
            return
        row_span = max(1, int(cell.rowSpan()))
        column_span = max(1, int(cell.columnSpan()))
        if row_span > 1 or column_span > 1:
            table.splitCell(cell.row(), cell.column(), 1, 1)
            self.editor.setFocus()

    def table_set_column_width(self) -> None:
        table, cell, _cursor = self._current_table()
        if table is None:
            return
        column = cell.column()
        widths = list(table.format().columnWidthConstraints())
        current = 100
        if column < len(widths) and widths[column].type() == QTextLength.FixedLength:
            current = int(widths[column].rawValue())
        width, accepted = QInputDialog.getInt(
            self,
            "设置列宽",
            f"第 {column + 1} 列宽度（像素）",
            current,
            30,
            1200,
            10,
        )
        if not accepted:
            return
        if len(widths) != table.columns():
            equal = 100.0 / max(1, table.columns())
            widths = [
                QTextLength(QTextLength.PercentageLength, equal)
                for _ in range(table.columns())
            ]
        widths[column] = QTextLength(QTextLength.FixedLength, int(width))
        fmt = table.format()
        fmt.setColumnWidthConstraints(widths)
        table.setFormat(fmt)
        self.editor.setFocus()

    def _set_cell_format(self, cell, fmt: QTextCharFormat) -> None:
        cell.setFormat(fmt)

    def table_header_style(self) -> None:
        table, _cell, _cursor = self._current_table()
        if table is None:
            return
        fmt = QTextCharFormat()
        fmt.setBackground(QColor(self.theme.c["accent_soft"]))
        fmt.setForeground(QColor(self.theme.c["text"]))
        fmt.setFontWeight(QFont.Bold)
        for column in range(table.columns()):
            self._set_cell_format(table.cellAt(0, column), fmt)
        self.editor.setFocus()

    def table_cell_background(self) -> None:
        table, cell, cursor = self._current_table()
        if table is None:
            return
        color = QColorDialog.getColor(
            QColor(self.theme.c["accent_soft"]), self, "单元格背景"
        )
        if not color.isValid():
            return
        row, column, row_span, column_span = self._selected_table_cells(table, cell, cursor)
        fmt = QTextCharFormat()
        fmt.setBackground(color)
        for r in range(row, min(table.rows(), row + row_span)):
            for c in range(column, min(table.columns(), column + column_span)):
                self._set_cell_format(table.cellAt(r, c), fmt)
        self.editor.setFocus()

    def add_table_menu(self, menu) -> None:
        table_menu = menu.addMenu("表格")
        for label, handler in (
            ("在上方插入行", self.table_insert_row_above),
            ("在下方插入行", self.table_insert_row_below),
            ("删除当前行", self.table_delete_row),
            ("在左侧插入列", self.table_insert_column_left),
            ("在右侧插入列", self.table_insert_column_right),
            ("删除当前列", self.table_delete_column),
            (None, None),
            ("合并选中单元格", self.table_merge_selected),
            ("拆分当前单元格", self.table_split_cell),
            (None, None),
            ("设置当前列宽…", self.table_set_column_width),
            ("表头样式", self.table_header_style),
            ("当前单元格背景…", self.table_cell_background),
        ):
            if label is None:
                table_menu.addSeparator()
                continue
            action = table_menu.addAction(label, handler)
            action.setEnabled(self._in_table())
