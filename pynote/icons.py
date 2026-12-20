"""用 QPainter 画一套轻量的线性图标，避免依赖外部图片资源。"""
from __future__ import annotations

import math

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QPolygonF,
    QFont,
    QIcon,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)

GRID = 20.0
STROKE = 1.55


def _pen(color: str, width: float = STROKE) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.RoundCap)
    pen.setJoinStyle(Qt.RoundJoin)
    return pen


def _fill(p: QPainter, color: str) -> None:
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))


class Icons:
    def __init__(self, color: str, accent: str) -> None:
        self.color = color
        self.accent = accent
        self._cache: dict[tuple, QIcon] = {}

    def update_colors(self, color: str, accent: str) -> None:
        self.color = color
        self.accent = accent
        self._cache.clear()

    # ------------------------------------------------------------------ API
    def icon(self, name: str, size: int = 18, color: str | None = None) -> QIcon:
        color = color or self.color
        key = (name, color, size)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        pix = self._pixmap(name, color, size)
        icon = QIcon(pix)
        self._cache[key] = icon
        return icon

    def letter_icon(self, letter: str, bar_color: str, size: int = 18, text_color: str | None = None) -> QIcon:
        text_color = text_color or self.color
        key = ("letter", letter, bar_color, text_color, size)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        scale = 2
        pix = QPixmap(size * scale, size * scale)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size * scale / GRID, size * scale / GRID)
        font = QFont("Segoe UI", -1, QFont.Bold)
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QColor(text_color))
        p.drawText(QRectF(1, 1.0, 18, 13.5), Qt.AlignCenter, letter)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(bar_color))
        p.drawRoundedRect(QRectF(3.5, 14.4, 13, 3.2), 1.4, 1.4)
        p.end()
        icon = QIcon(pix)
        self._cache[key] = icon
        return icon

    def marker_icon(self, bar_color: str, size: int = 18, color: str | None = None) -> QIcon:
        color = color or self.color
        key = ("marker", bar_color, color, size)
        cached = self._cache.get(key)
        if cached is not None:
            return cached
        scale = 2
        pix = QPixmap(size * scale, size * scale)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size * scale / GRID, size * scale / GRID)
        p.save()
        p.translate(9.2, 9.4)
        p.rotate(45)
        p.setPen(_pen(color, 1.4))
        p.setBrush(QColor(bar_color))
        p.drawRoundedRect(QRectF(-3.0, -7.4, 6.0, 10.0), 1.4, 1.4)
        p.setBrush(Qt.NoBrush)
        p.drawLine(QPointF(0, 2.6), QPointF(0, 5.4))
        p.restore()
        p.setPen(_pen(bar_color, 2.2))
        p.drawLine(QPointF(3, 17.2), QPointF(17, 17.2))
        p.end()
        icon = QIcon(pix)
        self._cache[key] = icon
        return icon

    def app_logo(self, size: int = 28, accent: str = "#7719aa") -> QPixmap:
        scale = 2
        pix = QPixmap(size * scale, size * scale)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size * scale / GRID, size * scale / GRID)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(accent))
        p.drawRoundedRect(QRectF(0.5, 0.5, 19, 19), 4.8, 4.8)
        font = QFont("Segoe UI", -1, QFont.Bold)
        font.setPixelSize(12)
        p.setFont(font)
        p.setPen(QColor("#ffffff"))
        p.drawText(QRectF(0, 0.4, 20, 19.6), Qt.AlignCenter, "P")
        p.end()
        pix.setDevicePixelRatio(scale)
        return pix

    # --------------------------------------------------------------- 绘制
    def _pixmap(self, name: str, color: str, size: int) -> QPixmap:
        scale = 2
        pix = QPixmap(size * scale, size * scale)
        pix.fill(Qt.transparent)
        p = QPainter(pix)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(size * scale / GRID, size * scale / GRID)
        drawer = _DRAWERS.get(name)
        if drawer is not None:
            p.setPen(_pen(color))
            p.setBrush(Qt.NoBrush)
            drawer(p, color)
        else:
            p.setPen(_pen(color, 1.4))
            p.drawRect(QRectF(4, 4, 12, 12))
        p.end()
        return pix


