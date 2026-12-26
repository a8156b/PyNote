"""全局搜索对话框：搜索标题与正文。"""
from __future__ import annotations

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontMetrics, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QAbstractItemView,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QStyle,
    QStyledItemDelegate,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .icons import Icons
from .store import Store
from .theme import Theme, UI_FONT
from .utils import relative_time, snippet


def _font(size: float, bold: bool = False) -> QFont:
    font = QFont(UI_FONT)
    font.setPixelSize(int(round(size)))
    font.setBold(bold)
    return font


def _draw_highlighted(painter: QPainter, rect: QRectF, text: str, query: str, metrics: QFontMetrics,
                      color: str, hit_color: str) -> None:
    if query:
        lowered = text.lower()
        needle = query.lower()
        start = 0
        while True:
            index = lowered.find(needle, start)
            if index < 0:
                break
            x = rect.left() + metrics.horizontalAdvance(text[:index])
            width = metrics.horizontalAdvance(text[index:index + len(needle)])
            top = rect.center().y() - metrics.height() / 2 + 1
            painter.fillRect(QRectF(x, top, width, metrics.height() - 2), QColor(hit_color))
            start = index + len(needle)
    painter.setPen(QColor(color))
    painter.drawText(rect, Qt.AlignVCenter | Qt.AlignLeft, text)


def _elide_metrics(metrics: QFontMetrics, text: str, width: int) -> str:
    if width <= 0:
        return ""
    if metrics.horizontalAdvance(text) <= width:
        return text
    ellipsis = "…"
    low, high = 0, len(text)
    while low < high:
        mid = (low + high + 1) // 2
        if metrics.horizontalAdvance(text[:mid] + ellipsis) <= width:
            low = mid
        else:
            high = mid - 1
    return text[:low] + ellipsis


class SearchDelegate(QStyledItemDelegate):
    def __init__(self, theme: Theme, query: str = "", parent=None) -> None:
        super().__init__(parent)
        self.theme = theme
        self.query = query

    def sizeHint(self, option, index) -> QSize:  # noqa: N802
        return QSize(560, 68)

    def paint(self, painter: QPainter, option, index) -> None:
        data = index.data(Qt.UserRole) or {}
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(option.rect).adjusted(9, 2, -9, -2)
        selected = bool(option.state & QStyle.State_Selected)
        if selected:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme.c["accent_soft"]))
            painter.drawRoundedRect(rect, 8, 8)
        elif option.state & QStyle.State_MouseOver:
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self.theme.c["hover"]))
            painter.drawRoundedRect(rect, 8, 8)

        left = rect.left() + 12
        title = data.get("title") or "无标题页面"
        painter.setFont(_font(13, True))
        metrics = QFontMetrics(painter.font())
        title_rect = QRectF(left, rect.top() + 6, rect.width() - 24, 19)
        title_text = _elide_metrics(metrics, title, int(title_rect.width()))
        _draw_highlighted(
            painter, title_rect, title_text, self.query, metrics,
            self.theme.c["text"], self.theme.c["search_hit"],
        )

        painter.setFont(_font(9.5))
        painter.setPen(QColor(self.theme.c["muted"]))
        crumb = f"{data.get('notebook_name', '')}  ›  {data.get('section_name', '')}"
        tags = (data.get("tags") or "").strip()
        if tags:
            crumb += "  ·  " + "  ".join(
                "#" + part.strip() for part in tags.split(",") if part.strip()
            )
        color = QColor(data.get("section_color") or self.theme.c["accent"])
        painter.setPen(Qt.NoPen)
        painter.setBrush(color)
        painter.drawRoundedRect(QRectF(left - 1, rect.top() + 30, 5, 5), 1.2, 1.2)
        crumb_rect = QRectF(left + 11, rect.top() + 25, rect.width() - 121, 14)
        painter.setPen(QColor(self.theme.c["muted"]))
        painter.drawText(crumb_rect, Qt.AlignVCenter | Qt.AlignLeft, crumb)

        time_rect = QRectF(rect.right() - 92, rect.top() + 25, 80, 14)
        painter.setPen(QColor(self.theme.c["muted"]))
        painter.drawText(time_rect, Qt.AlignVCenter | Qt.AlignRight, relative_time(data.get("updated_at")))

        text = snippet(data.get("text") or "", self.query, 40)
        if text:
            painter.setFont(_font(11))
            snippet_rect = QRectF(left, rect.top() + 41, rect.width() - 24, 16)
            metrics = QFontMetrics(painter.font())
            snippet_text = _elide_metrics(metrics, text, int(snippet_rect.width()))
            _draw_highlighted(
                painter, snippet_rect, snippet_text, self.query, metrics,
                self.theme.c["dim"], self.theme.c["search_hit"],
            )

        painter.restore()


