"""页面大纲：从标题 1/2/3 生成目录，点击跳转到正文位置。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QTextDocument
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QStyle,
    QStyledItemDelegate,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .icons import Icons
from .theme import Theme, UI_FONT


def _first_char_format(block):
    fmt = block.charFormat()
    if fmt.fontPointSize() > 0:
        return fmt
    iterator = block.begin()
    if not iterator.atEnd():
        fragment = iterator.fragment()
        if fragment.isValid():
            return fragment.charFormat()
    return fmt


def heading_level(block) -> int:
    """按编辑器使用的字号/粗体规则识别 1/2/3 级标题。"""
    try:
        level = int(block.blockFormat().headingLevel())
    except (AttributeError, TypeError, ValueError):
        level = 0
    if 1 <= level <= 3:
        return level
    fmt = _first_char_format(block)
    size = fmt.fontPointSize()
    if size <= 0:
        return 0
    if size >= 18.0:
        return 1
    if size >= 14.5:
        return 2
    if size >= 12.4 and fmt.fontWeight() >= QFont.Bold:
        return 3
    return 0


def extract_headings(document: QTextDocument) -> list[dict]:
    headings: list[dict] = []
    block = document.begin()
    while block.isValid():
        text = block.text().strip()
        if text:
            level = heading_level(block)
            if level:
                headings.append(
                    {
                        "level": level,
                        "text": text,
                        "position": int(block.position()),
                        "line": int(block.blockNumber()),
                    }
                )
        block = block.next()
    return headings


def extract_headings_from_html(html: str) -> list[dict]:
    document = QTextDocument()
    font = QFont(UI_FONT)
    font.setPointSizeF(11.0)
    document.setDefaultFont(font)
    document.setHtml(html or "")
    return extract_headings(document)


class OutlineDelegate(QStyledItemDelegate):
    def __init__(self, theme: Theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(200, 34)

    def paint(self, painter: QPainter, option, index) -> None:
        data = index.data(Qt.UserRole) or {}
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect).adjusted(5, 2, -5, -2)
        if option.state & QStyle.State_Selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme.c["accent_soft"]))
            painter.drawRoundedRect(rect, 6, 6)
        elif option.state & QStyle.State_MouseOver:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme.c["hover"]))
            painter.drawRoundedRect(rect, 6, 6)

        level = int(data.get("level", 0))
        if level == 0:
            painter.setFont(QFont(UI_FONT, 9))
            painter.setPen(QColor(self.theme.c["muted"]))
            painter.drawText(rect, Qt.AlignCenter, data.get("text", ""))
            painter.restore()
            return

        indent = (level - 1) * 14
        left = rect.left() + 10 + indent
        color = (
            self.theme.c["text"]
            if level == 1
            else self.theme.c["dim"]
            if level == 2
            else self.theme.c["muted"]
        )
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(self.theme.c["accent"] if level == 1 else self.theme.c["border_strong"]))
        painter.drawRoundedRect(QRectF(left - 7, rect.center().y() - 2, 3, 4), 1.2, 1.2)

        font = QFont(UI_FONT)
        font.setPixelSize(13 if level == 1 else 12 if level == 2 else 11)
        font.setBold(level == 1)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        painter.setPen(QColor(color))
        text_rect = QRectF(left + 5, rect.top(), rect.right() - left - 10, rect.height())
        text = metrics.elidedText(str(data.get("text", "")), Qt.ElideRight, int(text_rect.width()))
        painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, text)
        painter.restore()


class OutlinePanel(QWidget):
    headingActivated = Signal(int)
    closeRequested = Signal()

    def __init__(self, theme: Theme, icons: Icons, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.icons = icons
        self.setObjectName("OutlinePanel")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._build_ui()

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame(self)
        header.setObjectName("OutlineHeader")
        layout = QHBoxLayout(header)
        layout.setContentsMargins(12, 8, 8, 8)
        layout.setSpacing(4)
        title = QLabel("页面大纲", header)
        title.setObjectName("PaneTitle")
        layout.addWidget(title)
        layout.addStretch(1)
        self.close_button = QToolButton(header)
        self.close_button.setIcon(self.icons.icon("close", 14, self.theme.c["dim"]))
        self.close_button.setFixedSize(24, 24)
        self.close_button.setCursor(Qt.PointingHandCursor)
        self.close_button.setToolTip("关闭大纲")
        self.close_button.clicked.connect(self.closeRequested.emit)
        layout.addWidget(self.close_button)
        root.addWidget(header)

        self.list = QListWidget(self)
        self.list.setObjectName("OutlineList")
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setMouseTracking(True)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._delegate = OutlineDelegate(self.theme, self.list)
        self.list.setItemDelegate(self._delegate)
        self.list.itemClicked.connect(self._on_item)
        self.list.itemActivated.connect(self._on_item)
        root.addWidget(self.list, 1)

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self._delegate.set_theme(theme)
        self.close_button.setIcon(self.icons.icon("close", 14, theme.c["dim"]))
        self.list.viewport().update()

    def set_headings(self, headings: list[dict]) -> None:
        scroll = self.list.verticalScrollBar().value()
        self.list.clear()
        if not headings:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, {})
            item.setFlags(Qt.NoItemFlags)
            item.setSizeHint(QSize(200, 70))
            self.list.addItem(item)
            self.list.verticalScrollBar().setValue(0)
            return
        for heading in headings:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, heading)
            item.setSizeHint(QSize(200, 34))
            item.setToolTip(heading["text"])
            self.list.addItem(item)
        self.list.verticalScrollBar().setValue(scroll)

    def _on_item(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.UserRole)
        if isinstance(data, dict) and "position" in data:
            self.headingActivated.emit(int(data["position"]))
