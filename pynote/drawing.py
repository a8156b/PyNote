"""手绘 / 标注画板：画笔、荧光笔、橡皮、撤销，并输出透明 PNG。"""
from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QImage,
    QKeySequence,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QShortcut,
)
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .icons import Icons, swatch_icon
from .theme import Theme

SHAPE_TOOLS = (
    ("line", "直线", "shape-line"),
    ("arrow", "箭头", "shape-arrow"),
    ("rect", "矩形", "shape-rect"),
    ("ellipse", "椭圆", "shape-ellipse"),
    ("triangle", "三角形", "shape-triangle"),
)
SHAPE_KEYS = {key for key, _name, _icon in SHAPE_TOOLS}


@dataclass
class Stroke:
    points: list[QPointF]
    color: QColor
    width: float
    mode: str = "pen"  # pen / highlight / eraser
    shape: str = "free"  # free / line / arrow / rect / ellipse / triangle
    fill: str = ""
    dash: bool = False
    opacity: float = 1.0
    arrow: str = "end"  # end / both / none

    def to_dict(self) -> dict:
        return {
            "points": [[round(point.x(), 2), round(point.y(), 2)] for point in self.points],
            "color": self.color.name(QColor.HexArgb),
            "width": round(float(self.width), 2),
            "mode": self.mode,
            "shape": self.shape,
            "fill": self.fill,
            "dash": bool(self.dash),
            "opacity": round(float(self.opacity), 3),
            "arrow": self.arrow,
        }

    @classmethod
    def from_dict(cls, raw: dict) -> "Stroke | None":
        try:
            points = [QPointF(float(x), float(y)) for x, y in raw.get("points", [])]
            if not points:
                return None
            color = QColor(str(raw.get("color") or "#ff252321"))
            if not color.isValid():
                color = QColor("#252321")
            width = max(1.0, float(raw.get("width", 4)))
            mode = str(raw.get("mode") or "pen")
            if mode not in ("pen", "highlight", "eraser"):
                mode = "pen"
            shape = str(raw.get("shape") or "free")
            if shape not in SHAPE_KEYS:
                shape = "free"
            fill = str(raw.get("fill") or "")
            if fill and not QColor(fill).isValid():
                fill = ""
            opacity = max(0.05, min(1.0, float(raw.get("opacity", 1.0) or 1.0)))
            arrow = str(raw.get("arrow") or "end")
            if arrow not in ("end", "both", "none"):
                arrow = "end"
            return cls(
                points,
                color,
                width,
                mode,
                shape,
                fill=fill,
                dash=bool(raw.get("dash", False)),
                opacity=opacity,
                arrow=arrow,
            )
        except (TypeError, ValueError):
            return None


def stroke_path(points: list[QPointF]) -> QPainterPath:
    path = QPainterPath(points[0])
    if len(points) == 2:
        path.lineTo(points[1])
    else:
        for index in range(1, len(points) - 1):
            current = points[index]
            following = points[index + 1]
            middle = QPointF((current.x() + following.x()) / 2, (current.y() + following.y()) / 2)
            path.quadTo(current, middle)
        path.lineTo(points[-1])
    return path


def paint_stroke(painter: QPainter, stroke: Stroke) -> None:
    if not stroke.points:
        return
    color = QColor(stroke.color)
    opacity = max(0.05, min(1.0, float(stroke.opacity)))
    if stroke.mode == "eraser":
        width = min(80.0, max(18.0, stroke.width * 4.0))
        pen = QPen(QColor(0, 0, 0, 0), width)
        painter.setCompositionMode(QPainter.CompositionMode_Clear)
    elif stroke.mode == "highlight":
        color.setAlpha(int(88 * opacity))
        pen = QPen(color, min(80.0, max(8.0, stroke.width * 2.5)))
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
    else:
        color.setAlpha(int(color.alpha() * opacity))
        pen = QPen(color, stroke.width)
        painter.setCompositionMode(QPainter.CompositionMode_SourceOver)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    if stroke.dash:
        pen.setStyle(Qt.DashLine)
    painter.setPen(pen)
    if (
        stroke.mode != "eraser"
        and stroke.shape in ("rect", "ellipse", "triangle")
        and stroke.fill
    ):
        fill = QColor(stroke.fill)
        fill.setAlpha(int(255 * opacity * 0.65))
        painter.setBrush(fill)
    else:
        painter.setBrush(Qt.NoBrush)
    if stroke.shape != "free" and stroke.mode != "eraser" and len(stroke.points) >= 2:
        _paint_shape(painter, stroke)
    elif len(stroke.points) == 1:
        painter.drawEllipse(stroke.points[0], stroke.width / 2, stroke.width / 2)
    else:
        painter.drawPath(stroke_path(stroke.points))
    painter.setCompositionMode(QPainter.CompositionMode_SourceOver)


