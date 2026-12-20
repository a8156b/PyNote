"""三栏列表的绘制委托：笔记本、分区、页面。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QStyle, QStyledItemDelegate

from .icons import Icons
from .theme import Theme, UI_FONT
from .utils import relative_time


def _font(size: float, bold: bool = False, family: str = UI_FONT) -> QFont:
    font = QFont(family)
    font.setPixelSize(int(round(size)))
    font.setBold(bold)
    return font


class BaseDelegate(QStyledItemDelegate):
    def __init__(self, theme: Theme, icons: Icons, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.icons = icons

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme

    def _bg(self, painter: QPainter, rect: QRectF, option, radius: float = 7.0, selected_color: str | None = None) -> None:
        painter.setPen(Qt.NoPen)
        if option.state & QStyle.State_Selected:
            painter.setBrush(QColor(selected_color or self.theme.c["accent_soft"]))
            painter.drawRoundedRect(rect, radius, radius)
        elif option.state & QStyle.State_MouseOver:
            painter.setBrush(QColor(self.theme.c["hover"]))
            painter.drawRoundedRect(rect, radius, radius)


class NotebookDelegate(BaseDelegate):
    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(180, 34)

    def paint(self, painter: QPainter, option, index) -> None:
        data = index.data(Qt.UserRole) or {}
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(option.rect).adjusted(7, 2, -7, -2)
        selected = bool(option.state & QStyle.State_Selected)
        self._bg(painter, rect, option, 7)
        color = self.theme.c["accent"] if selected else self.theme.c["dim"]
        icon = self.icons.icon("book", 16, color)
        icon.paint(painter, int(rect.left() + 7), int(rect.center().y() - 8), 16, 16)

        painter.setFont(_font(12.5, selected))
        painter.setPen(QColor(self.theme.c["text"]))
        text_rect = QRectF(rect.left() + 30, rect.top(), rect.width() - 40, rect.height())
        metrics = QFontMetrics(painter.font())
        name = metrics.elidedText(data.get("name", ""), Qt.ElideRight, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, name)
        painter.restore()


class SectionDelegate(BaseDelegate):
    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(180, 34)

    def paint(self, painter: QPainter, option, index) -> None:
        data = index.data(Qt.UserRole) or {}
        color = QColor(data.get("color") or self.theme.c["accent"])
        selected = bool(option.state & QStyle.State_Selected)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(option.rect).adjusted(7, 2, -7, -2)
        hovered = bool(option.state & QStyle.State_MouseOver)
        if selected:
            tint = QColor(color)
            tint.setAlpha(46 if self.theme.is_dark else 32)
            painter.setPen(Qt.NoPen)
            painter.setBrush(tint)
            painter.drawRoundedRect(rect, 7, 7)
            painter.setBrush(color)
            painter.drawRoundedRect(QRectF(rect.left() + 4, rect.center().y() - 9, 3, 18), 1.5, 1.5)
        elif hovered:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme.c["hover"]))
            painter.drawRoundedRect(rect, 7, 7)

        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(QRectF(rect.left() + 11, rect.center().y() - 4.5, 9, 9), 2.6, 2.6)

        painter.setFont(_font(12.5, selected))
        painter.setPen(QColor(self.theme.c["text"] if selected else self.theme.c["text"]))
        count = data.get("page_count", 0)
        available = rect.width() - 38 - (26 if count else 4)
        metrics = QFontMetrics(painter.font())
        name = metrics.elidedText(data.get("name", ""), Qt.ElideRight, int(available))
        painter.drawText(
            QRectF(rect.left() + 28, rect.top(), available, rect.height()),
            Qt.AlignVCenter | Qt.AlignLeft,
            name,
        )
        if count:
            painter.setFont(_font(10.5))
            painter.setPen(QColor(self.theme.c["muted"]))
            painter.drawText(
                QRectF(rect.right() - 34, rect.top(), 26, rect.height()),
                Qt.AlignVCenter | Qt.AlignRight,
                str(count),
            )
        painter.restore()


class PageDelegate(BaseDelegate):
    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(220, 74)

    def paint(self, painter: QPainter, option, index) -> None:
        data = index.data(Qt.UserRole) or {}
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, True)
        rect = QRectF(option.rect).adjusted(6, 2, -6, -2)
        selected = bool(option.state & QStyle.State_Selected)
        if selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme.c["accent_soft"]))
            painter.drawRoundedRect(rect, 8, 8)
            painter.setBrush(QColor(self.theme.c["accent"]))
            painter.drawRoundedRect(
                QRectF(rect.left() + 3, rect.top() + 14, 3, rect.height() - 28), 1.5, 1.5
            )
        elif option.state & QStyle.State_MouseOver:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme.c["hover"]))
            painter.drawRoundedRect(rect, 8, 8)

        title = data.get("title") or "无标题页面"
        text = (data.get("text") or "").strip()
        lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
        if lines and lines[0] == data.get("title"):
            lines = lines[1:]
        preview = " ".join(" ".join(lines).split()) if lines else ""
        pinned = bool(data.get("pinned"))

        left = rect.left() + 14
        pinned_width = 0
        if pinned:
            icon = self.icons.icon("pin", 12, self.theme.c["accent"])
            icon.paint(painter, int(left), int(rect.top() + 12), 12, 12)
            pinned_width = 17

        time_text = relative_time(data.get("updated_at"))
        painter.setFont(_font(9.5))
        painter.setPen(QColor(self.theme.c["muted"]))
        time_rect = QRectF(rect.right() - 82, rect.top() + 9, 70, 16)
        painter.drawText(time_rect, Qt.AlignVCenter | Qt.AlignRight, time_text)

        title_rect = QRectF(
            left + pinned_width,
            rect.top() + 8,
            rect.right() - 86 - (left + pinned_width),
            20,
        )
        painter.setFont(_font(13, True))
        painter.setPen(QColor(self.theme.c["text"]))
        metrics = QFontMetrics(painter.font())
        painter.drawText(
            title_rect,
            Qt.AlignVCenter | Qt.AlignLeft,
            metrics.elidedText(title, Qt.ElideRight, int(title_rect.width())),
        )

        if preview:
            painter.setFont(_font(11))
            painter.setPen(QColor(self.theme.c["dim"] if selected else self.theme.c["muted"]))
            metrics = QFontMetrics(painter.font())
            preview_rect = QRectF(left, rect.top() + 34, rect.width() - (left - rect.left()) - 12, 17)
            painter.drawText(
                preview_rect,
                Qt.AlignVCenter | Qt.AlignLeft,
                metrics.elidedText(preview, Qt.ElideRight, int(preview_rect.width())),
            )

        tags = (data.get("tags") or "").strip()
        if tags:
            tag_text = "  ".join(
                "#" + part.strip() for part in tags.split(",") if part.strip()
            )
            painter.setFont(_font(9.5))
            painter.setPen(QColor(self.theme.c["accent"]))
            metrics = QFontMetrics(painter.font())
            tag_rect = QRectF(left, rect.top() + (50 if preview else 34), rect.width() - 20, 15)
            painter.drawText(
                tag_rect,
                Qt.AlignVCenter | Qt.AlignLeft,
                metrics.elidedText(tag_text, Qt.ElideRight, int(tag_rect.width())),
            )

        painter.setPen(QPen(QColor(self.theme.c["border"]), 1))
        if index.row() < (index.model().rowCount() - 1):
            painter.drawLine(
                int(rect.left() + 14), int(rect.bottom()), int(rect.right() - 14), int(rect.bottom())
            )
        painter.restore()
