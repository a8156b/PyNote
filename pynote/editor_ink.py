"""绘图层工具条与模式切换。"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QSlider,
    QToolButton,
    QWidget,
)

from .dialogs import confirm
from .drawing import SHAPE_TOOLS
from .icons import swatch_icon


class InkModeMixin:
    """依赖宿主的 ink_bar / btn_draw / ink_overlay 等控件。"""

    def _build_ink_bar(self) -> QFrame:
        bar = QFrame(self)
        bar.setObjectName("InkBar")
        bar.setFixedHeight(42)
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(12, 5, 12, 5)
        layout.setSpacing(3)

        label = QLabel("绘图层", bar)
        label.setObjectName("InkLabel")
        label.setToolTip("Ctrl+拖动框选墨迹；选中后拖动可移动，Delete 删除，Esc 取消选择")
        layout.addWidget(label)
        layout.addSpacing(5)

        self._ink_color_group = QButtonGroup(bar)
        self._ink_color_group.setExclusive(True)
        self._ink_color_buttons = []
        colors = [
            ("墨色", self.theme.c["text"]),
            ("红色", "#c0392b"),
            ("橙色", "#d9730d"),
            ("绿色", "#0f7b6c"),
            ("蓝色", "#1d4ed8"),
            ("紫色", self.theme.c["accent"]),
            ("黑色" if self.theme.is_dark else "白色", "#252321" if self.theme.is_dark else "#ffffff"),
        ]
        for index, (name, color) in enumerate(colors):
            button = QToolButton(bar)
            button.setCheckable(True)
            button.setFixedSize(26, 26)
            button.setIconSize(QSize(16, 16))
            button.setIcon(swatch_icon(color, 16))
            button.setToolTip(name)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, value=color: self._set_ink_color(value))
            self._ink_color_group.addButton(button)
            self._ink_color_buttons.append(button)
            layout.addWidget(button)
            if index == 0:
                button.setChecked(True)

        layout.addWidget(self._ink_separator(bar))
        self._ink_mode_group = QButtonGroup(bar)
        self._ink_mode_group.setExclusive(True)
        self._ink_mode_buttons: dict[str, QToolButton] = {}
        modes = [
            ("pen", "pen", "画笔（墨迹）"),
            ("highlight", "highlighter", "荧光笔"),
            ("eraser", "eraser", "橡皮（只擦墨迹）"),
        ]
        for index, (mode, icon_name, tooltip) in enumerate(modes):
            button = QToolButton(bar)
            button.setCheckable(True)
            button.setFixedSize(30, 30)
            button.setIconSize(QSize(17, 17))
            button.setToolTip(tooltip)
            button.setCursor(Qt.PointingHandCursor)
            if icon_name == "highlighter":
                button.setIcon(self.icons.marker_icon("#fff2a8", 17, self.theme.c["text"]))
            else:
                button.setIcon(self.icons.icon(icon_name, 17))
            button.clicked.connect(lambda _=False, value=mode: self._set_ink_tool(value))
            self._ink_mode_group.addButton(button)
            self._ink_mode_buttons[mode] = button
            layout.addWidget(button)
            if index == 0:
                button.setChecked(True)

        self.ink_shape_btn = QToolButton(bar)
        self.ink_shape_btn.setCheckable(True)
        self.ink_shape_btn.setPopupMode(QToolButton.MenuButtonPopup)
        self.ink_shape_btn.setFixedSize(44, 30)
        self.ink_shape_btn.setIconSize(QSize(17, 17))
        self.ink_shape_btn.setIcon(self.icons.icon("shape-rect", 17))
        self.ink_shape_btn.setToolTip("形状：矩形（点击右侧箭头选择直线、箭头、矩形、椭圆、三角形）")
        self.ink_shape_btn.setCursor(Qt.PointingHandCursor)
        self.ink_shape_btn.setMenu(self._build_ink_shape_menu())
        self.ink_shape_btn.clicked.connect(self._on_shape_tool_clicked)
        self._ink_mode_group.addButton(self.ink_shape_btn)
        layout.addWidget(self.ink_shape_btn)

        layout.addWidget(self._ink_separator(bar))
        width_label = QLabel("粗细", bar)
        width_label.setObjectName("InkLabel")
        layout.addWidget(width_label)
        self.ink_width_slider = QSlider(Qt.Horizontal, bar)
        self.ink_width_slider.setObjectName("InkWidth")
        self.ink_width_slider.setRange(1, 50)
        self.ink_width_slider.setValue(4)
        self.ink_width_slider.setSingleStep(1)
        self.ink_width_slider.setPageStep(5)
        self.ink_width_slider.setFixedWidth(96)
        self.ink_width_slider.setToolTip("画笔粗细：1 - 50（拖动即时生效）")
        self.ink_width_slider.valueChanged.connect(self._set_ink_width)
        layout.addWidget(self.ink_width_slider)
        self.ink_width_value = QLabel("4", bar)
        self.ink_width_value.setObjectName("InkValue")
        self.ink_width_value.setAlignment(Qt.AlignCenter)
        self.ink_width_value.setFixedWidth(22)
        self.ink_width_value.setToolTip("当前画笔粗细")
        layout.addWidget(self.ink_width_value)

        layout.addWidget(self._ink_separator(bar))
        self.ink_undo_btn = QToolButton(bar)
        self.ink_undo_btn.setIcon(self.icons.icon("undo", 17))
        self.ink_undo_btn.setIconSize(QSize(17, 17))
        self.ink_undo_btn.setFixedSize(30, 30)
        self.ink_undo_btn.setToolTip("撤销画布操作 (Ctrl+Z)")
        self.ink_undo_btn.setCursor(Qt.PointingHandCursor)
        self.ink_undo_btn.clicked.connect(self.ink_overlay.undo)
        layout.addWidget(self.ink_undo_btn)

        self.ink_redo_btn = QToolButton(bar)
        self.ink_redo_btn.setIcon(self.icons.icon("redo", 17))
        self.ink_redo_btn.setIconSize(QSize(17, 17))
        self.ink_redo_btn.setFixedSize(30, 30)
        self.ink_redo_btn.setToolTip("重做画布操作 (Ctrl+Y)")
        self.ink_redo_btn.setCursor(Qt.PointingHandCursor)
        self.ink_redo_btn.clicked.connect(self.ink_overlay.redo)
        layout.addWidget(self.ink_redo_btn)

        self.ink_clear_btn = QToolButton(bar)
        self.ink_clear_btn.setIcon(self.icons.icon("trash", 17))
        self.ink_clear_btn.setIconSize(QSize(17, 17))
        self.ink_clear_btn.setFixedSize(30, 30)
        self.ink_clear_btn.setToolTip("清空本页墨迹")
        self.ink_clear_btn.setCursor(Qt.PointingHandCursor)
        self.ink_clear_btn.clicked.connect(self._clear_ink)
        layout.addWidget(self.ink_clear_btn)

        layout.addStretch(1)
        done = QToolButton(bar)
        done.setText("完成")
        done.setIcon(self.icons.icon("check", 15))
        done.setIconSize(QSize(15, 15))
        done.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        done.setToolTip("退出绘图层 (Esc)")
        done.setCursor(Qt.PointingHandCursor)
        done.setFixedHeight(30)
        done.clicked.connect(self._exit_ink_mode)
        self.ink_done_btn = done
        layout.addWidget(done)
        return bar

    def _ink_separator(self, parent: QWidget) -> QFrame:
        line = QFrame(parent)
        line.setObjectName("ToolSep")
        line.setFixedSize(1, 18)
        return line

    def _shape_label(self, key: str) -> str:
        for shape_key, name, _icon in SHAPE_TOOLS:
            if shape_key == key:
                return name
        return "矩形"

    def _shape_icon(self, key: str) -> str:
        for shape_key, _name, icon in SHAPE_TOOLS:
            if shape_key == key:
                return icon
        return "shape-rect"

    def _build_ink_shape_menu(self) -> QMenu:
        menu = QMenu(self)
        for key, label, icon_name in SHAPE_TOOLS:
            action = menu.addAction(self.icons.icon(icon_name, 16), label)
            action.setData(key)
            action.setCheckable(True)
            action.setChecked(key == self._ink_shape)
            action.triggered.connect(lambda _=False, value=key: self._choose_ink_shape(value))
        menu.addSeparator()
        dash = menu.addAction("虚线")
        dash.setCheckable(True)
        dash.setChecked(self._ink_dash)
        dash.triggered.connect(self._set_ink_dash)
        translucent = menu.addAction("半透明")
        translucent.setCheckable(True)
        translucent.setChecked(self._ink_opacity < 0.99)
        translucent.triggered.connect(self._set_ink_translucent)
        fill_menu = menu.addMenu("形状填充")
        for label, color in (
            ("无填充", ""),
            ("浅紫", self.theme.c["accent_soft"]),
            ("浅红", "#f8d7da"),
            ("浅黄", "#fff2a8"),
            ("浅绿", "#c9f0d5"),
            ("浅蓝", "#cfe3ff"),
        ):
            action = fill_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(self._ink_fill == color)
            action.triggered.connect(lambda _=False, value=color: self._set_ink_fill(value))
        arrow_menu = menu.addMenu("箭头样式")
        for label, style in (("终点箭头", "end"), ("两端箭头", "both"), ("无箭头", "none")):
            action = arrow_menu.addAction(label)
            action.setCheckable(True)
            action.setChecked(self._ink_arrow == style)
            action.triggered.connect(lambda _=False, value=style: self._set_ink_arrow(value))
        return menu

    def _choose_ink_shape(self, key: str) -> None:
        self._ink_shape = key
        self.ink_shape_btn.setIcon(self.icons.icon(self._shape_icon(key), 17))
        self.ink_shape_btn.setToolTip(
            f"形状：{self._shape_label(key)}（点击右侧箭头切换直线、箭头、矩形、椭圆、三角形）"
        )
        self.ink_shape_btn.setChecked(True)
        self.ink_overlay.set_shape(key)
        menu = self.ink_shape_btn.menu()
        if menu is not None:
            for action in menu.actions():
                action.setChecked(action.data() == key)

    def _on_shape_tool_clicked(self) -> None:
        if self.ink_shape_btn.isChecked():
            self.ink_overlay.set_shape(self._ink_shape)
        else:
            self.ink_overlay.set_mode("pen")
            self._ink_mode_buttons["pen"].setChecked(True)

    def _set_ink_tool(self, mode: str) -> None:
        self.ink_overlay.set_mode(mode)
        if hasattr(self, "ink_shape_btn"):
            self.ink_shape_btn.setChecked(False)

    def _set_ink_color(self, color: str) -> None:
        self._ink_user_color = True
        self.ink_overlay.set_color(color)

    def _set_ink_width(self, value: int) -> None:
        self.ink_overlay.set_width(float(value))
        self.ink_width_value.setText(str(value))

    def _set_ink_dash(self, enabled: bool) -> None:
        self._ink_dash = bool(enabled)
        self.ink_overlay.set_dash(self._ink_dash)

    def _set_ink_translucent(self, enabled: bool) -> None:
        self._ink_opacity = 0.45 if enabled else 1.0
        self.ink_overlay.set_opacity(self._ink_opacity)

    def _set_ink_fill(self, color: str) -> None:
        self._ink_fill = str(color or "")
        self.ink_overlay.set_fill(self._ink_fill)

    def _set_ink_arrow(self, style: str) -> None:
        self._ink_arrow = style
        self.ink_overlay.set_arrow_style(style)

    def _update_ink_actions(self) -> None:
        has_ink = bool(self.ink_overlay.strokes)
        self.ink_undo_btn.setEnabled(self.ink_overlay.can_undo())
        self.ink_redo_btn.setEnabled(self.ink_overlay.can_redo())
        self.ink_clear_btn.setEnabled(has_ink)

    def _clear_ink(self) -> None:
        if not self.ink_overlay.strokes:
            return
        if not confirm(self, "清空墨迹", "确定清空当前页的所有手绘墨迹吗？", "文字和图片不会受影响。", ok_text="清空"):
            return
        self.ink_overlay.clear_ink()

    def _sync_canvas_view(self) -> None:
        if hasattr(self, "ink_overlay"):
            self.ink_overlay.resize_overlay()

    def _on_draw_clicked(self) -> None:
        self._apply_ink_mode(self.btn_draw.isChecked())

    def toggle_ink_mode(self) -> None:
        if self.current_page is None:
            return
        self.btn_draw.setChecked(not self.btn_draw.isChecked())
        self._apply_ink_mode(self.btn_draw.isChecked())

    def _exit_ink_mode(self) -> None:
        self.btn_draw.setChecked(False)
        self._apply_ink_mode(False)

    def _apply_ink_mode(self, enabled: bool) -> None:
        if enabled and self.current_page is None:
            self.btn_draw.setChecked(False)
            return
        self._ink_mode = enabled
        self.btn_draw.setChecked(enabled)
        self.ink_bar.setVisible(enabled)
        self.ink_overlay.set_active(enabled)
        self.editor.setReadOnly(enabled)
        if enabled:
            self._disarm_format_painter()
            self.title_edit.deselect()
            self.ink_overlay.raise_()
            self.ink_overlay.setFocus()
            self.btn_draw.setToolTip("退出绘图层 (Esc)")
        else:
            self.btn_draw.setToolTip("绘图层：直接在页面上画 (Ctrl+Shift+D)")
            self.editor.setFocus()