def _paint_shape(painter: QPainter, stroke: Stroke) -> None:
    start = stroke.points[0]
    end = stroke.points[-1]
    dx = end.x() - start.x()
    dy = end.y() - start.y()
    if stroke.shape == "line":
        painter.drawLine(start, end)
    elif stroke.shape == "arrow":
        painter.drawLine(start, end)
        length = math.hypot(dx, dy)
        if length >= 2 and stroke.arrow != "none":
            head = max(10.0, stroke.width * 3.5)
            _draw_arrow_head(painter, start, end, head)
            if stroke.arrow == "both":
                _draw_arrow_head(painter, end, start, head)
    elif stroke.shape == "rect":
        painter.drawRect(QRectF(start, end).normalized())
    elif stroke.shape == "ellipse":
        painter.drawEllipse(QRectF(start, end).normalized())
    elif stroke.shape == "triangle":
        rect = QRectF(start, end).normalized()
        polygon = QPolygonF(
            [
                QPointF(rect.center().x(), rect.top()),
                QPointF(rect.right(), rect.bottom()),
                QPointF(rect.left(), rect.bottom()),
            ]
        )
        painter.drawPolygon(polygon)


def _draw_arrow_head(painter: QPainter, start: QPointF, end: QPointF, head: float) -> None:
    dx = end.x() - start.x()
    dy = end.y() - start.y()
    angle = math.atan2(dy, dx)
    for offset in (math.radians(28), -math.radians(28)):
        tip = QPointF(
            end.x() - head * math.cos(angle + offset),
            end.y() - head * math.sin(angle + offset),
        )
        painter.drawLine(end, tip)


