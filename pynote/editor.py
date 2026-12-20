"""富文本页面编辑器：两行工具栏 + 纸张页面 + 自动保存。"""
from __future__ import annotations

import uuid
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QPoint, QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QBrush,
    QColor,
    QDesktopServices,
    QDoubleValidator,
    QFont,
    QFontMetrics,
    QImage,
    QImageReader,
    QKeySequence,
    QPainter,
    QPalette,
    QPen,
    QPixmap,
    QShortcut,
    QTextBlockFormat,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextFormat,
    QTextFrameFormat,
    QTextImageFormat,
    QTextLength,
    QTextListFormat,
    QTextTableFormat,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QColorDialog,
    QApplication,
    QComboBox,
    QDialog,
    QFileDialog,
    QFontComboBox,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QSlider,
    QStackedWidget,
    QTextEdit,
    QToolButton,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from .config import ASSET_DIR, ensure_dirs
from .canvas import InkOverlay
from .code_highlighter import CodeHighlighter
from .commands import Command, CommandRegistry
from .dialogs import InsertLinkDialog, InsertTableDialog, confirm
from .drawing import SHAPE_TOOLS
from .editor_constants import BODY_PT, HIGHLIGHTS, MAX_IMAGE_H, MAX_IMAGE_W, STYLES, TEXT_COLORS
from .editor_format_painter import FormatPainterMixin
from .editor_formatting import FormattingMixin
from .editor_insert import InsertMixin
from .editor_page import EditorPageMixin
from .editor_table import TableMixin
from .editor_theme import EditorThemeMixin
from .editor_ui import EditorUiMixin
from .editor_ink import InkModeMixin
from .editor_widgets import FormatPainterButton, NoteTextEdit
from .icons import Icons, swatch_icon
from .outline import extract_headings
from .theme import MONO_FONT, Theme, UI_FONT
from .todo_shapes import SHAPES, TodoShape, get_shape, marker_info, parse_todo_line, toggle_marker
from .todo_service import find_todo_position
from .utils import full_time, word_count