# --------------------------------------------------------------------- 图形
def swatch_icon(color: str, size: int = 14, none: bool = False) -> QIcon:
    """颜色色块图标（菜单里选择文字颜色 / 分区颜色用）。"""
    scale = 2
    pm = QPixmap(size * scale, size * scale)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(scale, scale)
    if none:
        p.setPen(QPen(QColor("#b9b2a9"), 1.1))
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(QRectF(1.5, 1.5, size - 3, size - 3), 3, 3)
        p.drawLine(QPointF(3.4, size - 3.4), QPointF(size - 3.4, 3.4))
    else:
        p.setPen(QPen(QColor(0, 0, 0, 55), 1))
        p.setBrush(QColor(color))
        p.drawRoundedRect(QRectF(1, 1, size - 2, size - 2), 3.2, 3.2)
    p.end()
    return QIcon(pm)


def _plus(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(10, 4.5), QPointF(10, 15.5))
    p.drawLine(QPointF(4.5, 10), QPointF(15.5, 10))


def _minus(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(4.5, 10), QPointF(15.5, 10))


def _search(p: QPainter, c: str) -> None:
    p.drawEllipse(QPointF(9, 9), 5.2, 5.2)
    p.drawLine(QPointF(13, 13), QPointF(17, 17))


def _close(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(5, 5), QPointF(15, 15))
    p.drawLine(QPointF(15, 5), QPointF(5, 15))


def _more(p: QPainter, c: str) -> None:
    _fill(p, c)
    for x in (5, 10, 15):
        p.drawEllipse(QPointF(x, 10), 1.35, 1.35)


def _chevron_down(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(6, 8), QPointF(10, 12))
    p.drawLine(QPointF(10, 12), QPointF(14, 8))


def _chevron_right(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(8, 6), QPointF(12, 10))
    p.drawLine(QPointF(12, 10), QPointF(8, 14))


def _chevron_left(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(12, 6), QPointF(8, 10))
    p.drawLine(QPointF(8, 10), QPointF(12, 14))


def _chevron_up(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(6, 12), QPointF(10, 8))
    p.drawLine(QPointF(10, 8), QPointF(14, 12))


def _trash(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(4, 6), QPointF(16, 6))
    p.drawLine(QPointF(7.6, 3.6), QPointF(12.4, 3.6))
    path = QPainterPath()
    path.moveTo(5.6, 6)
    path.lineTo(6.2, 16.1)
    path.quadTo(6.3, 17, 7.2, 17)
    path.lineTo(12.8, 17)
    path.quadTo(13.7, 17, 13.8, 16.1)
    path.lineTo(14.4, 6)
    p.drawPath(path)
    p.drawLine(QPointF(8.6, 9), QPointF(8.9, 14))
    p.drawLine(QPointF(11.4, 9), QPointF(11.1, 14))


def _sun(p: QPainter, c: str) -> None:
    p.drawEllipse(QPointF(10, 10), 3.6, 3.6)
    for i in range(8):
        angle = math.radians(i * 45)
        p.drawLine(
            QPointF(10 + 6.0 * math.cos(angle), 10 + 6.0 * math.sin(angle)),
            QPointF(10 + 7.8 * math.cos(angle), 10 + 7.8 * math.sin(angle)),
        )


def _moon(p: QPainter, c: str) -> None:
    outer = QPainterPath()
    outer.addEllipse(QRectF(3.2, 2.6, 14.2, 14.8))
    inner = QPainterPath()
    inner.addEllipse(QRectF(7.4, 0.6, 13.0, 13.2))
    crescent = outer.subtracted(inner)
    _fill(p, c)
    p.drawPath(crescent)


def _book(p: QPainter, c: str) -> None:
    path = QPainterPath()
    path.moveTo(4.4, 3.6)
    path.lineTo(15.6, 3.6)
    path.quadTo(16.2, 3.6, 16.2, 4.2)
    path.lineTo(16.2, 16.0)
    path.quadTo(16.2, 16.6, 15.6, 16.6)
    path.lineTo(4.4, 16.6)
    path.quadTo(3.8, 16.6, 3.8, 16.0)
    path.lineTo(3.8, 4.2)
    path.quadTo(3.8, 3.6, 4.4, 3.6)
    p.drawPath(path)
    p.drawLine(QPointF(7.4, 3.8), QPointF(7.4, 16.4))
    p.drawLine(QPointF(9.6, 7.2), QPointF(13.8, 7.2))
    p.drawLine(QPointF(9.6, 10.2), QPointF(12.8, 10.2))


