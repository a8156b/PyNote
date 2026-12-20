"""格式刷交互：单击一次、双击锁定连续套用。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QTextBlockFormat, QTextCharFormat, QTextCursor, QTextFormat
from PySide6.QtWidgets import QToolTip


class FormatPainterMixin:
    """依赖宿主的 editor / btn_format_painter / _format_painter_* 状态。"""

    def _on_format_painter_clicked(self) -> None:
        if self.btn_format_painter.isChecked():
            self._arm_format_painter(locked=False)
        else:
            self._disarm_format_painter()

    def _on_format_painter_double_clicked(self) -> None:
        if self.current_page is None:
            self.btn_format_painter.setChecked(False)
            return
        if self._ink_mode:
            self._exit_ink_mode()
        if self._format_painter_active:
            self._format_painter_locked = True
            self.btn_format_painter.setChecked(True)
            self._show_format_painter_hint()
        else:
            self._arm_format_painter(locked=True)

    def _show_format_painter_hint(self, popup: bool = True) -> None:
        if self._format_painter_locked:
            self.btn_format_painter.setToolTip("格式刷已锁定：连续套用，Esc 退出")
            message = "格式刷已锁定：可连续套用，Esc 退出"
        else:
            self.btn_format_painter.setToolTip("格式刷已启用：拖选目标文字，Esc 取消")
            message = "格式刷：拖选目标文字，Esc 取消"
        self.editor.viewport().setCursor(Qt.CrossCursor)
        if popup:
            QToolTip.showText(
                self.editor.mapToGlobal(self.editor.rect().center()),
                message,
                self.editor,
            )

    def _toggle_format_painter(self) -> None:
        if self._format_painter_active:
            self._disarm_format_painter()
        else:
            self.btn_format_painter.setChecked(True)
            self._arm_format_painter()

    def _arm_format_painter(self, locked: bool = False) -> None:
        if self.current_page is None:
            self.btn_format_painter.setChecked(False)
            return
        if self._ink_mode:
            self._exit_ink_mode()
        cursor = self.editor.textCursor()
        document = self.editor.document()
        if cursor.hasSelection():
            position = min(cursor.selectionStart(), cursor.selectionEnd())
            source = QTextCursor(document)
            source.setPosition(position)
            source.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1)
            char_format = QTextCharFormat(source.charFormat())
            block = document.findBlock(position)
        else:
            char_format = QTextCharFormat(cursor.charFormat())
            block = cursor.block()
        char_format.setAnchor(False)
        char_format.setAnchorHref("")
        char_format.setObjectType(QTextFormat.NoObject)
        self._format_painter_char = char_format
        self._format_painter_block = QTextBlockFormat(block.blockFormat()) if block.isValid() else QTextBlockFormat()
        self._format_painter_active = True
        self._format_painter_locked = locked
        self.btn_format_painter.setChecked(True)
        self._show_format_painter_hint()

    def _disarm_format_painter(self) -> None:
        self._format_painter_active = False
        self._format_painter_locked = False
        if hasattr(self, "btn_format_painter"):
            self.btn_format_painter.setChecked(False)
            self.btn_format_painter.setToolTip(
                "格式刷 (Ctrl+Shift+C)：单击套用一次，双击锁定连续套用"
            )
        if hasattr(self, "editor"):
            self.editor.viewport().setCursor(Qt.IBeamCursor)

    def _on_editor_mouse_released(self) -> None:
        if self._format_painter_active:
            self._apply_format_painter()

    def _apply_format_painter(self) -> None:
        if not self._format_painter_active:
            return
        target = self.editor.textCursor()
        if not target.hasSelection():
            target.select(QTextCursor.WordUnderCursor)
        if not target.hasSelection():
            QTextCursor(target.block()).setBlockFormat(self._format_painter_block)
            self.editor.setTextCursor(target)
            self.editor.setCurrentCharFormat(self._format_painter_char)
            self._sync_format()
            self.changed.emit()
            self._finish_format_painter_application()
            return
        target.beginEditBlock()
        target.setCharFormat(self._format_painter_char)
        start = min(target.selectionStart(), target.selectionEnd())
        end = max(target.selectionStart(), target.selectionEnd())
        document = self.editor.document()
        block = document.findBlock(start)
        while block.isValid() and block.position() < end:
            QTextCursor(block).setBlockFormat(self._format_painter_block)
            block = block.next()
        target.endEditBlock()
        self.editor.setTextCursor(target)
        self._sync_format()
        self.changed.emit()
        self._finish_format_painter_application()

    def _finish_format_painter_application(self) -> None:
        if self._format_painter_locked:
            self._format_painter_active = True
            self.btn_format_painter.setChecked(True)
            self._show_format_painter_hint(popup=False)
        else:
            self._disarm_format_painter()
        self.editor.setFocus()

