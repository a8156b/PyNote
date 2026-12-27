"""编辑器页面读写、定位和标签状态。"""
from __future__ import annotations

from PySide6.QtCore import QTimer
from PySide6.QtGui import QTextCursor

from .outline import extract_headings
from .todo_service import find_todo_position
from .utils import full_time, word_count


class EditorPageMixin:
    """依赖宿主的 editor / ink_overlay / 工具栏控件。"""

    def load_page(self, page: dict) -> None:
        keep_locked_painter = self._format_painter_active and self._format_painter_locked
        if not keep_locked_painter:
            self._disarm_format_painter()
        if self._ink_mode:
            self._exit_ink_mode()
        self._loading = True
        self._pending_migration = False
        self.current_page = dict(page)
        self.set_tags(str(page.get("tags") or "").split(", ") if page.get("tags") else [])
        self.title_edit.setText(page.get("title", ""))
        self.title_edit.setCursorPosition(0)
        html = page.get("html") or ""
        doc = self.editor.document()
        doc.setDefaultFont(self._body_font())
        self.editor.setHtml(html)
        doc.setTextWidth(max(1, self.editor.viewport().width()))
        doc.documentLayout().documentSize()
        if not html:
            self.editor.setCurrentCharFormat(self._body_char_format())
        doc.clearUndoRedoStacks()
        self.btn_undo.setEnabled(False)
        self.btn_redo.setEnabled(False)
        self.title_edit.deselect()
        cursor = self.editor.textCursor()
        cursor.movePosition(QTextCursor.Start)
        self.editor.setTextCursor(cursor)
        self.editor.verticalScrollBar().setValue(0)
        self.editor.horizontalScrollBar().setValue(0)
        self.stack.setCurrentIndex(0)
        state_upgraded = self.ink_overlay.load_state(page.get("ink"), page.get("objects"))
        migrated = 0
        if self.isVisible() and self.editor.viewport().width() > 100:
            migrated = self._migrate_inline_images()
        else:
            self._pending_migration = True
        self.ink_overlay.resize_overlay()
        self.toolbar.setEnabled(True)
        self._update_meta()
        self.meta_saved.setText("已保存")
        self._loading = False
        self._update_ink_actions()
        self._sync_format()
        if keep_locked_painter:
            self._show_format_painter_hint(popup=False)
        self.statsChanged.emit(word_count(self.editor.toPlainText()))
        if migrated or state_upgraded:
            self.changed.emit()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, self._run_pending_migration)

    def _run_pending_migration(self) -> None:
        if not self._pending_migration or self.current_page is None:
            return
        if not self.isVisible() or self.editor.viewport().width() < 100:
            return
        self._pending_migration = False
        migrated = self._migrate_inline_images()
        if migrated:
            self.changed.emit()

    def clear_page(self) -> None:
        self._disarm_format_painter()
        if self._ink_mode:
            self._exit_ink_mode()
        self._loading = True
        self.current_page = None
        self.title_edit.clear()
        self.set_tags([])
        self.editor.clear()
        self.ink_overlay.clear_all()
        self.stack.setCurrentIndex(1)
        self.toolbar.setEnabled(False)
        self.btn_undo.setEnabled(False)
        self.btn_redo.setEnabled(False)
        self._loading = False

    def snapshot(self) -> tuple[str, str, str]:
        return (
            self.title_edit.text().strip(),
            self.editor.toHtml(),
            self.editor.toPlainText(),
        )

    def canvas_state(self) -> tuple[str, str]:
        return self.ink_overlay.state_json()

    def page_payload(self) -> dict | None:
        """把编辑器当前状态整理成 PageRenderer / 导出可用的页面数据。"""
        if self.current_page is None:
            return None
        title, html, text = self.snapshot()
        ink, objects = self.canvas_state()
        payload = dict(self.current_page)
        payload.update(title=title, html=html, text=text, ink=ink, objects=objects)
        return payload

    def focus_title(self) -> None:
        self.title_edit.setFocus()
        self.title_edit.selectAll()

    def focus_body(self) -> None:
        self.editor.setFocus()
        self.editor.ensureCursorVisible()

    def set_save_state(self, text: str) -> None:
        self.meta_saved.setText(text)

    def set_outline_active(self, active: bool) -> None:
        self.btn_outline.setChecked(bool(active))

    def headings(self) -> list[dict]:
        if self.current_page is None:
            return []
        return extract_headings(self.editor.document())

    def goto_position(self, position: int) -> None:
        document = self.editor.document()
        cursor = QTextCursor(document)
        cursor.setPosition(max(0, min(int(position), max(0, document.characterCount() - 1))))
        self.editor.setTextCursor(cursor)
        self.editor.ensureCursorVisible()
        self.editor.setFocus()

    def goto_line(self, line_index: int) -> None:
        block = self.editor.document().findBlockByNumber(max(0, int(line_index)))
        if block.isValid():
            self.goto_position(block.position())

    def goto_todo(self, line_index: int, content: str = "") -> None:
        position = find_todo_position(self.editor.document(), line_index, content)
        if position is not None:
            self.goto_position(position)
        else:
            self.focus_body()

    def set_tags(self, tags: list[str]) -> None:
        names = [str(tag).strip() for tag in tags if str(tag).strip()]
        if names:
            shown = names[:3]
            text = "  ".join(f"#{name}" for name in shown)
            if len(names) > len(shown):
                text += f"  +{len(names) - len(shown)}"
            self.tag_button.setText(text)
            self.tag_button.setToolTip("  ".join(f"#{name}" for name in names))
            self.tag_button.setIcon(self.icons.icon("tag", 12, self.theme.c["accent"]))
        else:
            self.tag_button.setText("标签")
            self.tag_button.setToolTip("编辑页面标签")
            self.tag_button.setIcon(self.icons.icon("tag", 12, self.theme.c["muted"]))
        self.tag_button.setMaximumWidth(420)

    def _update_meta(self) -> None:
        page = self.current_page or {}
        self.meta_left.setText(f"创建于 {full_time(page.get('created_at')) or '刚刚'}")

    # --------------------------------------------------------------- 内容事件
    def _on_title_edited(self, text: str) -> None:
        if self._loading:
            return
        self.changed.emit()
        self.titleChanged.emit(text)

    def _on_text_changed(self) -> None:
        if self._loading:
            return
        self.changed.emit()
        self.statsChanged.emit(word_count(self.editor.toPlainText()))
