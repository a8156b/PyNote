"""页面上的文字标注框绘制。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPen

from .theme import UI_FONT


def draw_text_box(
    painter: QPainter,
    rect: QRectF,
    data: dict,
    colors: dict,
    selected: bool = False,
) -> None:
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.TextAntialiasing)
    card = QRectF(rect)
    background = QColor(colors.get("panel") or "#faf9f7")
    background.setAlpha(238)
    painter.setPen(QPen(QColor(colors.get("accent") if selected else colors.get("border_strong")), 1.2))
    painter.setBrush(background)
    painter.drawRoundedRect(card, 8, 8)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(colors.get("accent_soft") or "#f0e6f8"))
    painter.drawRoundedRect(QRectF(card.left() + 8, card.top() + 10, 3, max(10.0, card.height() - 20)), 1.5, 1.5)

    font = QFont(UI_FONT)
    font.setPixelSize(13)
    painter.setFont(font)
    painter.setPen(QColor(colors.get("text") or "#252321"))
    text = str(data.get("text") or "文本标注")
    text_rect = QRectF(card.left() + 20, card.top() + 8, max(10.0, card.width() - 30), max(10.0, card.height() - 16))
    painter.drawText(text_rect, int(Qt.TextWordWrap | Qt.AlignLeft | Qt.AlignVCenter), text)
    painter.restore()
