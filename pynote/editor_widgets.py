"""编辑器底层的文本控件与格式刷按钮。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QUrl, Signal
from PySide6.QtGui import (
    QDesktopServices,
    QImage,
    QPixmap,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import QApplication, QFrame, QTextEdit, QToolButton, QWidget

from .config import ASSET_DIR
from .editor_constants import BODY_PT
from .theme import UI_FONT
from .todo_shapes import marker_info, parse_todo_line, toggle_marker


class NoteTextEdit(QTextEdit):
    """支持：Ctrl+点击打开链接、点击待办打勾、粘贴/拖入图片。"""

    imagePasted = Signal(QImage)
    viewportChanged = Signal()
    mouseReleased = Signal()
    filesDropped = Signal(list)
    markdownRequested = Signal(str)
    slashRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("NoteEditor")
        self.setAcceptRichText(True)
        self.setAcceptDrops(True)
        self.setTabChangesFocus(False)
        self.setMouseTracking(True)
        self.setFrameShape(QFrame.NoFrame)
        self.document().setDocumentMargin(0)
        self.setViewportMargins(0, 6, 0, 34)
        self.setPlaceholderText("开始输入…")

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self.viewportChanged.emit()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        super().mouseReleaseEvent(event)
        self.mouseReleased.emit()

    # ------------------------------------------------------------- 图片资源
    def loadResource(self, resource_type: int, url: QUrl):  # noqa: N802
        if url.scheme() == "asset":
            name = url.path().lstrip("/")
            path = ASSET_DIR / name
            if path.exists():
                if resource_type == QTextDocument.ResourceType.ImageResource:
                    image = QImage(str(path))
                    if not image.isNull():
                        return image
                return str(path)
        return super().loadResource(resource_type, url)

    def insertFromMimeData(self, source) -> None:  # noqa: N802
        if source.hasImage():
            image = source.imageData()
            if isinstance(image, QPixmap):
                image = image.toImage()
            if isinstance(image, QImage) and not image.isNull():
                self.imagePasted.emit(image)
                return
        if source.hasUrls():
            for url in source.urls():
                if url.isLocalFile() and self._is_image_file(url.toLocalFile()):
                    image = QImage(url.toLocalFile())
                    if not image.isNull():
                        self.imagePasted.emit(image)
                        return
        super().insertFromMimeData(source)

    def canInsertFromMimeData(self, source) -> bool:  # noqa: N802
        return source.hasImage() or super().canInsertFromMimeData(source)

    def dropEvent(self, event) -> None:  # noqa: N802
        if event.mimeData().hasUrls():
            handled = False
            files: list[str] = []
            for url in event.mimeData().urls():
                if not url.isLocalFile():
                    continue
                path = url.toLocalFile()
                if self._is_image_file(path):
                    image = QImage(path)
                    if not image.isNull():
                        self.imagePasted.emit(image)
                        handled = True
                else:
                    files.append(path)
            if files:
                self.filesDropped.emit(files)
                handled = True
            if handled:
                event.acceptProposedAction()
                return
        super().dropEvent(event)

    @staticmethod
    def _is_image_file(path: str) -> bool:
        return Path(path).suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp"}

    # ------------------------------------------------------------- 鼠标交互
    def _checkbox_at(self, pos) -> tuple[QTextCursor, str] | None:
        cursor = self.cursorForPosition(pos)
        position = cursor.position()
        doc = self.document()
        for p in (position, position - 1):
            if 0 <= p < doc.characterCount() - 1:
                probe = QTextCursor(doc)
                probe.setPosition(p)
                probe.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor)
                char = probe.selectedText()
                if marker_info(char) is not None:
                    return probe, char
        return None

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            if event.modifiers() & Qt.ControlModifier:
                anchor = self.anchorAt(event.pos())
                if anchor:
                    QDesktopServices.openUrl(QUrl(anchor))
                    return
            hit = self._checkbox_at(event.pos())
            if hit and not event.modifiers():
                cursor, char = hit
                cursor.insertText(toggle_marker(char))
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        super().mouseMoveEvent(event)
        if self.anchorAt(event.pos()):
            self.viewport().setCursor(Qt.PointingHandCursor)
        else:
            self.viewport().setCursor(Qt.IBeamCursor)

    # ------------------------------------------------------------- 键盘交互
    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Slash and event.modifiers() == Qt.NoModifier:
            cursor = self.textCursor()
            if not cursor.hasSelection() and cursor.atBlockStart() and not cursor.block().text().strip():
                self.slashRequested.emit()
                event.accept()
                return
        if event.key() == Qt.Key_Space and event.modifiers() == Qt.NoModifier:
            cursor = self.textCursor()
            block_text = cursor.block().text()
            if cursor.atBlockEnd() and block_text in {"#", "##", "###", "-", "1.", ">"}:
                edit = self.textCursor()
                edit.movePosition(QTextCursor.StartOfBlock)
                edit.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                edit.removeSelectedText()
                self.setCurrentCharFormat(self.currentCharFormat())
                self.markdownRequested.emit(block_text)
                event.accept()
                return
        if event.key() == Qt.Key_V and event.modifiers() == (Qt.ControlModifier | Qt.ShiftModifier):
            text = QApplication.clipboard().text()
            if text:
                self.textCursor().insertText(text)
                return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            cursor = self.textCursor()
            block_text = cursor.block().text()
            parsed = parse_todo_line(block_text)
            if parsed is not None and block_text.strip() in (parsed[0].empty, parsed[0].checked):
                cursor.beginEditBlock()
                cursor.movePosition(QTextCursor.StartOfBlock)
                cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
                cursor.removeSelectedText()
                cursor.endEditBlock()
                return
            if parsed is not None and cursor.atBlockEnd():
                cursor.beginEditBlock()
                cursor.insertBlock()
                marker_fmt = QTextCharFormat()
                marker_fmt.setFontFamily(UI_FONT)
                marker_fmt.setFontPointSize(BODY_PT)
                cursor.insertText(f"{parsed[0].empty} ", marker_fmt)
                body_fmt = QTextCharFormat()
                body_fmt.setFontFamily(UI_FONT)
                body_fmt.setFontPointSize(BODY_PT)
                cursor.setCharFormat(body_fmt)
                cursor.endEditBlock()
                return
        if event.key() == Qt.Key_Tab:
            cursor = self.textCursor()
            if cursor.currentTable() is not None:
                super().keyPressEvent(event)
                return
            if cursor.currentList():
                self._change_list_indent(1)
            else:
                cursor.insertText("    ")
            return
        if event.key() == Qt.Key_Backtab:
            cursor = self.textCursor()
            if cursor.currentTable() is not None:
                super().keyPressEvent(event)
                return
            if cursor.currentList():
                self._change_list_indent(-1)
            else:
                block = cursor.block()
                text = block.text()
                stripped = text.rstrip()
                if stripped.endswith("    "):
                    pos = cursor.position() - (len(text) - len(stripped)) - 4
                    if pos >= block.position():
                        cursor.setPosition(pos)
                        cursor.setPosition(pos + 4, QTextCursor.KeepAnchor)
                        cursor.removeSelectedText()
            return
        super().keyPressEvent(event)

    def _change_list_indent(self, delta: int) -> None:
        cursor = self.textCursor()
        current = cursor.currentList()
        if not current:
            return
        fmt = current.format()
        fmt.setIndent(max(1, fmt.indent() + delta))
        current.setFormat(fmt)


class FormatPainterButton(QToolButton):
    """格式刷按钮：单击一次，双击锁定连续套用。"""

    doubleClicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._suppress_click = False

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._suppress_click = False
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self._suppress_click = True
            self.setDown(False)
            self.setChecked(True)
            self.doubleClicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if self._suppress_click and event.button() == Qt.LeftButton:
            self._suppress_click = False
            self.setDown(False)
            event.accept()
            return
        super().mouseReleaseEvent(event)
