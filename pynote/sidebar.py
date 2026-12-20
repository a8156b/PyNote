"""左侧导航栏：笔记本列表 + 分区列表。"""
from __future__ import annotations

from PySide6.QtCore import QPoint, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QAbstractItemView,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .config import SECTION_COLORS, SECTION_COLOR_NAMES
from .delegates import NotebookDelegate, SectionDelegate
from .icons import Icons, swatch_icon
from .theme import Theme


class Sidebar(QWidget):
    notebookSelected = Signal(int)
    sectionSelected = Signal(int)

    newNotebookRequested = Signal()
    newSectionRequested = Signal()
    newPageInSectionRequested = Signal(int)
    renameNotebookRequested = Signal(int)
    deleteNotebookRequested = Signal(int)
    renameSectionRequested = Signal(int)
    deleteSectionRequested = Signal(int)
    sectionColorRequested = Signal(int, str)
    notebooksReordered = Signal(list)
    sectionsReordered = Signal(list)
    tagSelected = Signal(int)
    tagCleared = Signal()
    tagRenameRequested = Signal(int)
    tagDeleteRequested = Signal(int)

    def __init__(self, theme: Theme, icons: Icons, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.icons = icons
        self.notebooks: list[dict] = []
        self.sections: list[dict] = []
        self.tags: list[dict] = []
        self._updating = False
        self._active_tag_id: int | None = None
        self._tag_pressed_active = False
        self.setObjectName("Sidebar")
        self.setAttribute(Qt.WA_StyledBackground, True)
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(8, 14, 8, 10)
        root.setSpacing(0)

        book_header = self._header("笔记本", "新建笔记本", self.newNotebookRequested.emit)
        root.addLayout(book_header)
        root.addSpacing(4)

        self.notebook_list = QListWidget(self)
        self.notebook_list.setObjectName("NotebookList")
        self.notebook_list.setItemDelegate(NotebookDelegate(self.theme, self.icons, self.notebook_list))
        self.notebook_list.setFrameShape(QFrame.NoFrame)
        self.notebook_list.setMouseTracking(True)
        self.notebook_list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.notebook_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.notebook_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.notebook_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.notebook_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.notebook_list.setDefaultDropAction(Qt.MoveAction)
        self.notebook_list.customContextMenuRequested.connect(self._notebook_menu)
        self.notebook_list.currentRowChanged.connect(self._on_notebook_row)
        self.notebook_list.model().rowsMoved.connect(self._notebook_rows_moved)
        self.notebook_list.itemDoubleClicked.connect(
            lambda item: self.renameNotebookRequested.emit(int(item.data(Qt.UserRole)["id"]))
        )
        root.addWidget(self.notebook_list)
        root.addSpacing(16)

        section_header = self._header("分区", "新建分区", self.newSectionRequested.emit)
        root.addLayout(section_header)
        root.addSpacing(4)

        self.section_list = QListWidget(self)
        self.section_list.setObjectName("SectionList")
        self.section_list.setItemDelegate(SectionDelegate(self.theme, self.icons, self.section_list))
        self.section_list.setFrameShape(QFrame.NoFrame)
        self.section_list.setMouseTracking(True)
        self.section_list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.section_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.section_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.section_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.section_list.setDragDropMode(QAbstractItemView.InternalMove)
        self.section_list.setDefaultDropAction(Qt.MoveAction)
        self.section_list.customContextMenuRequested.connect(self._section_menu)
        self.section_list.currentRowChanged.connect(self._on_section_row)
        self.section_list.model().rowsMoved.connect(self._section_rows_moved)
        self.section_list.itemDoubleClicked.connect(lambda item: self.renameSectionRequested.emit(int(item.data(Qt.UserRole)["id"])))
        root.addWidget(self.section_list, 1)

        tag_header = QHBoxLayout()
        tag_header.setContentsMargins(8, 8, 8, 4)
        tag_label = QLabel("标签", self)
        tag_label.setObjectName("SectionLabel")
        tag_header.addWidget(tag_label)
        tag_header.addStretch(1)
        root.addLayout(tag_header)

        self.tag_list = QListWidget(self)
        self.tag_list.setObjectName("TagList")
        self.tag_list.setFrameShape(QFrame.NoFrame)
        self.tag_list.setMouseTracking(True)
        self.tag_list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.tag_list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tag_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tag_list.setMaximumHeight(150)
        self.tag_list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tag_list.currentRowChanged.connect(self._on_tag_row)
        self.tag_list.itemPressed.connect(self._on_tag_pressed)
        self.tag_list.itemClicked.connect(self._on_tag_clicked)
        self.tag_list.customContextMenuRequested.connect(self._tag_menu)
        root.addWidget(self.tag_list)

    def _header(self, title: str, tooltip: str, slot) -> QHBoxLayout:
        layout = QHBoxLayout()
        layout.setContentsMargins(8, 0, 2, 0)
        layout.setSpacing(4)
        label = QLabel(title, self)
        label.setObjectName("SectionLabel")
        layout.addWidget(label)
        layout.addStretch(1)
        button = QToolButton(self)
        button.setIcon(self.icons.icon("plus", 14))
        button.setIconSize(QSize(14, 14))
        button.setFixedSize(22, 22)
        button.setToolTip(tooltip)
        button.setCursor(Qt.PointingHandCursor)
        button.clicked.connect(lambda _=False: slot())
        layout.addWidget(button)
        if not hasattr(self, "_header_buttons"):
            self._header_buttons = []
        self._header_buttons.append(button)
        return layout

    # ------------------------------------------------------------------ 数据
    def set_data(self, notebooks: list[dict], sections: list[dict], active_notebook: int | None, active_section: int | None) -> None:
        self._updating = True
        try:
            self.notebooks = notebooks
            self.sections = sections
            self.notebook_list.clear()
            for book in notebooks:
                item = QListWidgetItem()
                item.setData(Qt.UserRole, book)
                item.setSizeHint(QSize(190, 34))
                item.setToolTip(book["name"])
                self.notebook_list.addItem(item)
                if book["id"] == active_notebook:
                    self.notebook_list.setCurrentItem(item)

            self.section_list.clear()
            for section in sections:
                item = QListWidgetItem()
                item.setData(Qt.UserRole, section)
                item.setSizeHint(QSize(190, 34))
                item.setToolTip(f"{section['name']} · {section['page_count']} 页")
                self.section_list.addItem(item)
                if section["id"] == active_section:
                    self.section_list.setCurrentItem(item)

            rows = max(1, len(notebooks))
            self.notebook_list.setFixedHeight(min(rows, 5) * 34 + 4)
        finally:
            self._updating = False

    def set_tags(self, tags: list[dict], active_tag: int | None = None) -> None:
        self._updating = True
        try:
            self.tags = tags
            self._active_tag_id = active_tag
            self.tag_list.clear()
            for tag in tags:
                item = QListWidgetItem(f"#  {tag['name']}")
                item.setData(Qt.UserRole, tag)
                item.setIcon(swatch_icon(tag.get("color") or self.theme.c["accent"], 10))
                item.setSizeHint(QSize(190, 30))
                item.setToolTip(f"{tag['name']} · {tag.get('page_count', 0)} 页")
                self.tag_list.addItem(item)
                if tag["id"] == active_tag:
                    self.tag_list.setCurrentItem(item)
            if active_tag is None:
                self.tag_list.clearSelection()
                self.tag_list.setCurrentRow(-1)
        finally:
            self._updating = False

    def set_active_tag(self, tag_id: int | None) -> None:
        self._updating = True
        try:
            self._active_tag_id = tag_id
            if tag_id is None:
                self.tag_list.clearSelection()
                self.tag_list.setCurrentRow(-1)
            else:
                for row in range(self.tag_list.count()):
                    item = self.tag_list.item(row)
                    if int(item.data(Qt.UserRole)["id"]) == tag_id:
                        self.tag_list.setCurrentItem(item)
                        break
        finally:
            self._updating = False

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.notebook_list.itemDelegate().set_theme(theme)
        self.section_list.itemDelegate().set_theme(theme)
        for button in getattr(self, "_header_buttons", []):
            button.setIcon(self.icons.icon("plus", 14))
        self.notebook_list.viewport().update()
        self.section_list.viewport().update()

    # ------------------------------------------------------------------ 事件
    def _on_notebook_row(self, row: int) -> None:
        if self._updating or row < 0 or self.notebook_list.state() == QAbstractItemView.DraggingState:
            return
        item = self.notebook_list.item(row)
        if item:
            self.notebookSelected.emit(int(item.data(Qt.UserRole)["id"]))

    def _on_section_row(self, row: int) -> None:
        if self._updating or row < 0 or self.section_list.state() == QAbstractItemView.DraggingState:
            return
        item = self.section_list.item(row)
        if item:
            self.sectionSelected.emit(int(item.data(Qt.UserRole)["id"]))

    def _on_tag_row(self, row: int) -> None:
        if self._updating or row < 0:
            return
        item = self.tag_list.item(row)
        if item:
            self.tagSelected.emit(int(item.data(Qt.UserRole)["id"]))

    def _on_tag_clicked(self, item: QListWidgetItem) -> None:
        tag_id = int(item.data(Qt.UserRole)["id"])
        if self._tag_pressed_active and self._active_tag_id == tag_id:
            self.tagCleared.emit()
        else:
            self.tagSelected.emit(tag_id)

    def _on_tag_pressed(self, item: QListWidgetItem) -> None:
        self._tag_pressed_active = self.tag_list.currentItem() is item

    def _tag_menu(self, pos: QPoint) -> None:
        item = self.tag_list.itemAt(pos)
        if item is None:
            return
        tag_id = int(item.data(Qt.UserRole)["id"])
        menu = QMenu(self)
        menu.addAction("重命名标签", lambda: self.tagRenameRequested.emit(tag_id))
        menu.addAction(self.icons.icon("trash", 16), "删除标签", lambda: self.tagDeleteRequested.emit(tag_id))
        menu.exec(self.tag_list.viewport().mapToGlobal(pos))

    def _notebook_rows_moved(self, *_args) -> None:
        QTimer.singleShot(0, self._emit_notebook_order)

    def _section_rows_moved(self, *_args) -> None:
        QTimer.singleShot(0, self._emit_section_order)

    def _emit_notebook_order(self) -> None:
        order = []
        for row in range(self.notebook_list.count()):
            item = self.notebook_list.item(row)
            if item:
                order.append(int(item.data(Qt.UserRole)["id"]))
        current = [int(book["id"]) for book in self.notebooks]
        if order and order != current:
            by_id = {int(book["id"]): book for book in self.notebooks}
            self.notebooks = [by_id[pid] for pid in order if pid in by_id]
            self.notebooksReordered.emit(order)

    def _emit_section_order(self) -> None:
        order = []
        for row in range(self.section_list.count()):
            item = self.section_list.item(row)
            if item:
                order.append(int(item.data(Qt.UserRole)["id"]))
        if order and order != [int(section["id"]) for section in self.sections]:
            by_id = {int(section["id"]): section for section in self.sections}
            self.sections = [by_id[pid] for pid in order if pid in by_id]
            self.sectionsReordered.emit(order)

    def _notebook_menu(self, pos: QPoint) -> None:
        item = self.notebook_list.itemAt(pos)
        if item is None:
            return
        book = item.data(Qt.UserRole)
        menu = QMenu(self)
        menu.addAction(self.icons.icon("plus", 16), "新建笔记本", self.newNotebookRequested.emit)
        menu.addAction(self.icons.icon("plus", 16), "新建分区", self.newSectionRequested.emit)
        menu.addSeparator()
        menu.addAction("重命名笔记本", lambda: self.renameNotebookRequested.emit(int(book["id"])))
        menu.addAction("删除笔记本", lambda: self.deleteNotebookRequested.emit(int(book["id"])))
        menu.exec(self.notebook_list.viewport().mapToGlobal(pos))

    def _section_menu(self, pos: QPoint) -> None:
        item = self.section_list.itemAt(pos)
        if item is None:
            return
        section = item.data(Qt.UserRole)
        section_id = int(section["id"])
        menu = QMenu(self)
        menu.addAction(self.icons.icon("plus", 16), "新建分区", self.newSectionRequested.emit)
        menu.addAction(self.icons.icon("page", 16), "新建页面", lambda: self.newPageInSectionRequested.emit(section_id))
        menu.addSeparator()
        rename = menu.addAction("重命名分区", lambda: self.renameSectionRequested.emit(section_id))
        rename.setShortcut("F2")
        color_menu = menu.addMenu("分区颜色")
        color_menu.setIcon(swatch_icon(section.get("color") or self.theme.c["accent"], 14))
        for color in SECTION_COLORS:
            action = color_menu.addAction(swatch_icon(color, 14), SECTION_COLOR_NAMES.get(color, ""))
            action.setData(color)
            action.triggered.connect(lambda _=False, c=color: self.sectionColorRequested.emit(section_id, c))
        menu.addSeparator()
        menu.addAction("删除分区", lambda: self.deleteSectionRequested.emit(section_id))
        menu.exec(self.section_list.viewport().mapToGlobal(pos))