def _page(p: QPainter, c: str) -> None:
    path = QPainterPath()
    path.moveTo(5, 3)
    path.lineTo(12.2, 3)
    path.lineTo(15.4, 6.2)
    path.lineTo(15.4, 17)
    path.lineTo(5, 17)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(12.2, 3.2), QPointF(12.2, 6.2))
    p.drawLine(QPointF(12.2, 6.2), QPointF(15.2, 6.2))
    p.drawLine(QPointF(7.6, 10.2), QPointF(12.8, 10.2))
    p.drawLine(QPointF(7.6, 13.2), QPointF(12.8, 13.2))


def _bullet_list(p: QPainter, c: str) -> None:
    _fill(p, c)
    for y in (5.6, 10, 14.4):
        p.drawEllipse(QPointF(4.6, y), 1.3, 1.3)
    p.setPen(_pen(c))
    p.setBrush(Qt.NoBrush)
    for y in (5.6, 10, 14.4):
        p.drawLine(QPointF(8.2, y), QPointF(16.4, y))


def _number_list(p: QPainter, c: str) -> None:
    p.setPen(_pen(c, 1.4))
    font = QFont("Segoe UI", -1)
    font.setPixelSize(5.8)
    font.setBold(True)
    p.setFont(font)
    for i, y in enumerate((5.9, 10, 14.1)):
        p.drawText(QRectF(2.2, y - 3.0, 4.6, 5.6), Qt.AlignCenter, str(i + 1))
    p.setFont(QFont())
    p.setPen(_pen(c))
    for y in (5.6, 10, 14.4):
        p.drawLine(QPointF(8.2, y), QPointF(16.4, y))


def _checklist(p: QPainter, c: str) -> None:
    p.drawRoundedRect(QRectF(3.0, 4.6, 8.2, 8.2), 1.8, 1.8)
    path = QPainterPath()
    path.moveTo(4.9, 8.7)
    path.lineTo(6.6, 10.4)
    path.lineTo(9.4, 6.9)
    p.drawPath(path)
    p.drawLine(QPointF(13.4, 6.4), QPointF(17.8, 6.4))
    p.drawLine(QPointF(13.4, 10.2), QPointF(17.8, 10.2))
    p.drawLine(QPointF(13.4, 14.0), QPointF(16.4, 14.0))


def _indent(p: QPainter, c: str, outdent: bool = False) -> None:
    p.drawLine(QPointF(3, 4.6), QPointF(17, 4.6))
    p.drawLine(QPointF(8.6, 10), QPointF(17, 10))
    p.drawLine(QPointF(8.6, 15.4), QPointF(17, 15.4))
    _fill(p, c)
    if outdent:
        p.drawPolygon(QPolygonF([QPointF(8.0, 10), QPointF(4.6, 7.2), QPointF(4.6, 12.8)]))
    else:
        p.drawPolygon(QPolygonF([QPointF(4.6, 10), QPointF(8.0, 7.2), QPointF(8.0, 12.8)]))


def _indent_icon(p: QPainter, c: str) -> None:
    _indent(p, c, False)


def _outdent_icon(p: QPainter, c: str) -> None:
    _indent(p, c, True)


def _align(p: QPainter, c: str, mode: str) -> None:
    widths = (14, 9.5, 14, 7.5)
    for i, w in enumerate(widths):
        y = 4.6 + i * 3.6
        if mode == "left":
            x = 3
        elif mode == "right":
            x = 17 - w
        else:
            x = 10 - w / 2
        p.drawLine(QPointF(x, y), QPointF(x + w, y))


def _align_left(p: QPainter, c: str) -> None:
    _align(p, c, "left")


def _align_center(p: QPainter, c: str) -> None:
    _align(p, c, "center")


def _align_right(p: QPainter, c: str) -> None:
    _align(p, c, "right")


def _image(p: QPainter, c: str) -> None:
    p.drawRoundedRect(QRectF(3, 4, 14, 12), 1.8, 1.8)
    p.drawEllipse(QPointF(7, 8), 1.25, 1.25)
    path = QPainterPath()
    path.moveTo(4.2, 14.2)
    path.lineTo(8.4, 10.4)
    path.lineTo(11.0, 12.7)
    path.lineTo(13.4, 9.8)
    path.lineTo(16.0, 12.6)
    p.drawPath(path)


