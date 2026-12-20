"""全局待办：跨页面收集未完成待办，并支持写回完成状态。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .icons import Icons
from .store import Store
from .theme import Theme, UI_FONT
from .todo_service import toggle_todo_in_page


class TodoDashboardDialog(QDialog):
    changed = Signal()

    def __init__(
        self,
        parent: QWidget | None,
        store: Store,
        icons: Icons,
        theme: Theme,
        notebook_id: int | None,
        notebook_name: str,
        section_id: int | None,
        section_name: str,
    ) -> None:
        super().__init__(parent)
        self.store = store
        self.icons = icons
        self.theme = theme
        self.notebook_id = notebook_id
        self.section_id = section_id
        self.did_change = False
        self.goto_target: tuple[int, int, str] | None = None
        self._updating = False
        self.setWindowTitle("全局待办")
        self.setModal(True)
        self.resize(800, 600)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._build_ui(notebook_name, section_name)
        self._load()

    def _build_ui(self, notebook_name: str, section_name: str) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)

        header = QHBoxLayout()
        title = QLabel("全局待办", self)
        title.setObjectName("DialogTitle")
        header.addWidget(title)
        header.addStretch(1)
        self.count_label = QLabel("", self)
        self.count_label.setObjectName("DialogHint")
        header.addWidget(self.count_label)
        layout.addLayout(header)

        filter_row = QHBoxLayout()
        filter_label = QLabel("范围", self)
        filter_label.setObjectName("DialogHint")
        filter_row.addWidget(filter_label)
        self.scope_combo = QComboBox(self)
        self.scope_combo.addItem("全部页面", ("all", None))
        if self.notebook_id is not None:
            self.scope_combo.addItem(f"当前笔记本：{notebook_name}", ("notebook", self.notebook_id))
        if self.section_id is not None:
            self.scope_combo.addItem(f"当前分区：{section_name}", ("section", self.section_id))
        self.scope_combo.setMinimumWidth(220)
        self.scope_combo.currentIndexChanged.connect(self._load)
        filter_row.addWidget(self.scope_combo)
        filter_row.addStretch(1)
        hint = QLabel("勾选即可标记完成；双击跳到原文。", self)
        hint.setObjectName("DialogHint")
        filter_row.addWidget(hint)
        layout.addLayout(filter_row)

        self.stack = QStackedWidget(self)
        self.tree = QTreeWidget(self.stack)
        self.tree.setObjectName("TodoTree")
        self.tree.setHeaderLabels(["待办事项", "位置"])
        self.tree.setRootIsDecorated(True)
        self.tree.setIndentation(18)
        self.tree.setSelectionMode(QAbstractItemView.SingleSelection)
        self.tree.setUniformRowHeights(False)
        self.tree.setColumnWidth(0, 560)
        self.tree.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.tree.setContextMenuPolicy(Qt.NoContextMenu)
        self.tree.itemChanged.connect(self._on_item_changed)
        self.tree.itemDoubleClicked.connect(self._on_double_click)
        self.stack.addWidget(self.tree)

        empty = QWidget(self.stack)
        empty_layout = QVBoxLayout(empty)
        empty_layout.addStretch(1)
        self.empty_title = QLabel("没有未完成待办", empty)
        self.empty_title.setObjectName("EmptyTitle")
        self.empty_title.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(self.empty_title)
        empty_hint = QLabel("在页面里用 ☐ / ◯ / △ / ◇ / ☆ 写待办，这里会自动汇总。", empty)
        empty_hint.setObjectName("EmptyHint")
        empty_hint.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(empty_hint)
        empty_layout.addStretch(1)
        self.stack.addWidget(empty)
        layout.addWidget(self.stack, 1)

        buttons = QDialogButtonBox(QDialogButtonBox.Close, self)
        buttons.button(QDialogButtonBox.Close).setText("关闭")
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        escape = QShortcut(QKeySequence(Qt.Key_Escape), self)
        escape.activated.connect(self.reject)

    def _scope_filters(self) -> tuple[int | None, int | None]:
        scope = self.scope_combo.currentData()
        kind, value = scope if isinstance(scope, tuple) else ("all", None)
        if kind == "notebook":
            return value, None
        if kind == "section":
            return None, value
        return None, None

    def _load(self, *_args) -> None:
        notebook_id, section_id = self._scope_filters()
        todos = self.store.list_todos(
            notebook_id=notebook_id,
            section_id=section_id,
        )
        self._updating = True
        try:
            self.tree.clear()
            page_item = None
            last_page = None
            for todo in todos:
                if todo["page_id"] != last_page:
                    location = f"{todo['notebook_name']}  ›  {todo['section_name']}"
                    page_item = QTreeWidgetItem(
                        [f"{todo['title'] or '无标题页面'}    ·    {location}", ""]
                    )
                    page_item.setData(0, Qt.UserRole, {"page_id": todo["page_id"], "line_index": -1})
                    page_item.setToolTip(0, "双击打开这一页")
                    font = QFont(UI_FONT)
                    font.setPixelSize(13)
                    font.setBold(True)
                    page_item.setFont(0, font)
                    page_item.setForeground(0, QColor(self.theme.c["text"]))
                    self.tree.addTopLevelItem(page_item)
                    page_item.setFirstColumnSpanned(True)
                    last_page = todo["page_id"]
                child = QTreeWidgetItem([f"{todo['marker']}  {todo['content']}", f"第 {todo['line_index'] + 1} 行"])
                child.setData(0, Qt.UserRole, todo)
                child.setFlags(child.flags() | Qt.ItemIsUserCheckable)
                child.setCheckState(0, Qt.Unchecked)
                child.setToolTip(0, "勾选标记完成；双击跳到原文")
                if todo["section_color"]:
                    child.setForeground(1, QColor(self.theme.c["muted"]))
                page_item.addChild(child)
            self.tree.expandAll()
            self.stack.setCurrentIndex(0 if todos else 1)
        finally:
            self._updating = False
        self.count_label.setText(f"{len(todos)} 个未完成待办")

    def _on_item_changed(self, item: QTreeWidgetItem, column: int) -> None:
        if self._updating or column != 0:
            return
        data = item.data(0, Qt.UserRole)
        if not isinstance(data, dict) or "page_id" not in data or item.checkState(0) != Qt.Checked:
            return
        page = self.store.get_page(int(data["page_id"]))
        if not page:
            return
        updated = toggle_todo_in_page(page, int(data["line_index"]), str(data.get("content") or ""))
        if updated is None:
            QMessageBox.information(self, "待办已变化", "这行待办可能已被修改，列表将重新加载。")
            self._load()
            return
        html, text = updated
        self.store.update_page(int(data["page_id"]), html=html, text=text)
        self.did_change = True
        self.changed.emit()
        QTimer.singleShot(0, self._load)

    def _on_double_click(self, item: QTreeWidgetItem, _column: int) -> None:
        data = item.data(0, Qt.UserRole)
        if not isinstance(data, dict) or "page_id" not in data:
            return
        line = int(data.get("line_index", -1))
        self.goto_target = (int(data["page_id"]), line, str(data.get("content") or ""))
        self.accept()
