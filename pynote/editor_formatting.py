"""正文格式：字体、字号、样式、列表、对齐、颜色与高亮。"""
from __future__ import annotations

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QBrush, QColor, QFont, QTextCharFormat, QTextCursor, QTextFormat, QTextListFormat
from PySide6.QtWidgets import QColorDialog, QMenu

from .editor_constants import BODY_PT, HIGHLIGHTS, STYLES, TEXT_COLORS
from .icons import swatch_icon
from .theme import UI_FONT
from .todo_shapes import SHAPES


class FormattingMixin:
    """依赖宿主的 editor 控件、主题和工具栏按钮。"""

    def _body_font(self) -> QFont:
        font = QFont(UI_FONT)
        font.setPointSizeF(BODY_PT)
        return font

    def _body_char_format(self) -> QTextCharFormat:
        fmt = QTextCharFormat()
        fmt.setFontFamily(UI_FONT)
        fmt.setFontPointSize(BODY_PT)
        return fmt

    def _merge(self, fmt: QTextCharFormat) -> None:
        self.editor.mergeCurrentCharFormat(fmt)
        self.editor.setFocus()

    def _toggle_bold(self) -> None:
        fmt = QTextCharFormat()
        bold = self.btn_bold.isChecked()
        fmt.setFontWeight(QFont.Bold if bold else QFont.Normal)
        self._merge(fmt)

    def _toggle_italic(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontItalic(self.btn_italic.isChecked())
        self._merge(fmt)

    def _toggle_underline(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontUnderline(self.btn_underline.isChecked())
        self._merge(fmt)

    def shortcut_bold(self) -> None:
        fmt = QTextCharFormat()
        bold = self.editor.currentCharFormat().fontWeight() >= QFont.Bold
        fmt.setFontWeight(QFont.Normal if bold else QFont.Bold)
        self._merge(fmt)

    def shortcut_italic(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontItalic(not self.editor.currentCharFormat().fontItalic())
        self._merge(fmt)

    def shortcut_underline(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontUnderline(not self.editor.currentCharFormat().fontUnderline())
        self._merge(fmt)

    def _toggle_strike(self) -> None:
        fmt = QTextCharFormat()
        fmt.setFontStrikeOut(self.btn_strike.isChecked())
        self._merge(fmt)

    def _on_font_changed(self, font: QFont) -> None:
        if self._syncing or self._loading:
            return
        fmt = QTextCharFormat()
        fmt.setFontFamily(font.family())
        self._merge(fmt)

    def _on_size_activated(self) -> None:
        self._apply_size_text(self.size_combo.currentText())

    def _on_size_edited(self) -> None:
        self._apply_size_text(self.size_combo.currentText())

    def _apply_size_text(self, text: str) -> None:
        if self._syncing:
            return
        try:
            size = float(str(text).replace("pt", "").strip())
        except ValueError:
            return
        if not 6 <= size <= 72:
            return
        fmt = QTextCharFormat()
        fmt.setFontPointSize(size)
        self._merge(fmt)

    def _on_style_selected(self, index: int) -> None:
        name = self.style_combo.itemText(index)
        self._apply_style(name)
        self.editor.setFocus()

    def _apply_style(self, name: str) -> None:
        spec = STYLES.get(name)
        if not spec:
            return
        cursor = self.editor.textCursor()
        blocks = []
        if cursor.hasSelection():
            block = self.editor.document().findBlock(cursor.selectionStart())
            last = cursor.selectionEnd()
            while block.isValid() and block.position() <= last:
                blocks.append(block)
                block = block.next()
        else:
            blocks.append(cursor.block())

        char_fmt = QTextCharFormat()
        char_fmt.setFontPointSize(spec["size"])
        char_fmt.setFontWeight(QFont.Bold if spec["bold"] else QFont.Normal)
        char_fmt.setFontItalic(spec["italic"])
        if spec["family"]:
            char_fmt.setFontFamily(spec["family"])
        elif name == "正文":
            char_fmt.setFontFamily(UI_FONT)
        if name == "引用":
            char_fmt.setForeground(QColor(self.theme.c["dim"]))
        if name == "代码":
            char_fmt.setBackground(QColor(self.theme.c["hover"]))

        cursor.beginEditBlock()
        for block in blocks:
            block_cursor = QTextCursor(block)
            block_cursor.select(QTextCursor.BlockUnderCursor)
            block_cursor.mergeCharFormat(char_fmt)
            block_cursor.setBlockCharFormat(char_fmt)
            block_format = block.blockFormat()
            block_format.setTopMargin(spec["before"])
            block_format.setBottomMargin(spec["after"])
            block_format.setLeftMargin(spec["indent"])
            block_format.setProperty(QTextFormat.UserProperty, "code" if name == "代码" else "")
            block_cursor.setBlockFormat(block_format)
        cursor.endEditBlock()
        self.style_combo.blockSignals(True)
        self.style_combo.setCurrentText(name)
        self.style_combo.blockSignals(False)
        if hasattr(self, "_code_highlighter"):
            self._code_highlighter.rehighlight()

    def _toggle_bullet(self) -> None:
        self._toggle_list(QTextListFormat.ListDisc)

    def _toggle_number(self) -> None:
        self._toggle_list(QTextListFormat.ListDecimal)

    def _toggle_list(self, style) -> None:
        cursor = self.editor.textCursor()
        bullet_styles = (QTextListFormat.ListDisc, QTextListFormat.ListCircle, QTextListFormat.ListSquare)

        def matches(target) -> bool:
            if target is None:
                return False
            target_style = target.format().style()
            return target_style == style or (style == QTextListFormat.ListDisc and target_style in bullet_styles)

        if not cursor.hasSelection():
            current = cursor.currentList()
            if matches(current):
                self._detach_list()
            else:
                list_format = QTextListFormat()
                list_format.setStyle(style)
                list_format.setIndent(max(1, cursor.blockFormat().indent() + 1))
                cursor.createList(list_format)
        else:
            doc = self.editor.document()
            block = doc.findBlock(cursor.selectionStart())
            last = cursor.selectionEnd()
            blocks = []
            while block.isValid() and block.position() <= last:
                blocks.append(block)
                block = block.next()
            if blocks and all(matches(item.textList()) for item in blocks):
                self._detach_list()
            elif blocks:
                list_format = QTextListFormat()
                list_format.setStyle(style)
                list_format.setIndent(max(1, blocks[0].blockFormat().indent() + 1))
                target = QTextCursor(blocks[0]).createList(list_format)
                for item in blocks[1:]:
                    target.add(item)
                target.setFormat(list_format)
        self.editor.setFocus()
        self._sync_format()

    def _detach_list(self) -> None:
        cursor = self.editor.textCursor()
        doc = self.editor.document()
        if cursor.hasSelection():
            block = doc.findBlock(cursor.selectionStart())
            last = cursor.selectionEnd()
        else:
            block = cursor.block()
            last = cursor.position()
        cursor.beginEditBlock()
        while block.isValid() and block.position() <= last:
            block_cursor = QTextCursor(block)
            block_format = block.blockFormat()
            if block_format.objectIndex() >= 0:
                block_format.setObjectIndex(-1)
                block_format.setIndent(0)
                block_cursor.setBlockFormat(block_format)
            block = block.next()
        cursor.endEditBlock()

    def _change_indent(self, delta: int) -> None:
        cursor = self.editor.textCursor()
        current = cursor.currentList()
        if current is not None:
            fmt = current.format()
            fmt.setIndent(max(1, fmt.indent() + delta))
            current.setFormat(fmt)
            self.editor.setFocus()
            return
        doc = self.editor.document()
        if cursor.hasSelection():
            block = doc.findBlock(cursor.selectionStart())
            last = cursor.selectionEnd()
        else:
            block = cursor.block()
            last = cursor.position()
        cursor.beginEditBlock()
        while block.isValid() and block.position() <= last:
            block_format = block.blockFormat()
            block_format.setIndent(max(0, block_format.indent() + delta))
            QTextCursor(block).setBlockFormat(block_format)
            block = block.next()
        cursor.endEditBlock()
        self.editor.setFocus()

    def _set_align(self, alignment) -> None:
        cursor = self.editor.textCursor()
        doc = self.editor.document()
        if cursor.hasSelection():
            block = doc.findBlock(cursor.selectionStart())
            last = cursor.selectionEnd()
        else:
            block = cursor.block()
            last = cursor.position()
        cursor.beginEditBlock()
        while block.isValid() and block.position() <= last:
            block_format = block.blockFormat()
            block_format.setAlignment(alignment)
            QTextCursor(block).setBlockFormat(block_format)
            block = block.next()
        cursor.endEditBlock()
        self.editor.setFocus()
        self._sync_format()

    def clear_format(self) -> None:
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            cursor.select(QTextCursor.BlockUnderCursor)
        start = min(cursor.selectionStart(), cursor.selectionEnd())
        end = max(cursor.selectionStart(), cursor.selectionEnd())
        block = self.editor.document().findBlock(start)
        while block.isValid() and block.position() <= end:
            block_format = block.blockFormat()
            block_format.setProperty(QTextFormat.UserProperty, "")
            QTextCursor(block).setBlockFormat(block_format)
            block = block.next()
        fmt = self._body_char_format()
        cursor.setCharFormat(fmt)
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()
        if hasattr(self, "_code_highlighter"):
            self._code_highlighter.rehighlight()

    # ------------------------------------------------------------------ 颜色
    def _apply_text_color(self, color: str | None) -> None:
        fmt = QTextCharFormat()
        if color is None:
            fmt.setForeground(QBrush(Qt.NoBrush))
            self._last_text_color = self.theme.c["text"]
        else:
            fmt.setForeground(QColor(color))
            self._last_text_color = color
        self._merge(fmt)
        self.btn_text_color.setIcon(
            self.icons.letter_icon("A", self._last_text_color, 18, self.theme.c["text"])
        )

    def _show_text_color_menu(self) -> None:
        menu = QMenu(self)
        for name, color in TEXT_COLORS:
            action = menu.addAction(swatch_icon(color or self.theme.c["text"], 14), name)
            action.triggered.connect(lambda _=False, c=color: self._apply_text_color(c))
        menu.addSeparator()
        custom = menu.addAction("更多颜色…")
        custom.triggered.connect(self._choose_text_color)
        menu.exec(self.btn_text_color.mapToGlobal(QPoint(0, self.btn_text_color.height() + 2)))

    def _choose_text_color(self) -> None:
        color = QColorDialog.getColor(QColor(self._last_text_color), self, "文字颜色")
        if color.isValid():
            self._apply_text_color(color.name())

    def _apply_highlight(self, color: str | None) -> None:
        fmt = QTextCharFormat()
        if color is None:
            fmt.setBackground(QBrush(Qt.NoBrush))
            self._merge(fmt)
        else:
            fmt.setBackground(QColor(color))
            self._merge(fmt)
            self._last_highlight = color
        self.btn_highlight.setIcon(
            self.icons.marker_icon(self._last_highlight, 18, self.theme.c["text"])
        )

    def _show_highlight_menu(self) -> None:
        menu = QMenu(self)
        for name, color in HIGHLIGHTS:
            action = menu.addAction(swatch_icon(color or "#ffffff", 14, none=color is None), name)
            action.triggered.connect(lambda _=False, c=color: self._apply_highlight(c))
        menu.exec(self.btn_highlight.mapToGlobal(QPoint(0, self.btn_highlight.height() + 2)))

    def _show_toolbar_menu(self) -> None:
        menu = QMenu(self)
        menu.addAction("清除格式", self.clear_format)
        menu.addAction("插入当前日期", self.insert_date).setShortcut("Alt+Shift+D")
        menu.addAction("插入附件…", self._insert_attachment)
        menu.addAction("插入文本标注…", self._insert_textbox)
        menu.addAction("插入提示框 / Callout…", self._insert_callout)
        menu.addAction("插入公式…", self._insert_formula)
        self.add_table_menu(menu)
        shape_menu = menu.addMenu("待办标识形状")
        for shape in SHAPES:
            action = shape_menu.addAction(f"{shape.empty}   {shape.name}")
            action.setCheckable(True)
            action.setChecked(shape.key == self._todo_shape.key)
            action.triggered.connect(lambda _=False, key=shape.key: self._choose_todo_shape(key))
        menu.addAction("把本页待办改成当前形状", self._convert_page_todos)
        menu.exec(self.btn_toolbar_more.mapToGlobal(QPoint(0, self.btn_toolbar_more.height() + 2)))

    def _apply_markdown_shortcut(self, marker: str) -> None:
        styles = {"#": "标题 1", "##": "标题 2", "###": "标题 3", ">": "引用"}
        if marker in styles:
            self._apply_style(styles[marker])
        elif marker == "-":
            self._toggle_bullet()
        elif marker == "1.":
            self._toggle_number()
        self.editor.setFocus()

    def _show_slash_menu(self) -> None:
        menu = QMenu(self)
        entries = [
            ("标题 1", lambda: self._apply_style("标题 1")),
            ("标题 2", lambda: self._apply_style("标题 2")),
            ("标题 3", lambda: self._apply_style("标题 3")),
            ("正文", lambda: self._apply_style("正文")),
            (None, None),
            ("项目符号", lambda: self._toggle_bullet()),
            ("编号列表", lambda: self._toggle_number()),
            ("待办清单", lambda: self.local_commands.trigger("todo.insert")),
            ("引用", lambda: self._apply_style("引用")),
            ("代码块", lambda: self._apply_style("代码")),
            (None, None),
            ("插入链接", lambda: self.local_commands.trigger("insert.link")),
            ("插入图片", lambda: self.local_commands.trigger("insert.image")),
            ("插入附件", lambda: self.local_commands.trigger("insert.attachment")),
            ("插入表格", lambda: self.local_commands.trigger("insert.table")),
            ("插入分割线", lambda: self.local_commands.trigger("insert.divider")),
            ("插入文本标注", lambda: self.local_commands.trigger("insert.textbox")),
            ("插入提示框", lambda: self.local_commands.trigger("insert.callout")),
            ("插入公式", lambda: self.local_commands.trigger("insert.formula")),
        ]
        for label, handler in entries:
            if label is None:
                menu.addSeparator()
                continue
            action = menu.addAction(label)
            action.triggered.connect(lambda _=False, fn=handler: fn())
        position = self.editor.mapToGlobal(self.editor.cursorRect().bottomLeft())
        menu.exec(position)
        self.editor.setFocus()