class DrawingCanvas(QWidget):
    changed = Signal()

    def __init__(self, theme: Theme, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.strokes: list[Stroke] = []
        self._current: Stroke | None = None
        self._mode = "pen"
        self._color = QColor(theme.c["text"])
        self._width = 4.0
        self.setMinimumSize(680, 360)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setCursor(Qt.CrossCursor)
        self.setMouseTracking(True)

    # ------------------------------------------------------------------ 工具
    def set_mode(self, mode: str) -> None:
        self._mode = mode
        self.setCursor(Qt.PointingHandCursor if mode == "eraser" else Qt.CrossCursor)

    def set_color(self, color: str | QColor) -> None:
        self._color = QColor(color)

    def set_width(self, width: float) -> None:
        self._width = max(1.0, float(width))

    def has_content(self) -> bool:
        return any(stroke.mode != "eraser" and stroke.points for stroke in self.strokes)

    def undo(self) -> None:
        if self.strokes:
            self.strokes.pop()
            self.update()
            self.changed.emit()

    def clear(self) -> None:
        if self.strokes:
            self.strokes.clear()
            self._current = None
            self.update()
            self.changed.emit()

    # ------------------------------------------------------------------ 绘制
    def _draw_stroke(self, painter: QPainter, stroke: Stroke) -> None:
        paint_stroke(painter, stroke)

    def _render(self, scale: float = 2.0) -> QImage:
        width = max(1, int(self.width() * scale))
        height = max(1, int(self.height() * scale))
        image = QImage(width, height, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(scale, scale)
        for stroke in self.strokes:
            self._draw_stroke(painter, stroke)
        if self._current is not None:
            self._draw_stroke(painter, self._current)
        painter.end()
        return image

    def content_rect(self) -> QRectF:
        left = top = 1e9
        right = bottom = -1e9
        found = False
        for stroke in self.strokes:
            if stroke.mode == "eraser" or not stroke.points:
                continue
            found = True
            width = stroke.width * (2.5 if stroke.mode == "highlight" else 1.0)
            pad = max(8.0, width / 2 + 7.0)
            for point in stroke.points:
                left = min(left, point.x())
                right = max(right, point.x())
                top = min(top, point.y())
                bottom = max(bottom, point.y())
            left = min(left, min(point.x() for point in stroke.points) - pad)
            right = max(right, max(point.x() for point in stroke.points) + pad)
            top = min(top, min(point.y() for point in stroke.points) - pad)
            bottom = max(bottom, max(point.y() for point in stroke.points) + pad)
        if not found:
            return QRectF()
        rect = QRectF(left, top, right - left, bottom - top)
        return rect.intersected(QRectF(0, 0, self.width(), self.height()))

    def render_image(self) -> QImage:
        image = self._render(2.0)
        rect = self.content_rect()
        if not rect.isEmpty():
            crop = QRectF(rect.x() * 2, rect.y() * 2, rect.width() * 2, rect.height() * 2).toRect()
            crop = crop.intersected(image.rect())
            if not crop.isEmpty():
                image = image.copy(crop)
        image.setDevicePixelRatio(2.0)
        return image

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.fillRect(self.rect(), QColor(self.theme.c["paper"]))

        grid_color = QColor(self.theme.c["border"])
        grid_color.setAlpha(120)
        painter.setPen(QPen(grid_color, 1, Qt.DotLine))
        for x in range(24, self.width(), 24):
            painter.drawLine(x, 0, x, self.height())
        for y in range(24, self.height(), 24):
            painter.drawLine(0, y, self.width(), y)

        image = self._render(1.0)
        painter.drawImage(QRectF(0, 0, self.width(), self.height()), image)
        painter.setPen(QPen(QColor(self.theme.c["border_strong"]), 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1))
        painter.end()

    # ------------------------------------------------------------------ 鼠标
    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        self._current = Stroke([event.position()], QColor(self._color), self._width, self._mode)
        self.update()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._current is None or not (event.buttons() & Qt.LeftButton):
            return
        point = event.position()
        if not self._current.points or (point - self._current.points[-1]).manhattanLength() > 0.8:
            self._current.points.append(point)
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton or self._current is None:
            return
        if self._current.points:
            self.strokes.append(self._current)
        self._current = None
        self.update()
        self.changed.emit()

    def leaveEvent(self, event) -> None:  # noqa: N802
        if self._current is not None:
            if self._current.points:
                self.strokes.append(self._current)
            self._current = None
            self.update()
            self.changed.emit()
        super().leaveEvent(event)


class DrawingDialog(QDialog):
    def __init__(self, parent: QWidget | None, theme: Theme, icons: Icons) -> None:
        super().__init__(parent)
        self.theme = theme
        self.icons = icons
        self.setWindowTitle("手绘 / 标注")
        self.setModal(True)
        self.setMinimumSize(760, 520)
        self.resize(980, 700)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        if parent is not None:
            self.setWindowIcon(parent.windowIcon())
        self._build_ui()
        self._update_actions()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        tools = QHBoxLayout()
        tools.setSpacing(4)

        self._color_group = QButtonGroup(self)
        self._color_group.setExclusive(True)
        palette = [
            ("墨色", self.theme.c["text"]),
            ("紫色", self.theme.c["accent"]),
            ("红色", "#c0392b"),
            ("橙色", "#d9730d"),
            ("绿色", "#0f7b6c"),
            ("蓝色", "#1d4ed8"),
            ("白色", "#f5f3ef" if not self.theme.is_dark else "#ffffff"),
        ]
        for index, (name, color) in enumerate(palette):
            button = QToolButton(self)
            button.setCheckable(True)
            button.setFixedSize(30, 30)
            button.setIconSize(QSize(18, 18))
            button.setIcon(swatch_icon(color, 18))
            button.setToolTip(name)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, value=color: self.canvas.set_color(value))
            self._color_group.addButton(button)
            tools.addWidget(button)
            if index == 0:
                button.setChecked(True)

        tools.addWidget(self._separator())

        self._mode_group = QButtonGroup(self)
        self._mode_group.setExclusive(True)
        modes = [
            ("pen", "画笔", "pen"),
            ("highlight", "荧光笔", "highlighter"),
            ("eraser", "橡皮", "eraser"),
        ]
        for index, (mode, text, icon_name) in enumerate(modes):
            button = QToolButton(self)
            button.setCheckable(True)
            button.setText(text)
            button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
            button.setFixedHeight(30)
            button.setCursor(Qt.PointingHandCursor)
            if icon_name == "highlighter":
                button.setIcon(self.icons.marker_icon("#fff2a8", 16, self.theme.c["text"]))
            else:
                button.setIcon(self.icons.icon(icon_name, 16))
            button.clicked.connect(lambda _=False, value=mode: self.canvas.set_mode(value))
            self._mode_group.addButton(button)
            tools.addWidget(button)
            if index == 0:
                button.setChecked(True)

        tools.addWidget(self._separator())
        width_label = QLabel("粗细", self)
        width_label.setObjectName("DialogHint")
        tools.addWidget(width_label)
        self.width_combo = QComboBox(self)
        self.width_combo.setFixedWidth(78)
        for text, value in (("细", 2), ("中", 4), ("粗", 7), ("特粗", 12)):
            self.width_combo.addItem(text, value)
        self.width_combo.setCurrentIndex(1)
        self.width_combo.currentIndexChanged.connect(self._on_width_changed)
        tools.addWidget(self.width_combo)
        tools.addStretch(1)

        self.btn_undo = QToolButton(self)
        self.btn_undo.setIcon(self.icons.icon("undo", 17))
        self.btn_undo.setIconSize(QSize(17, 17))
        self.btn_undo.setFixedSize(30, 30)
        self.btn_undo.setToolTip("撤销 (Ctrl+Z)")
        self.btn_undo.setCursor(Qt.PointingHandCursor)
        self.btn_undo.clicked.connect(self.canvas_undo)
        tools.addWidget(self.btn_undo)

        self.btn_clear = QToolButton(self)
        self.btn_clear.setIcon(self.icons.icon("trash", 17))
        self.btn_clear.setIconSize(QSize(17, 17))
        self.btn_clear.setFixedSize(30, 30)
        self.btn_clear.setToolTip("清空画布")
        self.btn_clear.setCursor(Qt.PointingHandCursor)
        self.btn_clear.clicked.connect(self.canvas_clear)
        tools.addWidget(self.btn_clear)
        layout.addLayout(tools)

        self.canvas = DrawingCanvas(self.theme, self)
        self.canvas.changed.connect(self._update_actions)
        layout.addWidget(self.canvas, 1)

        footer = QHBoxLayout()
        footer.setSpacing(8)
        hint = QLabel("按住鼠标左键绘制 · 可拖动窗口调整画布大小 · 插入后保存为图片", self)
        hint.setObjectName("DialogHint")
        footer.addWidget(hint)
        footer.addStretch(1)

        cancel = QPushButton("取消", self)
        cancel.clicked.connect(self.reject)
        footer.addWidget(cancel)

        self.insert_button = QPushButton("插入页面", self)
        self.insert_button.setDefault(True)
        self.insert_button.clicked.connect(self.accept)
        footer.addWidget(self.insert_button)
        layout.addLayout(footer)

        undo_shortcut = QShortcut(QKeySequence("Ctrl+Z"), self)
        undo_shortcut.activated.connect(self.canvas_undo)

    def _separator(self) -> QFrame:
        line = QFrame(self)
        line.setObjectName("ToolSep")
        line.setFixedSize(1, 18)
        return line

    def _on_width_changed(self, index: int) -> None:
        value = self.width_combo.itemData(index)
        if value:
            self.canvas.set_width(float(value))

    def _update_actions(self) -> None:
        has_content = self.canvas.has_content()
        self.insert_button.setEnabled(has_content)
        self.btn_undo.setEnabled(bool(self.canvas.strokes))
        self.btn_clear.setEnabled(bool(self.canvas.strokes))

    def canvas_undo(self) -> None:
        self.canvas.undo()
        self._update_actions()

    def canvas_clear(self) -> None:
        self.canvas.clear()
        self._update_actions()

    def accept(self) -> None:
        if not self.canvas.has_content():
            return
        super().accept()

    def result_image(self) -> QImage:
        return self.canvas.render_image()
