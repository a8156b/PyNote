"""回收站：恢复或永久删除已删除的页面。"""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QStyle,
    QStyledItemDelegate,
    QVBoxLayout,
    QWidget,
)

from .dialogs import confirm
from .icons import Icons
from .store import Store
from .theme import Theme, UI_FONT
from .utils import relative_time


def _font(size: float, bold: bool = False) -> QFont:
    font = QFont(UI_FONT)
    font.setPixelSize(int(round(size)))
    font.setBold(bold)
    return font


class TrashDelegate(QStyledItemDelegate):
    def __init__(self, theme: Theme, parent=None) -> None:
        super().__init__(parent)
        self.theme = theme

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(560, 62)

    def paint(self, painter: QPainter, option, index) -> None:
        data = index.data(Qt.UserRole) or {}
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect).adjusted(8, 2, -8, -2)
        selected = bool(option.state & QStyle.State_Selected)
        if selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme.c["accent_soft"]))
            painter.drawRoundedRect(rect, 8, 8)
        elif option.state & QStyle.State_MouseOver:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme.c["hover"]))
            painter.drawRoundedRect(rect, 8, 8)

        left = rect.left() + 14
        painter.setFont(_font(12.5, True))
        painter.setPen(QColor(self.theme.c["text"]))
        title_rect = QRectF(left, rect.top() + 8, rect.width() - 28, 18)
        metrics = QFontMetrics(painter.font())
        title = data.get("title") or "无标题页面"
        painter.drawText(
            title_rect, Qt.AlignVCenter | Qt.AlignLeft, metrics.elidedText(title, Qt.ElideRight, int(title_rect.width()))
        )

        painter.setFont(_font(10))
        painter.setPen(QColor(self.theme.c["muted"]))
        crumb = f"{data.get('notebook_name', '')}  ›  {data.get('section_name', '')}"
        painter.drawText(QRectF(left, rect.top() + 30, rect.width() - 28, 14), Qt.AlignVCenter | Qt.AlignLeft, crumb)

        painter.setFont(_font(9.5))
        painter.setPen(QColor(self.theme.c["muted"]))
        removed = relative_time(data.get("deleted_at"))
        painter.drawText(
            QRectF(rect.right() - 150, rect.top() + 30, 136, 14),
            Qt.AlignVCenter | Qt.AlignRight,
            f"删除于 {removed}" if removed else "已删除",
        )
        painter.restore()


class TrashDialog(QDialog):
    changed = Signal()

    def __init__(self, parent: QWidget | None, store: Store, icons: Icons, theme: Theme) -> None:
        super().__init__(parent)
        self.store = store
        self.icons = icons
        self.theme = theme
        self.setWindowTitle("回收站")
        self.setModal(True)
        self.resize(660, 500)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._build_ui()
        self._reload()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)

        title = QLabel("回收站", self)
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        self.hint = QLabel("", self)
        self.hint.setObjectName("DialogHint")
        layout.addWidget(self.hint)

        self.list = QListWidget(self)
        self.list.setObjectName("TrashList")
        self.list.setItemDelegate(TrashDelegate(self.theme, self.list))
        self.list.setMouseTracking(True)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.setContextMenuPolicy(Qt.NoContextMenu)
        layout.addWidget(self.list, 1)

        self.empty_label = QLabel("回收站是空的", self)
        self.empty_label.setObjectName("EmptyHint")
        self.empty_label.setAlignment(Qt.AlignCenter)
        self.empty_label.hide()
        layout.addWidget(self.empty_label)

        button_row = QHBoxLayout()
        button_row.setSpacing(8)
        self.btn_restore = QPushButton("恢复", self)
        self.btn_restore.clicked.connect(self._restore)
        self.btn_delete = QPushButton("永久删除", self)
        self.btn_delete.clicked.connect(self._delete_forever)
        self.btn_delete.setStyleSheet("color: #c0392b;")
        self.btn_empty = QPushButton("清空回收站", self)
        self.btn_empty.clicked.connect(self._empty_all)
        button_row.addWidget(self.btn_restore)
        button_row.addWidget(self.btn_delete)
        button_row.addWidget(self.btn_empty)
        button_row.addStretch(1)
        close = QPushButton("关闭", self)
        close.clicked.connect(self.accept)
        close.setDefault(True)
        button_row.addWidget(close)
        layout.addLayout(button_row)
        self.list.itemSelectionChanged.connect(self._update_buttons)
        self.list.itemDoubleClicked.connect(lambda _: self._restore())

    def _reload(self) -> None:
        items = self.store.list_trash()
        self.list.clear()
        for page in items:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, page)
            item.setSizeHint(QSize(560, 62))
            item.setToolTip(page.get("title") or "无标题页面")
            self.list.addItem(item)
        has_items = bool(items)
        self.empty_label.setVisible(not has_items)
        self.list.setVisible(has_items)
        self.hint.setText(f"共 {len(items)} 个页面。恢复后页面会回到原来的分区。" if has_items else "删除的页面会先放在这里。")
        self._update_buttons()

    def _current(self) -> dict | None:
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _update_buttons(self) -> None:
        self.btn_restore.setEnabled(self._current() is not None)
        self.btn_delete.setEnabled(self._current() is not None)
        self.btn_empty.setEnabled(self.list.count() > 0)

    def _restore(self) -> None:
        page = self._current()
        if not page:
            return
        self.store.restore_page(int(page["id"]))
        self.changed.emit()
        self._reload()

    def _delete_forever(self) -> None:
        page = self._current()
        if not page:
            return
        if not confirm(
            self,
            "永久删除",
            f"确定要永久删除「{page.get('title') or '无标题页面'}」吗？",
            "此操作无法撤销。",
            ok_text="永久删除",
        ):
            return
        self.store.delete_page_forever(int(page["id"]))
        self.changed.emit()
        self._reload()

    def _empty_all(self) -> None:
        if not self.list.count():
            return
        if not confirm(
            self,
            "清空回收站",
            f"确定要永久删除回收站中的 {self.list.count()} 个页面吗？",
            "此操作无法撤销。",
            ok_text="清空",
        ):
            return
        self.store.empty_trash()
        self.changed.emit()
        self._reload()