def _table(p: QPainter, c: str) -> None:
    p.drawRoundedRect(QRectF(3, 4, 14, 12), 1.4, 1.4)
    p.drawLine(QPointF(3.4, 8), QPointF(16.6, 8))
    p.drawLine(QPointF(3.4, 12), QPointF(16.6, 12))
    p.drawLine(QPointF(8.0, 4.2), QPointF(8.0, 15.8))
    p.drawLine(QPointF(12.4, 4.2), QPointF(12.4, 15.8))


def _link(p: QPainter, c: str) -> None:
    p.save()
    p.translate(10, 10)
    p.rotate(-45)
    p.drawRoundedRect(QRectF(-8.2, -2.8, 9.4, 5.6), 2.8, 2.8)
    p.drawRoundedRect(QRectF(-1.2, -2.8, 9.4, 5.6), 2.8, 2.8)
    p.restore()


def _divider(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(3.4, 10), QPointF(16.6, 10))
    _fill(p, c)
    p.drawEllipse(QPointF(3.2, 10), 1.05, 1.05)
    p.drawEllipse(QPointF(16.8, 10), 1.05, 1.05)


def _code(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(7.8, 6.0), QPointF(3.6, 10))
    p.drawLine(QPointF(3.6, 10), QPointF(7.8, 14))
    p.drawLine(QPointF(12.2, 6.0), QPointF(16.4, 10))
    p.drawLine(QPointF(16.4, 10), QPointF(12.2, 14))
    p.drawLine(QPointF(11.2, 4.6), QPointF(8.8, 15.4))


def _quote(p: QPainter, c: str) -> None:
    font = QFont("Georgia", -1, QFont.Bold)
    font.setPixelSize(19)
    p.setFont(font)
    p.setPen(QColor(c))
    p.drawText(QRectF(1.2, 0.0, 18.0, 19.0), Qt.AlignLeft | Qt.AlignTop, "\u201c")


def _undo(p: QPainter, c: str) -> None:
    path = QPainterPath()
    path.moveTo(4.2, 10)
    path.lineTo(11.8, 10)
    path.cubicTo(16.4, 10, 16.4, 4.0, 11.8, 4.0)
    p.drawPath(path)
    p.drawLine(QPointF(4.2, 10), QPointF(7.4, 7.0))
    p.drawLine(QPointF(4.2, 10), QPointF(7.4, 13.0))


def _redo(p: QPainter, c: str) -> None:
    p.save()
    p.translate(20, 0)
    p.scale(-1, 1)
    _undo(p, c)
    p.restore()


def _pin(p: QPainter, c: str) -> None:
    path = QPainterPath()
    path.moveTo(7.4, 4.2)
    path.lineTo(12.6, 4.2)
    path.lineTo(11.6, 8.0)
    path.lineTo(14.4, 11.2)
    path.lineTo(5.6, 11.2)
    path.lineTo(8.4, 8.0)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(10, 11.4), QPointF(10, 17))


def _export(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(4, 11), QPointF(4, 16.4))
    p.drawLine(QPointF(4, 16.4), QPointF(16, 16.4))
    p.drawLine(QPointF(16, 16.4), QPointF(16, 11))
    p.drawLine(QPointF(10, 13.2), QPointF(10, 4))
    p.drawLine(QPointF(6.6, 7.2), QPointF(10, 3.8))
    p.drawLine(QPointF(13.4, 7.2), QPointF(10, 3.8))


def _import(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(4, 11), QPointF(4, 16.4))
    p.drawLine(QPointF(4, 16.4), QPointF(16, 16.4))
    p.drawLine(QPointF(16, 16.4), QPointF(16, 11))
    p.drawLine(QPointF(10, 3.6), QPointF(10, 12.6))
    p.drawLine(QPointF(6.6, 9.4), QPointF(10, 12.8))
    p.drawLine(QPointF(13.4, 9.4), QPointF(10, 12.8))


def _folder(p: QPainter, c: str) -> None:
    path = QPainterPath()
    path.moveTo(3.2, 6.2)
    path.quadTo(3.2, 5.2, 4.2, 5.2)
    path.lineTo(7.8, 5.2)
    path.lineTo(9.4, 7.2)
    path.lineTo(15.8, 7.2)
    path.quadTo(16.8, 7.2, 16.8, 8.2)
    path.lineTo(16.8, 14.8)
    path.quadTo(16.8, 15.8, 15.8, 15.8)
    path.lineTo(4.2, 15.8)
    path.quadTo(3.2, 15.8, 3.2, 14.8)
    path.closeSubpath()
    p.drawPath(path)


