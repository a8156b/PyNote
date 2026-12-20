"""编辑器界面构建：工具栏、纸张和空状态。"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QDoubleValidator, QFont
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QFontComboBox,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QSizePolicy,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .canvas import InkOverlay
from .editor_constants import STYLES
from .editor_widgets import FormatPainterButton, NoteTextEdit
from .theme import UI_FONT


class EditorUiMixin:
    """依赖宿主的 icons / theme / 信号和绘图模式状态。"""

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.toolbar = QFrame(self)
        self.toolbar.setObjectName("Toolbar")
        toolbar_layout = QVBoxLayout(self.toolbar)
        toolbar_layout.setContentsMargins(12, 6, 12, 7)
        toolbar_layout.setSpacing(2)
        toolbar_layout.addWidget(self._build_row1())
        toolbar_layout.addWidget(self._build_row2())
        root.addWidget(self.toolbar)

        self.stack = QStackedWidget(self)
        self.stack.addWidget(self._build_paper())
        self.stack.addWidget(self._build_empty())
        self.ink_bar = self._build_ink_bar()
        self.ink_bar.hide()
        root.addWidget(self.ink_bar)
        root.addWidget(self.stack, 1)

    def _build_row1(self) -> QWidget:
        row = QWidget(self.toolbar)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.btn_undo = self._command_button("edit.undo")
        self.btn_redo = self._command_button("edit.redo")
        layout.addWidget(self.btn_undo)
        layout.addWidget(self.btn_redo)
        layout.addWidget(self._separator())

        self.style_combo = QComboBox(row)
        self.style_combo.addItems(list(STYLES.keys()))
        self.style_combo.setFixedWidth(88)
        self.style_combo.setToolTip("段落样式")
        self.style_combo.setCursor(Qt.PointingHandCursor)
        self.style_combo.activated.connect(self._on_style_selected)
        layout.addWidget(self.style_combo)

        self.font_combo = QFontComboBox(row)
        self.font_combo.setFixedWidth(132)
        self.font_combo.setToolTip("字体")
        self.font_combo.setEditable(False)
        layout.addWidget(self.font_combo)

        self.size_combo = QComboBox(row)
        self.size_combo.setEditable(True)
        self.size_combo.setFixedWidth(62)
        self.size_combo.setToolTip("字号")
        self.size_combo.addItems(["9", "10", "10.5", "11", "12", "14", "16", "18", "20", "24", "28", "32"])
        self.size_combo.setCurrentText("11")
        self.size_combo.lineEdit().setValidator(QDoubleValidator(6.0, 72.0, 1, self))
        layout.addWidget(self.size_combo)
        layout.addWidget(self._separator())

        self.btn_bold = self._format_button("format.bold", "B", bold=True)
        self.btn_italic = self._format_button("format.italic", "I", italic=True)
        self.btn_underline = self._format_button("format.underline", "U", underline=True)
        self.btn_strike = self._format_button("format.strike", "S", strikeout=True)
        for button in (self.btn_bold, self.btn_italic, self.btn_underline, self.btn_strike):
            layout.addWidget(button)
        layout.addWidget(self._separator())

        self.btn_text_color = self._command_button("format.text_color", size=(32, 30))
        self.btn_highlight = self._command_button("format.highlight", size=(32, 30))
        layout.addWidget(self.btn_text_color)
        layout.addWidget(self.btn_highlight)
        layout.addWidget(self._separator())
        self.btn_format_painter = FormatPainterButton(self.toolbar)
        self.btn_format_painter.setCheckable(True)
        self.btn_format_painter.setFixedSize(30, 30)
        self.btn_format_painter.setIconSize(QSize(17, 17))
        self.btn_format_painter.setIcon(self.icons.icon("format-painter", 17))
        painter = self.local_commands.get("format.painter")
        self.btn_format_painter.setToolTip(
            (painter.tooltip or painter.title) if painter else "格式刷 (Ctrl+Shift+C)"
        )
        self.btn_format_painter.setCursor(Qt.PointingHandCursor)
        layout.addWidget(self.btn_format_painter)
        layout.addStretch(1)
        self.btn_outline = self._command_button("view.outline", checkable=True)
        layout.addWidget(self.btn_outline)
        self.btn_toolbar_more = self._command_button("format.more")
        layout.addWidget(self.btn_toolbar_more)
        return row

    def _build_row2(self) -> QWidget:
        row = QWidget(self.toolbar)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(2)

        self.btn_bullet = self._command_button("list.bullet", checkable=True)
        self.btn_number = self._command_button("list.number", checkable=True)
        self.btn_check = self._command_button("todo.insert")
        self.btn_check_menu = self._command_button("todo.shape_menu", size=(18, 30), icon_size=13)
        for button in (self.btn_bullet, self.btn_number, self.btn_check, self.btn_check_menu):
            layout.addWidget(button)
        layout.addWidget(self._separator())

        self.btn_indent = self._command_button("paragraph.indent")
        self.btn_outdent = self._command_button("paragraph.outdent")
        layout.addWidget(self.btn_indent)
        layout.addWidget(self.btn_outdent)
        layout.addWidget(self._separator())

        self.btn_align_left = self._command_button("align.left", checkable=True)
        self.btn_align_center = self._command_button("align.center", checkable=True)
        self.btn_align_right = self._command_button("align.right", checkable=True)
        for button in (self.btn_align_left, self.btn_align_center, self.btn_align_right):
            layout.addWidget(button)
        layout.addWidget(self._separator())

        self.btn_link = self._command_button("insert.link")
        self.btn_image = self._command_button("insert.image")
        self.btn_attachment = self._command_button("insert.attachment")
        self.btn_draw = self._command_button("insert.drawing", checkable=True)
        self.btn_table = self._command_button("insert.table")
        self.btn_divider = self._command_button("insert.divider")
        self.btn_code = self._command_button("style.code")
        self.btn_quote = self._command_button("style.quote")
        for button in (
            self.btn_link,
            self.btn_image,
            self.btn_attachment,
            self.btn_draw,
            self.btn_table,
            self.btn_divider,
            self.btn_code,
            self.btn_quote,
        ):
            layout.addWidget(button)
        layout.addStretch(1)
        return row


    def _on_escape(self) -> None:
        if self._format_painter_active:
            self._disarm_format_painter()
            return
        if self._ink_mode:
            self._exit_ink_mode()

    def _build_paper(self) -> QWidget:
        canvas = QFrame(self)
        canvas.setObjectName("CanvasArea")
        outer = QHBoxLayout(canvas)
        outer.setContentsMargins(26, 18, 30, 24)
        outer.setSpacing(0)
        outer.addStretch(1)

        self.paper = QFrame(canvas)
        self.paper.setObjectName("Paper")
        self.paper.setMaximumWidth(1000)
        self.paper.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.paper.setMinimumWidth(520)
        outer.addWidget(self.paper, 8)
        outer.addStretch(1)

        inner = QVBoxLayout(self.paper)
        inner.setContentsMargins(54, 24, 54, 0)
        inner.setSpacing(0)

        self.title_edit = QLineEdit(self.paper)
        self.title_edit.setObjectName("TitleEdit")
        self.title_edit.setPlaceholderText("无标题页面")
        self.title_edit.setMinimumHeight(46)
        self.title_edit.setMaxLength(300)
        inner.addWidget(self.title_edit)

        meta_row = QWidget(self.paper)
        meta_layout = QHBoxLayout(meta_row)
        meta_layout.setContentsMargins(1, 0, 1, 0)
        meta_layout.setSpacing(8)
        self.meta_left = QLabel("", meta_row)
        self.meta_left.setObjectName("Meta")
        self.tag_button = QToolButton(meta_row)
        self.tag_button.setObjectName("TagButton")
        self.tag_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.tag_button.setIcon(self.icons.icon("tag", 12, self.theme.c["muted"]))
        self.tag_button.setCursor(Qt.PointingHandCursor)
        self.tag_button.setToolTip("编辑页面标签")
        self.tag_button.setText("标签")
        self.tag_button.clicked.connect(self.tagsRequested.emit)
        self.meta_saved = QLabel("", meta_row)
        self.meta_saved.setObjectName("Meta")
        meta_layout.addWidget(self.meta_left)
        meta_layout.addWidget(self.tag_button)
        meta_layout.addStretch(1)
        meta_layout.addWidget(self.meta_saved)
        inner.addWidget(meta_row)
        inner.addSpacing(10)

        line = QFrame(self.paper)
        line.setObjectName("HLine")
        line.setFixedHeight(1)
        inner.addWidget(line)
        inner.addSpacing(8)

        self.editor = NoteTextEdit(self.paper)
        inner.addWidget(self.editor, 1)
        self.ink_overlay = InkOverlay(self.editor, self.theme)
        self.ink_overlay.changed.connect(self.changed.emit)
        self.ink_overlay.stateChanged.connect(self._update_ink_actions)

        self._shadow = QGraphicsDropShadowEffect(self.paper)
        self._shadow.setBlurRadius(26)
        self._shadow.setOffset(0, 4)
        self.paper.setGraphicsEffect(self._shadow)
        return canvas

    def _build_empty(self) -> QWidget:
        page = QFrame(self)
        page.setObjectName("CanvasArea")
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.addStretch(1)

        icon_label = QLabel(page)
        icon_label.setPixmap(self.icons.icon("page", 54, self.theme.c["muted"]).pixmap(54, 54))
        icon_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(icon_label)
        layout.addSpacing(14)

        title = QLabel("还没有打开页面", page)
        title.setObjectName("EmptyTitle")
        title.setAlignment(Qt.AlignCenter)
        layout.addWidget(title)
        layout.addSpacing(6)

        hint = QLabel("在左侧选择一页，或者新建一页开始记录", page)
        hint.setObjectName("EmptyHint")
        hint.setAlignment(Qt.AlignCenter)
        layout.addWidget(hint)
        layout.addSpacing(16)

        button = QPushButton("新建页面", page)
        button.setObjectName("NewPageButton")
        button.setFixedWidth(132)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(self.newPageRequested.emit)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(button)
        row.addStretch(1)
        layout.addLayout(row)
        layout.addStretch(1)
        self._empty_icon_label = icon_label
        return page

    # ------------------------------------------------------------- 工具栏小件
    def _command_button(
        self,
        command_id: str,
        checkable: bool = False,
        size: tuple[int, int] = (30, 30),
        icon_size: int = 17,
    ) -> QToolButton:
        command = self.local_commands.get(command_id)
        if command is None:
            raise KeyError(f"未注册的编辑器命令：{command_id}")
        button = QToolButton(self.toolbar)
        button.setToolTip(command.tooltip or command.title)
        button.setCheckable(checkable)
        button.setFixedSize(*size)
        button.setIconSize(QSize(icon_size, icon_size))
        button.setCursor(Qt.PointingHandCursor)
        if command.icon:
            button.setIcon(self.icons.icon(command.icon, icon_size))
        button.clicked.connect(lambda _=False, fn=command.handler: fn())
        return button

    def _format_button(
        self,
        command_id: str,
        text: str,
        bold=False,
        italic=False,
        underline=False,
        strikeout=False,
    ) -> QToolButton:
        command = self.local_commands.get(command_id)
        if command is None:
            raise KeyError(f"未注册的编辑器命令：{command_id}")
        button = QToolButton(self.toolbar)
        button.setText(text)
        button.setToolTip(command.tooltip or command.title)
        button.setCheckable(True)
        button.setFixedSize(28, 30)
        button.setCursor(Qt.PointingHandCursor)
        font = QFont(UI_FONT)
        font.setPixelSize(14)
        font.setBold(bold)
        font.setItalic(italic)
        font.setUnderline(underline)
        font.setStrikeOut(strikeout)
        button.setFont(font)
        if italic:
            button.setStyleSheet("QToolButton { font-family: 'Times New Roman'; font-style: italic; font-size: 16px; }")
        button.clicked.connect(lambda _=False, fn=command.handler: fn())
        return button

    def _separator(self) -> QFrame:
        line = QFrame(self.toolbar)
        line.setObjectName("ToolSep")
        line.setFixedSize(1, 18)
        return line

    # ------------------------------------------------------------------ 绑定