class SearchDialog(QDialog):
    pageActivated = Signal(int)

    def __init__(self, parent: QWidget | None, store: Store, icons: Icons, theme: Theme) -> None:
        super().__init__(parent)
        self.store = store
        self.icons = icons
        self.theme = theme
        self.results: list[dict] = []
        self.setWindowTitle("搜索笔记")
        self.setModal(True)
        self.resize(700, 540)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._build_ui()
        self._refresh_presets()
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(140)
        self._timer.timeout.connect(self._run_search)
        self.search_edit.textChanged.connect(lambda _: self._timer.start())
        self.notebook_combo.currentIndexChanged.connect(self._on_notebook_filter_changed)
        self.section_combo.currentIndexChanged.connect(lambda _: self._timer.start())
        self.date_combo.currentIndexChanged.connect(lambda _: self._timer.start())

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(10)

        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("搜索标题、正文和标签…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumHeight(40)
        self.search_edit.addAction(self.icons.icon("search", 16, self.theme.c["dim"]), QLineEdit.LeadingPosition)
        font = self.search_edit.font()
        font.setPixelSize(15)
        self.search_edit.setFont(font)
        layout.addWidget(self.search_edit)

        preset_row = QHBoxLayout()
        preset_row.setContentsMargins(4, 0, 4, 0)
        preset_label = QLabel("已保存 / 最近", self)
        preset_label.setObjectName("DialogHint")
        preset_row.addWidget(preset_label)
        self.preset_combo = QComboBox(self)
        self.preset_combo.setMinimumWidth(300)
        self.preset_combo.addItem("选择已保存或最近搜索…", None)
        self.preset_combo.activated.connect(self._apply_preset)
        self.preset_combo.currentIndexChanged.connect(self._update_delete_button)
        preset_row.addWidget(self.preset_combo, 1)
        self.delete_button = QToolButton(self)
        self.delete_button.setIcon(self.icons.icon("trash", 16, self.theme.c["dim"]))
        self.delete_button.setToolTip("删除选中的已保存搜索")
        self.delete_button.setEnabled(False)
        self.delete_button.setCursor(Qt.PointingHandCursor)
        self.delete_button.clicked.connect(self._delete_preset)
        preset_row.addWidget(self.delete_button)
        layout.addLayout(preset_row)

        filter_row = QHBoxLayout()
        filter_row.setContentsMargins(4, 0, 4, 0)
        filter_label = QLabel("标签筛选", self)
        filter_label.setObjectName("DialogHint")
        filter_row.addWidget(filter_label)
        self.tag_combo = QComboBox(self)
        self.tag_combo.setMinimumWidth(150)
        self.tag_combo.addItem("全部标签", None)
        for tag in self.store.list_tags():
            self.tag_combo.addItem(f"# {tag['name']}  ({tag.get('page_count', 0)})", int(tag["id"]))
        self.tag_combo.currentIndexChanged.connect(lambda _: self._timer.start())
        filter_row.addWidget(self.tag_combo)
        filter_row.addStretch(1)
        self.save_button = QPushButton("保存当前搜索", self)
        self.save_button.setObjectName("GhostButton")
        self.save_button.setCursor(Qt.PointingHandCursor)
        self.save_button.setToolTip("保存关键词和筛选条件，方便下次一键打开")
        self.save_button.clicked.connect(self._save_current_search)
        filter_row.addWidget(self.save_button)
        layout.addLayout(filter_row)

        advanced_row = QHBoxLayout()
        advanced_row.setContentsMargins(4, 0, 4, 0)
        advanced_row.addWidget(QLabel("范围", self))
        self.notebook_combo = QComboBox(self)
        self.notebook_combo.addItem("全部笔记本", None)
        for notebook in self.store.list_notebooks():
            self.notebook_combo.addItem(str(notebook["name"]), int(notebook["id"]))
        advanced_row.addWidget(self.notebook_combo)
        self.section_combo = QComboBox(self)
        self.section_combo.setMinimumWidth(130)
        self._populate_sections(None)
        advanced_row.addWidget(self.section_combo)
        self.date_combo = QComboBox(self)
        self.date_combo.addItem("全部时间", None)
        for label, days in (("最近 7 天", 7), ("最近 30 天", 30), ("最近 90 天", 90), ("最近一年", 365)):
            self.date_combo.addItem(label, days)
        advanced_row.addWidget(self.date_combo)
        advanced_row.addStretch(1)
        layout.addLayout(advanced_row)

        info_row = QHBoxLayout()
        info_row.setContentsMargins(4, 0, 4, 0)
        self.info_label = QLabel("输入关键词，搜索所有笔记的标题、正文和标签", self)
        self.info_label.setObjectName("DialogHint")
        info_row.addWidget(self.info_label)
        info_row.addStretch(1)
        esc_label = QLabel("Esc 关闭", self)
        esc_label.setObjectName("DialogHint")
        info_row.addWidget(esc_label)
        layout.addLayout(info_row)

        self.stack = QStackedWidget(self)
        self.list = QListWidget(self.stack)
        self.list.setObjectName("SearchList")
        self.list.setItemDelegate(SearchDelegate(self.theme, parent=self.list))
        self.list.setMouseTracking(True)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setVerticalScrollMode(QListWidget.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.list.itemActivated.connect(self._activate_item)
        self.list.itemClicked.connect(self._activate_item)
        self.stack.addWidget(self.list)

        empty = QWidget(self.stack)
        empty_layout = QVBoxLayout(empty)
        empty_layout.addStretch(1)
        empty_icon = QLabel(empty)
        empty_icon.setPixmap(self.icons.icon("search", 36, self.theme.c["muted"]).pixmap(36, 36))
        empty_icon.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(empty_icon)
        empty_layout.addSpacing(8)
        self.empty_label = QLabel("输入关键词开始搜索", empty)
        self.empty_label.setObjectName("EmptyHint")
        self.empty_label.setAlignment(Qt.AlignCenter)
        empty_layout.addWidget(self.empty_label)
        empty_layout.addStretch(1)
        self.stack.addWidget(empty)
        layout.addWidget(self.stack, 1)

        escape = QShortcut(QKeySequence(Qt.Key_Escape), self)
        escape.activated.connect(self.reject)
        self.search_edit.returnPressed.connect(self._activate_first)
        self.search_edit.installEventFilter(self)

    def eventFilter(self, obj, event):  # noqa: N802
        if obj is self.search_edit and event.type() == QEvent.KeyPress:
            if event.key() == Qt.Key_Down and self.list.count():
                self.list.setFocus()
                self.list.setCurrentRow(0)
                return True
        return super().eventFilter(obj, event)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def _populate_sections(self, notebook_id: int | None) -> None:
        self.section_combo.blockSignals(True)
        try:
            self.section_combo.clear()
            self.section_combo.addItem("全部分区", None)
            if notebook_id is None:
                for notebook in self.store.list_notebooks():
                    for section in self.store.list_sections(int(notebook["id"])):
                        self.section_combo.addItem(
                            f"{notebook['name']} / {section['name']}", int(section["id"])
                        )
            else:
                for section in self.store.list_sections(int(notebook_id)):
                    self.section_combo.addItem(str(section["name"]), int(section["id"]))
            self.section_combo.setCurrentIndex(0)
        finally:
            self.section_combo.blockSignals(False)

    def _on_notebook_filter_changed(self, _index: int) -> None:
        self._populate_sections(self.notebook_combo.currentData())
        self._timer.start()

    def _current_filters(self) -> dict:
        return {
            "tag_id": self.tag_combo.currentData(),
            "notebook_id": self.notebook_combo.currentData(),
            "section_id": self.section_combo.currentData(),
            "days": self.date_combo.currentData(),
        }

    def _run_search(self) -> None:
        query = self.search_edit.text().strip()
        filters = self._current_filters()
        if not query:
            if all(value is None for value in filters.values()):
                self.results = []
                self.list.clear()
                self.stack.setCurrentIndex(1)
                self.empty_label.setText("输入关键词开始搜索")
                self.info_label.setText("输入关键词，搜索所有笔记的标题、正文和标签")
                return
        self.results = self.store.search(query, limit=100, **filters)
        self.list.clear()
        delegate = self.list.itemDelegate()
        delegate.query = query
        for result in self.results:
            item = QListWidgetItem()
            item.setData(Qt.UserRole, result)
            item.setSizeHint(QSize(600, 68))
            self.list.addItem(item)
        if self.results:
            self.stack.setCurrentIndex(0)
            self.list.setCurrentRow(0)
            if len(self.results) >= 100:
                self.info_label.setText("显示前 100 条结果；可以增加筛选条件缩小范围")
            else:
                self.info_label.setText(f"找到 {len(self.results)} 条结果")
        else:
            self.stack.setCurrentIndex(1)
            if query:
                self.empty_label.setText("没有找到相关笔记")
                self.info_label.setText("试试更短的关键词，或调整标签、范围、时间筛选")
            else:
                self.empty_label.setText("这些筛选条件下还没有页面")
                self.info_label.setText("放宽标签、范围或时间筛选再试试")
        self.list.viewport().update()

    def _activate_first(self) -> None:
        if self.list.count():
            self._activate_item(self.list.item(0))

    def _activate_item(self, item: QListWidgetItem) -> None:
        data = item.data(Qt.UserRole)
        if data:
            self.pageActivated.emit(int(data["id"]))
            self.accept()

    # ------------------------------------------------------------ 保存搜索
    def _refresh_presets(self, select_id: int | None = None) -> None:
        self.preset_combo.blockSignals(True)
        try:
            self.preset_combo.clear()
            self.preset_combo.addItem("选择已保存或最近搜索…", None)
            for saved in self.store.list_saved_searches():
                data = {
                    "id": int(saved["id"]),
                    "name": saved["name"],
                    "query": saved["query"],
                    "tag_id": saved["tag_id"],
                    "notebook_id": saved.get("notebook_id"),
                    "section_id": saved.get("section_id"),
                    "days": saved.get("days"),
                    "saved": True,
                }
                self.preset_combo.addItem(
                    f"★ {saved['name']}  —  {self._describe_search(saved)}", data
                )
            for recent in self.store.list_recent_searches(12):
                data = {
                    "id": int(recent["id"]),
                    "name": "",
                    "query": recent["query"],
                    "tag_id": recent["tag_id"],
                    "notebook_id": recent.get("notebook_id"),
                    "section_id": recent.get("section_id"),
                    "days": recent.get("days"),
                    "saved": False,
                }
                self.preset_combo.addItem(f"最近  —  {self._describe_search(recent)}", data)
            if select_id is not None:
                for index in range(self.preset_combo.count()):
                    data = self.preset_combo.itemData(index)
                    if data and int(data.get("id", -1)) == int(select_id):
                        self.preset_combo.setCurrentIndex(index)
                        break
        finally:
            self.preset_combo.blockSignals(False)
        self._update_delete_button()

    @staticmethod
    def _describe_search(item: dict) -> str:
        query = (item.get("query") or "").strip()
        tag_name = item.get("tag_name") or ""
        notebook_name = item.get("notebook_name") or ""
        section_name = item.get("section_name") or ""
        days = item.get("days")
        parts = []
        if query:
            parts.append(query)
        if tag_name:
            parts.append(f"#{tag_name}")
        if notebook_name:
            parts.append(notebook_name)
        if section_name:
            parts.append(section_name)
        if days:
            parts.append(f"最近{int(days)}天")
        return "  ".join(parts) or "（空）"

    def _apply_preset(self, index: int) -> None:
        data = self.preset_combo.itemData(index)
        if not data:
            return
        self.search_edit.blockSignals(True)
        try:
            self.search_edit.setText(str(data.get("query") or ""))
        finally:
            self.search_edit.blockSignals(False)
        self.tag_combo.blockSignals(True)
        try:
            position = self.tag_combo.findData(data.get("tag_id"))
            self.tag_combo.setCurrentIndex(position if position >= 0 else 0)
        finally:
            self.tag_combo.blockSignals(False)
        notebook_id = data.get("notebook_id")
        self.notebook_combo.blockSignals(True)
        try:
            position = self.notebook_combo.findData(notebook_id)
            self.notebook_combo.setCurrentIndex(position if position >= 0 else 0)
        finally:
            self.notebook_combo.blockSignals(False)
        self._populate_sections(notebook_id)
        self.section_combo.blockSignals(True)
        try:
            position = self.section_combo.findData(data.get("section_id"))
            self.section_combo.setCurrentIndex(position if position >= 0 else 0)
        finally:
            self.section_combo.blockSignals(False)
        self.date_combo.blockSignals(True)
        try:
            position = self.date_combo.findData(data.get("days"))
            self.date_combo.setCurrentIndex(position if position >= 0 else 0)
        finally:
            self.date_combo.blockSignals(False)
        self._run_search()

    def _update_delete_button(self) -> None:
        data = self.preset_combo.currentData()
        self.delete_button.setEnabled(bool(data and data.get("saved")))

    def _save_current_search(self) -> None:
        query = self.search_edit.text().strip()
        filters = self._current_filters()
        if not query and all(value is None for value in filters.values()):
            self.info_label.setText("先输入关键词或选择标签，再保存")
            return
        default_name = query
        if not default_name:
            for combo in (self.tag_combo, self.notebook_combo, self.section_combo, self.date_combo):
                if combo.currentData() is not None:
                    default_name = combo.currentText().lstrip("# ").split(" (")[0]
                    break
        name, accepted = QInputDialog.getText(
            self, "保存搜索", "给这个搜索起个名字：", text=default_name
        )
        if not accepted:
            return
        try:
            search_id = self.store.save_search(name, query, **filters)
        except ValueError as error:
            QMessageBox.information(self, "无法保存", str(error))
            return
        self._refresh_presets(search_id)
        self.info_label.setText("已保存当前搜索，可在上方快速打开")

    def _delete_preset(self) -> None:
        data = self.preset_combo.currentData()
        if not data or not data.get("saved"):
            return
        if QMessageBox.question(
            self,
            "删除保存的搜索",
            f"确定删除「{data.get('name', '')}」吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        self.store.delete_search(int(data["id"]))
        self._refresh_presets()

    def _remember_current(self) -> None:
        query = self.search_edit.text().strip()
        filters = self._current_filters()
        if query or any(value is not None for value in filters.values()):
            self.store.touch_search(query, **filters)

    def done(self, result: int) -> None:
        self._timer.stop()
        self._remember_current()
        super().done(result)

    def closeEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        self._remember_current()
        super().closeEvent(event)