def _settings(p: QPainter, c: str) -> None:
    p.drawEllipse(QPointF(10, 10), 2.4, 2.4)
    for i in range(8):
        angle = math.radians(i * 45)
        p.drawLine(
            QPointF(10 + 4.6 * math.cos(angle), 10 + 4.6 * math.sin(angle)),
            QPointF(10 + 6.8 * math.cos(angle), 10 + 6.8 * math.sin(angle)),
        )


def _keyboard(p: QPainter, c: str) -> None:
    p.drawRoundedRect(QRectF(2.4, 6.0, 15.2, 8.6), 1.8, 1.8)
    p.setPen(_pen(c, 1.2))
    for y in (8.6, 10.9):
        for x in (5.2, 8.0, 10.8, 13.6):
            p.drawPoint(QPointF(x, y))
    p.drawLine(QPointF(6.4, 13.0), QPointF(13.6, 13.0))


def _info(p: QPainter, c: str) -> None:
    p.drawEllipse(QPointF(10, 10), 7.0, 7.0)
    _fill(p, c)
    p.drawEllipse(QPointF(10, 6.8), 1.0, 1.0)
    p.setPen(_pen(c, 1.7))
    p.drawLine(QPointF(10, 9.4), QPointF(10, 13.8))


def _check(p: QPainter, c: str) -> None:
    p.setPen(_pen(c, 2.0))
    p.drawLine(QPointF(4.4, 10.4), QPointF(8.4, 14.2))
    p.drawLine(QPointF(8.4, 14.2), QPointF(15.8, 5.8))


def _copy(p: QPainter, c: str) -> None:
    p.drawRoundedRect(QRectF(3.4, 3.4, 9.2, 9.2), 1.4, 1.4)
    p.drawRoundedRect(QRectF(7.4, 7.4, 9.2, 9.2), 1.4, 1.4)


def _calendar(p: QPainter, c: str) -> None:
    p.drawRoundedRect(QRectF(3.4, 5.0, 13.2, 12.0), 1.8, 1.8)
    p.drawLine(QPointF(3.6, 9.0), QPointF(16.4, 9.0))
    p.drawLine(QPointF(7.0, 3.4), QPointF(7.0, 6.6))
    p.drawLine(QPointF(13.0, 3.4), QPointF(13.0, 6.6))


def _outline(p: QPainter, c: str) -> None:
    for y, width in ((5.0, 11.0), (10.0, 8.0), (15.0, 12.0)):
        p.drawLine(QPointF(3.8, y), QPointF(4.0, y))
        p.drawLine(QPointF(7.0, y), QPointF(7.0 + width * 0.55, y))


def _print(p: QPainter, c: str) -> None:
    p.drawRoundedRect(QRectF(3.2, 7.0, 13.6, 7.6), 1.6, 1.6)
    p.drawRect(QRectF(6.0, 3.6, 8.0, 4.6))
    p.drawRect(QRectF(5.6, 12.0, 8.8, 4.6))
    _fill(p, c)
    p.drawEllipse(QPointF(14.3, 9.6), 0.8, 0.8)


def _paperclip(p: QPainter, c: str) -> None:
    path = QPainterPath()
    path.moveTo(7.2, 5.0)
    path.lineTo(7.2, 13.0)
    path.cubicTo(7.2, 16.2, 12.8, 16.2, 12.8, 13.0)
    path.lineTo(12.8, 6.0)
    path.cubicTo(12.8, 3.4, 9.4, 3.4, 9.4, 6.0)
    path.lineTo(9.4, 12.0)
    path.cubicTo(9.4, 13.2, 11.0, 13.2, 11.0, 12.0)
    path.lineTo(11.0, 6.8)
    p.drawPath(path)


def _text(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(4.2, 5.0), QPointF(15.8, 5.0))
    p.drawLine(QPointF(10.0, 5.0), QPointF(10.0, 15.2))
    p.drawLine(QPointF(7.2, 15.2), QPointF(12.8, 15.2))


