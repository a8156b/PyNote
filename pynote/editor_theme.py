"""编辑器主题同步。"""
from __future__ import annotations

from PySide6.QtGui import QColor, QPalette

from .icons import swatch_icon
from .theme import Theme


class EditorThemeMixin:
    """依赖宿主创建的所有编辑器和工具栏控件。"""

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self._shadow.setColor(QColor(0, 0, 0, 120 if theme.is_dark else 28))
        self._shadow.setOffset(0, 3)
        self._refresh_icons()
        palette = self.editor.palette()
        palette.setColor(QPalette.Text, QColor(theme.c["text"]))
        palette.setColor(QPalette.PlaceholderText, QColor(theme.c["muted"]))
        palette.setColor(QPalette.Base, QColor(theme.c["paper"]))
        palette.setColor(QPalette.Link, QColor(theme.c["accent"]))
        palette.setColor(QPalette.LinkVisited, QColor(theme.c["accent_hover"]))
        self.editor.setPalette(palette)
        title_palette = self.title_edit.palette()
        title_palette.setColor(QPalette.PlaceholderText, QColor(theme.c["muted"]))
        self.title_edit.setPalette(title_palette)
        icons = {
            "undo": self.btn_undo,
            "redo": self.btn_redo,
            "bullet-list": self.btn_bullet,
            "number-list": self.btn_number,
            "checklist": self.btn_check,
            "indent": self.btn_indent,
            "outdent": self.btn_outdent,
            "align-left": self.btn_align_left,
            "align-center": self.btn_align_center,
            "align-right": self.btn_align_right,
            "link": self.btn_link,
            "image": self.btn_image,
            "paperclip": self.btn_attachment,
            "format-painter": self.btn_format_painter,
            "pen": self.btn_draw,
            "table": self.btn_table,
            "divider": self.btn_divider,
            "code": self.btn_code,
            "quote": self.btn_quote,
            "outline": self.btn_outline,
        }
        self.btn_toolbar_more.setIcon(self.icons.icon("more", 17))
        for name, button in icons.items():
            button.setIcon(self.icons.icon(name, 17))
        self.btn_check_menu.setIcon(self.icons.icon("chevron-down", 13, theme.c["dim"]))
        self._empty_icon_label.setPixmap(self.icons.icon("page", 54, theme.c["muted"]).pixmap(54, 54))
        self.btn_text_color.setIcon(self.icons.letter_icon("A", self._last_text_color, 18))
        self.btn_highlight.setIcon(self.icons.marker_icon(self._last_highlight, 18))
        tag_color = theme.c["accent"] if self.tag_button.text().startswith("#") else theme.c["muted"]
        self.tag_button.setIcon(self.icons.icon("tag", 12, tag_color))
        if hasattr(self, "_code_highlighter"):
            self.editor.blockSignals(True)
            try:
                self._code_highlighter.set_theme(theme)
            finally:
                self.editor.blockSignals(False)
        self.ink_overlay.set_theme(theme)
        if self._ink_color_buttons:
            self._ink_color_buttons[0].setIcon(swatch_icon(theme.c["text"], 16))
            self._ink_color_buttons[5].setIcon(swatch_icon(theme.c["accent"], 16))
            self._ink_color_buttons[6].setIcon(
                swatch_icon("#252321" if theme.is_dark else "#ffffff", 16)
            )
            self._ink_color_buttons[6].setToolTip("黑色" if theme.is_dark else "白色")
            if not self._ink_user_color:
                self.ink_overlay.set_color(theme.c["text"])
        if hasattr(self, "_ink_mode_buttons"):
            self._ink_mode_buttons["pen"].setIcon(self.icons.icon("pen", 17))
            self._ink_mode_buttons["highlight"].setIcon(
                self.icons.marker_icon("#fff2a8", 17, theme.c["text"])
            )
            self._ink_mode_buttons["eraser"].setIcon(self.icons.icon("eraser", 17))
            if hasattr(self, "ink_shape_btn"):
                self.ink_shape_btn.setIcon(self.icons.icon(self._shape_icon(self._ink_shape), 17))
                self.ink_shape_btn.setMenu(self._build_ink_shape_menu())
            self.ink_undo_btn.setIcon(self.icons.icon("undo", 17))
            self.ink_redo_btn.setIcon(self.icons.icon("redo", 17))
            self.ink_clear_btn.setIcon(self.icons.icon("trash", 17))
            if hasattr(self, "ink_done_btn"):
                self.ink_done_btn.setIcon(self.icons.icon("check", 15))

    def _refresh_icons(self) -> None:
        self.btn_bold.setStyleSheet("")
        # 文字颜色 / 高亮图标依赖主题文字色
        self.btn_text_color.setIcon(self.icons.letter_icon("A", self._last_text_color, 18, self.theme.c["text"]))
        self.btn_highlight.setIcon(self.icons.marker_icon(self._last_highlight, 18, self.theme.c["text"]))

    # --------------------------------------------------------------- 页面读写
