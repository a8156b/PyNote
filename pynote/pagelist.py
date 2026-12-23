"""中间栏：当前分区的页面列表。"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QFrame,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QPushButton,
    QStackedWidget,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .config import SECTION_COLORS, SECTION_COLOR_NAMES
from .delegates import PageDelegate
from .icons import swatch_icon
from .icons import Icons
from .theme import Theme


class PageListWidget(QListWidget):
    deletePressed = Signal()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key_Delete:
            self.deletePressed.emit()
            return
        super().keyPressEvent(event)


class PagePane(QWidget):
    pageSelected = Signal(int)
    newPageRequested = Signal()
    renamePageRequested = Signal(int)
    duplicatePageRequested = Signal(int)
    deletePageRequested = Signal(int)
    togglePinRequested = Signal(int)
    movePageRequested = Signal(int)
    exportPageRequested = Signal(int)
    pagesReordered = Signal(list)
    templateRequested = Signal()
    batchMoveRequested = Signal(list)
    batchAddTagsRequested = Signal(list)
    batchRemoveTagsRequested = Signal(list)
    batchDeleteRequested = Signal(list)
    batchExportRequested = Signal(list, str)
    sectionRenameRequested = Signal()
    sectionDeleteRequested = Signal()
    sectionColorRequested = Signal(str)

    def __init__(self, theme: Theme, icons: Icons, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("PagePane")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self.theme = theme
        self.icons = icons
        self.pages: list[dict] = []
        self._updating = False
        self._section: dict | None = None
        self._tag_mode = False
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame(self)
        header.setObjectName("PaneHeader")
        head_layout = QHBoxLayout(header)
        head_layout.setContentsMargins(16, 14, 10, 10)
        head_layout.setSpacing(6)

        title_box = QVBoxLayout()
        title_box.setContentsMargins(0, 0, 0, 0)
        title_box.setSpacing(1)
        self.title_label = QLabel("页面", header)
        self.title_label.setObjectName("PaneTitle")
        self.count_label = QLabel("", header)
        self.count_label.setObjectName("PaneSub")
        title_box.addWidget(self.title_label)
        title_box.addWidget(self.count_label)
        head_layout.addLayout(title_box)
        head_layout.addStretch(1)

        self.more_button = QToolButton(header)
        self.more_button.setIcon(self.icons.icon("more", 16))
        self.more_button.setIconSize(QSize(16, 16))
        self.more_button.setFixedSize(26, 26)
        self.more_button.setCursor(Qt.PointingHandCursor)
        self.more_button.setToolTip("分区操作")
        self.more_button.clicked.connect(self._show_section_menu)
        head_layout.addWidget(self.more_button)
        root.addWidget(header)

        self.stack = QStackedWidget(self)
        self.list = PageListWidget(self.stack)
        self.list.setObjectName("PageList")
        self.list.setItemDelegate(PageDelegate(self.theme, self.icons, self.list))
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setMouseTracking(True)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.list.setDefaultDropAction(Qt.MoveAction)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.setSpacing(0)
        self.list.customContextMenuRequested.connect(self._page_menu)
        self.list.currentRowChanged.connect(self._on_row_changed)
        self.list.itemSelectionChanged.connect(self._on_selection_changed)
        self.list.itemDoubleClicked.connect(lambda item: self.renamePageRequested.emit(int(item.data(Qt.UserRole)["id"])))
        self.list.model().rowsMoved.connect(self._on_rows_moved)
        self.list.deletePressed.connect(self._delete_current)
        self.stack.addWidget(self.list)

        empty = QWidget(self.stack)
        empty_layout = QVBoxLayout(empty)
        empty_layout.setContentsMargins(18, 0, 18, 0)
        empty_layout.addStretch(1)
        empty_icon = QLabel(empty)
        empty_icon.setPixmap(self.icons.icon("page", 34, self.theme.c["muted"]).pixmap(34, 34))
        empty_icon.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(empty_icon)
        empty_layout.addSpacing(8)
        empty_title = QLabel("这个分区还没有页面", empty)
        empty_title.setObjectName("PaneSub")
        empty_title.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(empty_title)
        empty_layout.addSpacing(2)
        empty_hint = QLabel("点击下方按钮开始记录", empty)
        empty_hint.setObjectName("PaneSub")
        empty_hint.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(empty_hint)
        empty_layout.addStretch(1)
        self._empty_icon = empty_icon
        self.stack.addWidget(empty)
        root.addWidget(self.stack, 1)

        footer = QFrame(self)
        footer.setObjectName("PageFooter")
        foot_layout = QHBoxLayout(footer)
        foot_layout.setContentsMargins(12, 8, 12, 12)
        self.new_button = QPushButton("新建页面", footer)
        self.new_button.setObjectName("NewPageButton")
        self.new_button.setCursor(Qt.PointingHandCursor)
        self.new_button.setIcon(self.icons.icon("plus", 14))
        self.new_button.setIconSize(QSize(14, 14))
        self.new_button.clicked.connect(self.newPageRequested.emit)
        foot_layout.addWidget(self.new_button)
        root.addWidget(footer)


    # ------------------------------------------------------------------ 数据
    def set_section(self, section: dict | None, pages: list[dict], current_page: int | None) -> None:
        self._section = section
        self._tag_mode = False
        self.more_button.setVisible(True)
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        self.title_label.setText(section["name"] if section else "页面")
        self._populate(pages, current_page)

    def set_tag_view(self, name: str, pages: list[dict], current_page: int | None) -> None:
        self._section = None
        self._tag_mode = True
        self.more_button.setVisible(False)
        self.list.setDragDropMode(QAbstractItemView.NoDragDrop)
        self.title_label.setText(f"# {name}")
        self._populate(pages, current_page)

    def _populate(self, pages: list[dict], current_page: int | None) -> None:
        self.pages = pages
        if not pages:
            self.count_label.setText("没有匹配的页面")
        else:
            self.count_label.setText(f"{len(pages)} 个页面")
        self._updating = True
        try:
            self.list.clear()
            for page in pages:
                item = QListWidgetItem()
                item.setData(Qt.UserRole, page)
                item.setSizeHint(QSize(220, 74))
                item.setToolTip(page.get("title") or "无标题页面")
                self.list.addItem(item)
            index = self._index_of(current_page)
            if index >= 0:
                self.list.setCurrentRow(index)
            else:
                self.list.clearSelection()
                self.list.setCurrentRow(-1)
        finally:
            self._updating = False
        self.stack.setCurrentIndex(0 if pages else 1)
        self._update_count()

    def update_page(self, page: dict) -> None:
        for i, existing in enumerate(self.pages):
            if existing["id"] == page["id"]:
                self.pages[i] = page
                item = self.list.item(i)
                if item:
                    item.setData(Qt.UserRole, page)
                    item.setToolTip(page.get("title") or "无标题页面")
                    self.list.viewport().update()
                return

    def select_page(self, page_id: int) -> None:
        index = self._index_of(page_id)
        self._updating = True
        try:
            if index >= 0:
                self.list.setCurrentRow(index)
        finally:
            self._updating = False
        if index >= 0:
            self.list.scrollToItem(self.list.item(index), QAbstractItemView.EnsureVisible)

    def current_page(self) -> dict | None:
        item = self.list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def _index_of(self, page_id: int | None) -> int:
        if page_id is None:
            return -1
        for i, page in enumerate(self.pages):
            if page["id"] == page_id:
                return i
        return -1

    # ------------------------------------------------------------------ 事件
    def selected_page_ids(self) -> list[int]:
        ids: list[int] = []
        for item in self.list.selectedItems():
            page_id = int(item.data(Qt.UserRole)["id"])
            if page_id not in ids:
                ids.append(page_id)
        if not ids:
            page = self.current_page()
            if page:
                ids.append(int(page["id"]))
        return ids

    def _on_selection_changed(self) -> None:
        self._update_count()

    def _update_count(self) -> None:
        if not self.pages:
            return
        selected = len(self.list.selectedItems())
        if selected > 1:
            self.count_label.setText(f"{len(self.pages)} 个页面 · 已选 {selected}")
        else:
            self.count_label.setText(f"{len(self.pages)} 个页面")

    def _on_row_changed(self, row: int) -> None:
        if self._updating or row < 0:
            return
        item = self.list.item(row)
        if item:
            self.pageSelected.emit(int(item.data(Qt.UserRole)["id"]))

    def _on_rows_moved(self, *_args) -> None:
        QTimer.singleShot(0, self._emit_order)

    def _emit_order(self) -> None:
        order = []
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item:
                order.append(int(item.data(Qt.UserRole)["id"]))
        if order:
            self.pages.sort(key=lambda p: order.index(p["id"]) if p["id"] in order else 999)
            self.pagesReordered.emit(order)

    def _delete_current(self) -> None:
        ids = self.selected_page_ids()
        if len(ids) > 1:
            self.batchDeleteRequested.emit(ids)
        elif ids:
            self.deletePageRequested.emit(ids[0])

    def _show_section_menu(self) -> None:
        if self._tag_mode:
            return
        menu = QMenu(self)
        menu.addAction(self.icons.icon("plus", 16), "新建页面", self.newPageRequested.emit)
        menu.addAction(self.icons.icon("page", 16), "从模板新建页面…", self.templateRequested.emit)
        menu.addSeparator()
        menu.addAction("重命名分区", self.sectionRenameRequested.emit)
        color_menu = menu.addMenu("分区颜色")
        for color in SECTION_COLORS:
            action = color_menu.addAction(swatch_icon(color, 14), SECTION_COLOR_NAMES.get(color, ""))
            action.triggered.connect(lambda _=False, c=color: self.sectionColorRequested.emit(c))
        menu.addSeparator()
        menu.addAction("删除分区", self.sectionDeleteRequested.emit)
        menu.exec(self.more_button.mapToGlobal(QPoint(0, self.more_button.height() + 2)))

    def _page_menu(self, pos: QPoint) -> None:
        item = self.list.itemAt(pos)
        if item is None:
            return
        page = item.data(Qt.UserRole)
        page_id = int(page["id"])
        ids = self.selected_page_ids()
        if page_id not in ids:
            self.list.clearSelection()
            item.setSelected(True)
            self.list.setCurrentItem(item)
            ids = [page_id]
        menu = QMenu(self)
        menu.addAction(self.icons.icon("plus", 16), "新建页面", self.newPageRequested.emit)
        menu.addAction(self.icons.icon("page", 16), "从模板新建页面…", self.templateRequested.emit)
        menu.addSeparator()
        if len(ids) > 1:
            header = menu.addAction(f"已选择 {len(ids)} 个页面")
            header.setEnabled(False)
            menu.addAction(
                self.icons.icon("folder", 16),
                "批量移动到分区…",
                lambda: self.batchMoveRequested.emit(ids),
            )
            menu.addAction("批量添加标签…", lambda: self.batchAddTagsRequested.emit(ids))
            menu.addAction("批量移除标签…", lambda: self.batchRemoveTagsRequested.emit(ids))
            export_menu = menu.addMenu(self.icons.icon("export", 16), "批量导出")
            for label, kind in (("HTML", "html"), ("Markdown", "md"), ("PDF", "pdf"), ("Word DOCX", "docx")):
                action = export_menu.addAction(label)
                action.triggered.connect(lambda _=False, k=kind: self.batchExportRequested.emit(ids, k))
            menu.addSeparator()
            menu.addAction(
                self.icons.icon("trash", 16),
                f"删除这 {len(ids)} 个页面",
                lambda: self.batchDeleteRequested.emit(ids),
            )
            menu.exec(self.list.viewport().mapToGlobal(pos))
            return
        menu.addAction("重命名页面", lambda: self.renamePageRequested.emit(page_id)).setShortcut("F2")
        menu.addAction(self.icons.icon("copy", 16), "复制页面", lambda: self.duplicatePageRequested.emit(page_id))
        pin_text = "取消置顶" if page.get("pinned") else "置顶页面"
        menu.addAction(self.icons.icon("pin", 16), pin_text, lambda: self.togglePinRequested.emit(page_id))
        menu.addAction(self.icons.icon("folder", 16), "移动到分区…", lambda: self.movePageRequested.emit(page_id))
        menu.addAction(self.icons.icon("export", 16), "导出页面…", lambda: self.exportPageRequested.emit(page_id))
        menu.addSeparator()
        menu.addAction(self.icons.icon("trash", 16), "删除页面", lambda: self.deletePageRequested.emit(page_id))
        menu.exec(self.list.viewport().mapToGlobal(pos))

    # ------------------------------------------------------------------ 主题
    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.list.itemDelegate().set_theme(theme)
        self.more_button.setIcon(self.icons.icon("more", 16))
        self.new_button.setIcon(self.icons.icon("plus", 14))
        self._empty_icon.setPixmap(self.icons.icon("page", 34, theme.c["muted"]).pixmap(34, 34))
        self.list.viewport().update()