def _tag(p: QPainter, c: str) -> None:
    path = QPainterPath()
    path.moveTo(3.4, 3.6)
    path.lineTo(9.2, 3.6)
    path.lineTo(16.6, 11.0)
    path.lineTo(11.0, 16.6)
    path.lineTo(3.4, 9.0)
    path.closeSubpath()
    p.drawPath(path)
    p.setBrush(QColor(c))
    p.drawEllipse(QPointF(7.1, 7.1), 1.15, 1.15)
    p.setBrush(Qt.NoBrush)


def _pen_icon(p: QPainter, c: str) -> None:
    path = QPainterPath()
    path.moveTo(3.2, 15.4)
    path.lineTo(5.0, 17.0)
    path.lineTo(16.2, 5.8)
    path.lineTo(13.6, 3.2)
    path.lineTo(3.2, 13.6)
    path.closeSubpath()
    p.drawPath(path)
    p.drawLine(QPointF(11.8, 5.8), QPointF(14.2, 8.2))
    p.drawLine(QPointF(5.6, 12.6), QPointF(7.6, 14.6))


def _eraser(p: QPainter, c: str) -> None:
    p.save()
    p.translate(10, 10)
    p.rotate(-42)
    p.drawRoundedRect(QRectF(-6.4, -3.2, 12.8, 6.4), 1.8, 1.8)
    p.drawLine(QPointF(-1.4, -3.0), QPointF(-1.4, 3.0))
    p.restore()


def _shape_line(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(4.0, 16.0), QPointF(16.0, 4.0))


def _shape_arrow(p: QPainter, c: str) -> None:
    p.drawLine(QPointF(4.0, 16.0), QPointF(16.0, 4.0))
    p.drawLine(QPointF(16.0, 4.0), QPointF(10.4, 5.0))
    p.drawLine(QPointF(16.0, 4.0), QPointF(15.0, 9.6))


def _shape_rect(p: QPainter, c: str) -> None:
    p.drawRoundedRect(QRectF(3.8, 5.0, 12.4, 10.0), 1.6, 1.6)


def _shape_ellipse(p: QPainter, c: str) -> None:
    p.drawEllipse(QRectF(3.8, 5.0, 12.4, 10.0))


def _shape_triangle(p: QPainter, c: str) -> None:
    p.drawPolygon(
        QPolygonF(
            [
                QPointF(10.0, 3.8),
                QPointF(16.4, 16.2),
                QPointF(3.6, 16.2),
            ]
        )
    )


def _format_painter(p: QPainter, c: str) -> None:
    p.drawRoundedRect(QRectF(3.6, 3.8, 12.8, 6.0), 1.6, 1.6)
    p.drawLine(QPointF(10.0, 9.8), QPointF(10.0, 12.0))
    p.drawLine(QPointF(10.0, 12.0), QPointF(7.0, 14.8))
    p.drawLine(QPointF(7.0, 14.8), QPointF(7.0, 17.0))
    p.drawLine(QPointF(7.0, 17.0), QPointF(13.0, 17.0))


_DRAWERS = {
    "plus": _plus,
    "minus": _minus,
    "search": _search,
    "close": _close,
    "more": _more,
    "chevron-down": _chevron_down,
    "chevron-right": _chevron_right,
    "chevron-left": _chevron_left,
    "chevron-up": _chevron_up,
    "trash": _trash,
    "sun": _sun,
    "moon": _moon,
    "book": _book,
    "page": _page,
    "bullet-list": _bullet_list,
    "number-list": _number_list,
    "checklist": _checklist,
    "indent": _indent_icon,
    "outdent": _outdent_icon,
    "align-left": _align_left,
    "align-center": _align_center,
    "align-right": _align_right,
    "image": _image,
    "table": _table,
    "link": _link,
    "divider": _divider,
    "code": _code,
    "quote": _quote,
    "pen": _pen_icon,
    "eraser": _eraser,
    "format-painter": _format_painter,
    "shape-line": _shape_line,
    "shape-arrow": _shape_arrow,
    "shape-rect": _shape_rect,
    "shape-ellipse": _shape_ellipse,
    "shape-triangle": _shape_triangle,
    "undo": _undo,
    "redo": _redo,
    "pin": _pin,
    "export": _export,
    "import": _import,
    "folder": _folder,
    "settings": _settings,
    "keyboard": _keyboard,
    "info": _info,
    "check": _check,
    "copy": _copy,
    "calendar": _calendar,
    "tag": _tag,
    "outline": _outline,
    "print": _print,
    "paperclip": _paperclip,
    "text": _text,
}
