"""正文插入：待办、链接、图片、表格、分割线和日期。"""
from __future__ import annotations

import uuid
from pathlib import Path

from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextFrameFormat,
    QTextLength,
    QTextTableFormat,
)
from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMenu, QMessageBox

from .config import ASSET_DIR, ensure_dirs
from . import asset_codec
from .dialogs import AttachmentDialog, InsertLinkDialog, InsertTableDialog
from .editor_constants import BODY_PT, MAX_IMAGE_H, MAX_IMAGE_W
from .formula import render_formula_png
from .theme import UI_FONT
from .todo_shapes import SHAPES, TodoShape, get_shape, parse_todo_line
from .utils import escape_html


class InsertMixin:
    """依赖宿主的 editor、ink_overlay、主题和当前页状态。"""

    def _insert_todo(self) -> None:
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        if cursor.hasSelection():
            cursor.removeSelectedText()
        if cursor.block().text().strip():
            cursor.insertBlock()
        marker_fmt = QTextCharFormat()
        marker_fmt.setFontFamily(UI_FONT)
        marker_fmt.setFontPointSize(BODY_PT)
        cursor.insertText(f"{self._todo_shape.empty} ", marker_fmt)
        cursor.setCharFormat(self._body_char_format())
        cursor.endEditBlock()
        self.editor.setFocus()

    def insert_checklist(self) -> None:
        self._insert_todo()

    def set_todo_shape(self, key: str) -> None:
        shape = get_shape(key)
        self._todo_shape = shape
        text = f"待办清单 (Ctrl+Shift+T) · 当前：{shape.name}"
        self.btn_check.setToolTip(text)
        self.btn_check_menu.setToolTip(f"待办标识形状：{shape.name}（选中文字时选择可直接转换）")

    def _show_todo_shape_menu(self) -> None:
        menu = QMenu(self)
        for shape in SHAPES:
            action = menu.addAction(f"{shape.empty}   {shape.name}")
            action.setCheckable(True)
            action.setChecked(shape.key == self._todo_shape.key)
            action.triggered.connect(lambda _=False, key=shape.key: self._choose_todo_shape(key))
        menu.exec(self.btn_check_menu.mapToGlobal(QPoint(0, self.btn_check_menu.height() + 2)))

    def _choose_todo_shape(self, key: str) -> None:
        self.set_todo_shape(key)
        self._convert_selected_todos(self._todo_shape)
        self.todoShapeChanged.emit(key)

    def _convert_selected_todos(self, shape: TodoShape) -> int:
        """把选中范围内的待办标记改成指定形状，保留完成状态。"""
        cursor = self.editor.textCursor()
        if not cursor.hasSelection():
            return 0
        document = self.editor.document()
        block = document.findBlock(cursor.selectionStart())
        last = cursor.selectionEnd()
        converted = 0
        cursor.beginEditBlock()
        while block.isValid() and block.position() <= last:
            parsed = parse_todo_line(block.text())
            if parsed is not None:
                old_shape, checked, _rest = parsed
                new_marker = shape.checked if checked else shape.empty
                if block.text()[0] != new_marker:
                    marker_cursor = QTextCursor(block)
                    marker_cursor.setPosition(block.position())
                    marker_cursor.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor)
                    marker_format = marker_cursor.charFormat()
                    marker_cursor.insertText(new_marker, marker_format)
                    converted += 1
            block = block.next()
        cursor.endEditBlock()
        if converted:
            self.editor.setFocus()
        return converted

    def _convert_page_todos(self) -> None:
        cursor = self.editor.textCursor()
        saved = cursor.position()
        select_all = QTextCursor(self.editor.document())
        select_all.select(QTextCursor.Document)
        self.editor.setTextCursor(select_all)
        self._convert_selected_todos(self._todo_shape)
        restored = self.editor.textCursor()
        restored.setPosition(min(saved, self.editor.document().characterCount() - 1))
        self.editor.setTextCursor(restored)
        self.editor.setFocus()

    def insert_link(self) -> None:
        self._insert_link()

    def highlight_default(self) -> None:
        self._apply_highlight(self._last_highlight)

    def _insert_link(self) -> None:
        cursor = self.editor.textCursor()
        selected = cursor.selectedText().replace("\u2029", " ").strip()
        dialog = InsertLinkDialog(self, selected)
        if dialog.exec() != QDialog.Accepted:
            return
        label, url = dialog.value()
        if not url or not label:
            return
        base_format = QTextCharFormat(cursor.charFormat())
        fmt = QTextCharFormat()
        fmt.setAnchor(True)
        fmt.setAnchorHref(url)
        fmt.setForeground(QColor(self.theme.c["accent"]))
        fmt.setFontUnderline(True)
        if cursor.hasSelection():
            cursor.mergeCharFormat(fmt)
        else:
            cursor.insertText(label, fmt)
        base_format.setAnchor(False)
        base_format.setAnchorHref("")
        self.editor.setTextCursor(cursor)
        self.editor.setCurrentCharFormat(base_format)
        self.editor.setFocus()

    def _insert_image(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self, "插入图片", "", "图片文件 (*.png *.jpg *.jpeg *.gif *.bmp *.webp);;所有文件 (*.*)"
        )
        for index, path in enumerate(paths):
            image = QImage(path)
            if not image.isNull():
                self._insert_qimage(image, offset=index * 24)

    def _insert_attachment(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "插入附件",
            "",
            "所有文件 (*.*)",
        )
        if paths:
            self._insert_attachments(paths)

    def _insert_attachments(self, paths: list[str]) -> None:
        if self.current_page is None:
            return
        existing = [path for path in paths if Path(path).is_file()]
        if not existing:
            return
        dialog = AttachmentDialog(self, existing)
        if dialog.exec() != QDialog.Accepted:
            return
        copy_to_library = dialog.copy_to_library()
        ensure_dirs()
        viewport = self.editor.viewport()
        scroll_x, scroll_y = self.ink_overlay.scroll_offset()
        card_width = min(310, max(180, viewport.width() - 18))
        content_height = max(viewport.height(), self.editor.document().size().height())
        for index, source in enumerate(existing):
            path = Path(source)
            asset = ""
            external = ""
            if copy_to_library:
                asset = f"{uuid.uuid4().hex}{path.suffix.lower()}"
                try:
                    asset_codec.copy_file(path, asset)
                except OSError as error:
                    QMessageBox.warning(self, "附件插入失败", f"无法复制文件：\n{path}\n\n{error}")
                    continue
            else:
                external = str(path.resolve())
            x = max(0, min(scroll_x + 24 + index * 18, viewport.width() - card_width))
            y = max(0, min(scroll_y + 40 + index * 18, content_height - 76))
            self.ink_overlay.add_file(
                name=path.name,
                asset=asset,
                path=external,
                size=path.stat().st_size,
                width=card_width,
                height=76,
                x=x,
                y=y,
            )
        self._sync_canvas_view()
        self.editor.setFocus()

    def insert_drawing(self) -> None:
        self.toggle_ink_mode()

    def _insert_textbox(self) -> None:
        text, accepted = QInputDialog.getMultiLineText(
            self, "插入文本标注", "标注内容", "在这里输入标注"
        )
        if not accepted:
            return
        text = str(text or "").strip()
        if not text:
            return
        viewport = self.editor.viewport()
        scroll_x, scroll_y = self.ink_overlay.scroll_offset()
        width = min(300, max(160, viewport.width() - 18))
        x = max(0, min(scroll_x + 24, viewport.width() - width))
        y = max(0, scroll_y + 40)
        self.ink_overlay.add_text(text, width=width, height=90, x=x, y=y)
        self._sync_canvas_view()
        self.editor.setFocus()

    def _insert_callout(self) -> None:
        text, accepted = QInputDialog.getMultiLineText(
            self, "插入提示框", "提示内容", "在这里填写提示内容"
        )
        if not accepted:
            return
        text = str(text or "").strip()
        if not text:
            return
        cursor = self.editor.textCursor()
        if cursor.block().text().strip():
            cursor.insertBlock()
        background = self.theme.c["accent_soft"]
        border = self.theme.c["accent"]
        text_html = escape_html(text).replace("\n", "<br>")
        cursor.insertHtml(
            f'<p style="background-color:{background}; border-left:4px solid {border}; '
            f'padding:8px 12px; margin:8px 0;"><b>提示</b><br>{text_html}</p>'
        )
        self.editor.setTextCursor(cursor)
        self.editor.setFocus()

    def _insert_formula(self) -> None:
        source, accepted = QInputDialog.getText(
            self, "插入公式", "输入 LaTeX 公式（由 matplotlib mathtext 排版）", text="E = mc^2"
        )
        if not accepted or not str(source or "").strip():
            return
        try:
            data = render_formula_png(source, self.theme.c["text"])
            image = QImage.fromData(data, "PNG")
            if image.isNull():
                raise ValueError("无法生成公式图片")
            image.setDevicePixelRatio(2.0)
            self._insert_qimage(image, max_width=min(MAX_IMAGE_W, 620))
        except Exception as error:
            QMessageBox.warning(self, "公式错误", f"无法排版这个公式：\n{error}")
            return
        self._sync_canvas_view()
        self.editor.setFocus()

    def _insert_qimage(self, image: QImage, max_width: int = MAX_IMAGE_W, offset: int = 0) -> None:
        if self.current_page is None:
            return
        ensure_dirs()
        viewport = self.editor.viewport()
        max_width = min(max_width, max(240, viewport.width() - 18))
        name = f"{uuid.uuid4().hex}.png"
        if not asset_codec.save_image(name, image):
            return
        ratio = image.devicePixelRatio() or 1.0
        width, height = image.width() / ratio, image.height() / ratio
        if width <= 0 or height <= 0:
            return
        scale = min(1.0, max_width / width, MAX_IMAGE_H / height)
        display_w = max(24, int(width * scale))
        display_h = max(24, int(height * scale))

        scroll_x, scroll_y = self.ink_overlay.scroll_offset()
        cursor_rect = self.editor.cursorRect(self.editor.textCursor())
        if viewport.rect().adjusted(8, 8, -8, -8).intersects(cursor_rect):
            x = cursor_rect.x() + scroll_x + 6
            y = cursor_rect.y() + scroll_y + 6
        else:
            x = scroll_x + 24
            y = scroll_y + 40
        x += offset
        y += offset
        x = max(0, min(x, viewport.width() - display_w))
        content_height = max(viewport.height(), self.editor.document().size().height())
        y = max(0, min(y, content_height - display_h))
        self.ink_overlay.add_image(name, display_w, display_h, x, y)
        self._sync_canvas_view()
        self.editor.setFocus()

    def _migrate_inline_images(self) -> int:
        """把旧版本正文里的图片迁移成可拖动的浮动对象。"""
        document = self.editor.document()
        scroll_x, scroll_y = self.ink_overlay.scroll_offset()
        existing = {str(item.get("name")) for item in self.ink_overlay.objects}
        records: list[tuple[int, dict]] = []
        block = document.begin()
        while block.isValid():
            iterator = block.begin()
            while not iterator.atEnd():
                fragment = iterator.fragment()
                if fragment.isValid():
                    fmt = fragment.charFormat()
                    if fmt.isImageFormat():
                        image_fmt = fmt.toImageFormat()
                        name = image_fmt.name()
                        if name.startswith("asset:"):
                            asset = name[6:]
                            path = ASSET_DIR / asset
                            if path.exists():
                                block_rect = document.documentLayout().blockBoundingRect(
                                    document.findBlock(fragment.position())
                                )
                                image = asset_codec.load_image(asset)
                                width = float(image_fmt.width() or (image.width() if not image.isNull() else 120))
                                height = float(image_fmt.height() or (image.height() if not image.isNull() else 80))
                                width = max(24.0, width)
                                height = max(24.0, height)
                                data = {
                                    "id": uuid.uuid4().hex,
                                    "name": asset,
                                    "x": max(0.0, block_rect.x() + scroll_x),
                                    "y": max(0.0, block_rect.y() + scroll_y),
                                    "w": width,
                                    "h": height,
                                }
                                records.append(
                                    (fragment.position(), document.findBlock(fragment.position()).position(), data)
                                )
                iterator += 1
            block = block.next()

        added = 0
        if records:
            # 给原本只放图片的段落保留同样高度，图片移出后下方文字不会被盖住。
            spacer_blocks: dict[int, float] = {}
            for _position, block_position, data in records:
                spacer_blocks[block_position] = max(spacer_blocks.get(block_position, 0), data["h"])
            for block_position, height in spacer_blocks.items():
                block = document.findBlock(block_position)
                if block.isValid() and block.text().strip() == "\ufffc":
                    block_format = block.blockFormat()
                    block_format.setLineHeight(height + 8, QTextBlockFormat.FixedHeight.value)
                    setter = QTextCursor(block)
                    setter.setBlockFormat(block_format)

            cursor = QTextCursor(document)
            cursor.beginEditBlock()
            for position, _block_position, _data in reversed(records):
                cutter = QTextCursor(document)
                cutter.setPosition(position)
                cutter.movePosition(QTextCursor.Right, QTextCursor.KeepAnchor, 1)
                cutter.removeSelectedText()
            cursor.endEditBlock()
            new_objects = []
            for _position, _block_position, data in records:
                if data["name"] not in existing:
                    new_objects.append(data)
                    existing.add(data["name"])
                    added += 1
            if new_objects:
                self.ink_overlay.add_objects(new_objects)
        return added

    def _insert_table(self) -> None:
        dialog = InsertTableDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        rows, cols = dialog.value()
        cursor = self.editor.textCursor()
        table_format = QTextTableFormat()
        table_format.setBorder(1)
        table_format.setBorderBrush(QColor(self.theme.c["border_strong"]))
        table_format.setBorderStyle(QTextFrameFormat.BorderStyle_Solid)
        table_format.setCellPadding(6)
        table_format.setCellSpacing(0)
        table_format.setWidth(QTextLength(QTextLength.PercentageLength, 100))
        cursor.insertTable(rows, cols, table_format)
        cursor.setCharFormat(self._body_char_format())
        self.editor.setFocus()

    def _insert_divider(self) -> None:
        cursor = self.editor.textCursor()
        cursor.beginEditBlock()
        cursor.insertBlock()
        cursor.insertHtml(f'<hr style="background-color:{self.theme.c["border"]};" />')
        cursor.endEditBlock()
        self.editor.setFocus()

    def insert_date(self) -> None:
        from datetime import datetime

        cursor = self.editor.textCursor()
        cursor.insertText(datetime.now().strftime("%Y年%m月%d日"))
        self.editor.setFocus()