class NoteEditor(
    FormatPainterMixin,
    InkModeMixin,
    FormattingMixin,
    InsertMixin,
    EditorUiMixin,
    EditorThemeMixin,
    EditorPageMixin,
    TableMixin,
    QWidget,
):
    changed = Signal()
    titleChanged = Signal(str)
    statsChanged = Signal(int)
    newPageRequested = Signal()
    todoShapeChanged = Signal(str)
    tagsRequested = Signal()
    outlineRequested = Signal()

    def __init__(self, theme: Theme, icons: Icons, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.icons = icons
        self.current_page: dict | None = None
        self._loading = False
        self._syncing = False
        self._last_text_color = "#252321"
        self._last_highlight = "#fff2a8"
        self._ink_mode = False
        self._ink_user_color = False
        self._ink_shape = "rect"
        self._ink_fill = ""
        self._ink_dash = False
        self._ink_opacity = 1.0
        self._ink_arrow = "end"
        self._pending_migration = False
        self._todo_shape: TodoShape = get_shape("square")
        self._buttons: dict[str, QToolButton] = {}
        self._format_shortcuts: list[QShortcut] = []
        self.local_commands = CommandRegistry(self.icons, self)
        self._format_painter_active = False
        self._format_painter_locked = False
        self._format_painter_char = QTextCharFormat()
        self._format_painter_block = QTextBlockFormat()
        self._register_local_commands()
        self._build_ui()
        self._code_highlighter = CodeHighlighter(self.editor.document(), theme)
        self._wire()
        self.set_theme(theme)

    def _register_local_commands(self) -> None:
        entries = [
            Command("edit.undo", "撤销", self._on_undo, icon="undo", tooltip="撤销 (Ctrl+Z)"),
            Command("edit.redo", "重做", self._on_redo, icon="redo", tooltip="重做 (Ctrl+Y)"),
            Command("format.bold", "加粗", self.shortcut_bold, "Ctrl+B", tooltip="加粗 (Ctrl+B)"),
            Command("format.italic", "斜体", self.shortcut_italic, "Ctrl+I", tooltip="斜体 (Ctrl+I)"),
            Command("format.underline", "下划线", self.shortcut_underline, "Ctrl+U", tooltip="下划线 (Ctrl+U)"),
            Command("format.strike", "删除线", self._toggle_strike, tooltip="删除线"),
            Command("format.text_color", "文字颜色", self._show_text_color_menu, tooltip="文字颜色"),
            Command("format.highlight", "高亮", self._show_highlight_menu, tooltip="高亮 (Ctrl+Shift+H)"),
            Command(
                "format.painter",
                "格式刷",
                self._toggle_format_painter,
                "Ctrl+Shift+C",
                "format-painter",
                tooltip="格式刷 (Ctrl+Shift+C)：单击套用一次，双击锁定连续套用",
            ),
            Command("format.more", "更多格式", self._show_toolbar_menu, icon="more", tooltip="更多格式"),
            Command(
                "view.outline",
                "页面大纲",
                self.outlineRequested.emit,
                icon="outline",
                tooltip="页面大纲 (Ctrl+Shift+O)",
            ),
            Command("list.bullet", "项目符号", self._toggle_bullet, icon="bullet-list", tooltip="项目符号"),
            Command("list.number", "编号列表", self._toggle_number, icon="number-list", tooltip="编号列表"),
            Command("todo.insert", "待办清单", self._insert_todo, icon="checklist", tooltip="待办清单 (Ctrl+Shift+T)"),
            Command("todo.shape_menu", "待办形状", self._show_todo_shape_menu, icon="chevron-down", tooltip="选择待办标识形状"),
            Command("paragraph.indent", "增加缩进", lambda: self._change_indent(1), icon="indent", tooltip="增加缩进"),
            Command("paragraph.outdent", "减少缩进", lambda: self._change_indent(-1), icon="outdent", tooltip="减少缩进"),
            Command("align.left", "左对齐", lambda: self._set_align(Qt.AlignLeft), icon="align-left", tooltip="左对齐"),
            Command("align.center", "居中", lambda: self._set_align(Qt.AlignHCenter), icon="align-center", tooltip="居中"),
            Command("align.right", "右对齐", lambda: self._set_align(Qt.AlignRight), icon="align-right", tooltip="右对齐"),
            Command("insert.link", "插入链接", self._insert_link, icon="link", tooltip="插入链接 (Ctrl+K)"),
            Command("insert.image", "插入图片", self._insert_image, icon="image", tooltip="插入图片"),
            Command(
                "insert.attachment",
                "插入附件",
                self._insert_attachment,
                icon="paperclip",
                tooltip="插入附件（PDF、Word、压缩包等）",
            ),
            Command(
                "insert.drawing",
                "绘图层",
                self._on_draw_clicked,
                icon="pen",
                tooltip="绘图层：直接在页面上画 (Ctrl+Shift+D)",
            ),
            Command("insert.table", "插入表格", self._insert_table, icon="table", tooltip="插入表格"),
            Command("insert.divider", "插入分割线", self._insert_divider, icon="divider", tooltip="插入分割线"),
            Command("insert.textbox", "插入文本标注", self._insert_textbox, icon="text", tooltip="插入文本标注框"),
            Command("insert.callout", "插入提示框", self._insert_callout, icon="quote", tooltip="插入提示框 / Callout"),
            Command("insert.formula", "插入公式", self._insert_formula, icon="text", tooltip="插入 LaTeX / 数学公式"),
            Command("style.code", "代码块", lambda: self._apply_style("代码"), icon="code", tooltip="代码块"),
            Command("style.quote", "引用", lambda: self._apply_style("引用"), icon="quote", tooltip="引用"),
        ]
        for command in entries:
            self.local_commands.register(command)

    # ------------------------------------------------------------------ UI
    def _wire(self) -> None:
        self.title_edit.textEdited.connect(self._on_title_edited)
        self.title_edit.returnPressed.connect(self.focus_body)
        self.editor.textChanged.connect(self._on_text_changed)
        self.editor.currentCharFormatChanged.connect(self._sync_format)
        self.editor.cursorPositionChanged.connect(self._sync_format)
        self.editor.imagePasted.connect(self._insert_qimage)
        self.editor.filesDropped.connect(self._insert_attachments)
        self.editor.markdownRequested.connect(self._apply_markdown_shortcut)
        self.editor.slashRequested.connect(self._show_slash_menu)
        self.editor.viewportChanged.connect(self._sync_canvas_view)
        self.editor.viewportChanged.connect(self._run_pending_migration)
        self.editor.verticalScrollBar().valueChanged.connect(self._sync_canvas_view)
        self.editor.horizontalScrollBar().valueChanged.connect(self._sync_canvas_view)
        self.btn_format_painter.clicked.connect(self._on_format_painter_clicked)
        self.btn_format_painter.doubleClicked.connect(self._on_format_painter_double_clicked)
        self.editor.mouseReleased.connect(self._on_editor_mouse_released)
        escape = QShortcut(QKeySequence(Qt.Key_Escape), self)
        escape.setContext(Qt.WidgetWithChildrenShortcut)
        escape.activated.connect(self._on_escape)
        self._format_shortcuts.append(escape)
        self._update_ink_actions()
        self.editor.undoAvailable.connect(self.btn_undo.setEnabled)
        self.editor.redoAvailable.connect(self.btn_redo.setEnabled)
        self.btn_undo.setEnabled(False)
        self.btn_redo.setEnabled(False)
        self.local_commands.install_shortcuts(self.editor, Qt.WidgetWithChildrenShortcut)
        self.font_combo.currentFontChanged.connect(self._on_font_changed)
        self.size_combo.activated.connect(self._on_size_activated)
        self.size_combo.lineEdit().editingFinished.connect(self._on_size_edited)

    # ------------------------------------------------------------------ 主题
    # ------------------------------------------------------------------ 格式
    def _on_undo(self) -> None:
        self.editor.undo()
        self.editor.setFocus()

    def _on_redo(self) -> None:
        self.editor.redo()
        self.editor.setFocus()

    # ------------------------------------------------------------------ 插入
    # ------------------------------------------------------------------ 同步
    def _sync_format(self) -> None:
        if self._loading or self._syncing:
            return
        self._syncing = True
        try:
            fmt = self.editor.currentCharFormat()
            self.btn_bold.setChecked(fmt.fontWeight() >= QFont.Bold)
            self.btn_italic.setChecked(fmt.fontItalic())
            self.btn_underline.setChecked(fmt.fontUnderline())
            self.btn_strike.setChecked(fmt.fontStrikeOut())
            families = fmt.fontFamilies() or []
            family = families[0] if families else UI_FONT
            self.font_combo.blockSignals(True)
            self.font_combo.setCurrentFont(QFont(family))
            self.font_combo.blockSignals(False)
            size = fmt.fontPointSize() or BODY_PT
            text = f"{size:g}"
            self.size_combo.setCurrentText(text)
            cursor = self.editor.textCursor()
            current_list = cursor.currentList()
            style = current_list.format().style() if current_list else None
            self.btn_bullet.setChecked(style in (QTextListFormat.ListDisc, QTextListFormat.ListCircle, QTextListFormat.ListSquare))
            self.btn_number.setChecked(style == QTextListFormat.ListDecimal)
            alignment = cursor.blockFormat().alignment()
            self.btn_align_left.setChecked(bool(alignment & Qt.AlignLeft))
            self.btn_align_center.setChecked(bool(alignment & Qt.AlignHCenter))
            self.btn_align_right.setChecked(bool(alignment & Qt.AlignRight))
            self._sync_style_combo(fmt)
        finally:
            self._syncing = False

    def _sync_style_combo(self, fmt: QTextCharFormat) -> None:
        size = fmt.fontPointSize() or BODY_PT
        if size >= 18:
            name = "标题 1"
        elif size >= 14.5:
            name = "标题 2"
        elif size >= 12.4 and fmt.fontWeight() >= QFont.Bold:
            name = "标题 3"
        else:
            name = "正文"
        self.style_combo.blockSignals(True)
        self.style_combo.setCurrentText(name)
        self.style_combo.blockSignals(False)
