"""自定义模板管理：编辑、分类、用当前页更新、删除。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .store import Store
from .utils import escape_html


class TemplateEditDialog(QDialog):
    def __init__(self, parent: QWidget | None, template: dict) -> None:
        super().__init__(parent)
        self.setWindowTitle("编辑模板")
        self.setModal(True)
        self.resize(760, 620)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        title = QLabel("编辑模板", self)
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(8)
        self.name_edit = QLineEdit(str(template.get("name") or ""), self)
        self.category_edit = QLineEdit(str(template.get("category") or "未分类"), self)
        self.title_edit = QLineEdit(str(template.get("title") or ""), self)
        self.description_edit = QLineEdit(str(template.get("description") or ""), self)
        for row, (label, widget) in enumerate(
            (
                ("模板名称", self.name_edit),
                ("分类", self.category_edit),
                ("新建页标题", self.title_edit),
                ("说明", self.description_edit),
            )
        ):
            form.addWidget(QLabel(label, self), row, 0)
            form.addWidget(widget, row, 1)
        layout.addLayout(form)
        layout.addWidget(QLabel("模板正文（HTML）", self))
        self.html_edit = QPlainTextEdit(self)
        self.html_edit.setPlainText(str(template.get("html") or ""))
        self.html_edit.setMinimumHeight(260)
        layout.addWidget(self.html_edit, 1)
        note = QLabel(
            "提示：一般可以用「用当前页更新」直接保存正文与画布；这里适合高级手动修改 HTML。",
            self,
        )
        note.setObjectName("DialogHint")
        note.setWordWrap(True)
        layout.addWidget(note)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("取消", self)
        save = QPushButton("保存", self)
        save.setObjectName("DialogPrimary")
        row.addWidget(cancel)
        row.addWidget(save)
        layout.addLayout(row)
        cancel.clicked.connect(self.reject)
        save.clicked.connect(self.accept)

    def value(self) -> dict:
        return {
            "name": self.name_edit.text(),
            "category": self.category_edit.text(),
            "title": self.title_edit.text(),
            "description": self.description_edit.text(),
            "html": self.html_edit.toPlainText(),
        }


class TemplateManagerDialog(QDialog):
    def __init__(self, parent: QWidget | None, store: Store, current_page: dict | None = None) -> None:
        super().__init__(parent)
        self.store = store
        self.current_page = current_page
        self.setWindowTitle("模板管理")
        self.setModal(True)
        self.resize(860, 620)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._build_ui()
        self._refresh()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        title = QLabel("模板管理", self)
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        hint = QLabel("管理自定义模板：重命名、编辑正文和分类、用当前页更新或删除。内置模板为只读。", self)
        hint.setObjectName("DialogHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("分类", self))
        self.category_combo = QComboBox(self)
        self.category_combo.setMinimumWidth(160)
        self.category_combo.currentIndexChanged.connect(lambda _: self._refresh())
        filter_row.addWidget(self.category_combo)
        filter_row.addStretch(1)
        layout.addLayout(filter_row)
        splitter = QSplitter(Qt.Horizontal, self)
        self.list = QListWidget(splitter)
        self.list.setMinimumWidth(230)
        self.list.currentRowChanged.connect(self._show_preview)
        self.preview = QTextBrowser(splitter)
        self.preview.setObjectName("TemplatePreview")
        self.preview.setOpenExternalLinks(False)
        splitter.addWidget(self.list)
        splitter.addWidget(self.preview)
        splitter.setSizes([250, 540])
        layout.addWidget(splitter, 1)
        buttons = QHBoxLayout()
        self.edit_button = QPushButton("编辑…", self)
        self.category_button = QPushButton("修改分类…", self)
        self.update_button = QPushButton("用当前页更新", self)
        self.delete_button = QPushButton("删除", self)
        close_button = QPushButton("关闭", self)
        buttons.addWidget(self.edit_button)
        buttons.addWidget(self.category_button)
        buttons.addWidget(self.update_button)
        buttons.addWidget(self.delete_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)
        self.edit_button.clicked.connect(self._edit)
        self.category_button.clicked.connect(self._change_category)
        self.update_button.clicked.connect(self._update_from_current)
        self.delete_button.clicked.connect(self._delete)
        close_button.clicked.connect(self.accept)
        self.update_button.setEnabled(self.current_page is not None)

    def _custom_templates(self) -> list[dict]:
        return [item for item in self.store.list_templates() if not int(item.get("builtin") or 0)]

    def _refresh(self, select_id: int | None = None) -> None:
        current_category = self.category_combo.currentData()
        categories = sorted(
            {str(item.get("category") or "未分类") for item in self._custom_templates()}
        )
        self.category_combo.blockSignals(True)
        self.category_combo.clear()
        self.category_combo.addItem("全部分类", None)
        for category in categories:
            self.category_combo.addItem(category, category)
        position = self.category_combo.findData(current_category)
        self.category_combo.setCurrentIndex(position if position >= 0 else 0)
        self.category_combo.blockSignals(False)
        if select_id is None:
            selected = self.list.currentItem()
            select_id = selected.data(Qt.UserRole) if selected else None
        self.list.clear()
        for template in self._custom_templates():
            if current_category and str(template.get("category") or "未分类") != current_category:
                continue
            if current_category is None:
                pass
            item = QListWidgetItem(
                f"{template.get('name') or '未命名模板'}  ·  {template.get('category') or '未分类'}"
            )
            item.setData(Qt.UserRole, int(template["id"]))
            self.list.addItem(item)
            if select_id is not None and int(template["id"]) == int(select_id):
                self.list.setCurrentItem(item)
        if self.list.count() and self.list.currentRow() < 0:
            self.list.setCurrentRow(0)
        if not self.list.count():
            self.preview.setHtml("<p style='color:#8c857d;'>还没有自定义模板。可以在页面里用“保存当前页为模板…”创建。</p>")
        self._update_buttons()

    def _current_template(self) -> dict | None:
        item = self.list.currentItem()
        if item is None:
            return None
        return self.store.get_template(int(item.data(Qt.UserRole)))

    def _update_buttons(self) -> None:
        enabled = self._current_template() is not None
        for button in (self.edit_button, self.category_button, self.update_button, self.delete_button):
            button.setEnabled(enabled and (button is not self.update_button or self.current_page is not None))

    def _show_preview(self, _row: int = -1) -> None:
        self._update_buttons()
        template = self._current_template()
        if not template:
            return
        description = escape_html(str(template.get("description") or ""))
        self.preview.setHtml(
            f"<p style='color:#8c857d;font-size:12px;'>{escape_html(str(template.get('category') or '未分类'))}"
            f" · {description}</p>"
            + str(template.get("html") or "")
        )

    def _edit(self) -> None:
        template = self._current_template()
        if not template:
            return
        dialog = TemplateEditDialog(self, template)
        if dialog.exec() != QDialog.Accepted:
            return
        try:
            self.store.update_template(int(template["id"]), **dialog.value())
        except ValueError as error:
            QMessageBox.warning(self, "无法保存模板", str(error))
            return
        self.category_combo.blockSignals(True)
        self.category_combo.setCurrentIndex(0)
        self.category_combo.blockSignals(False)
        self._refresh(select_id=int(template["id"]))

    def _change_category(self) -> None:
        template = self._current_template()
        if not template:
            return
        category, accepted = QInputDialog.getText(
            self, "修改分类", "分类名称：", text=str(template.get("category") or "未分类")
        )
        if not accepted:
            return
        self.store.update_template(int(template["id"]), category=category)
        self.category_combo.blockSignals(True)
        self.category_combo.setCurrentIndex(0)
        self.category_combo.blockSignals(False)
        self._refresh(select_id=int(template["id"]))

    def _update_from_current(self) -> None:
        template = self._current_template()
        page = self.current_page
        if not template or not page:
            return
        if QMessageBox.question(
            self,
            "用当前页更新模板",
            f"用当前页面「{page.get('title') or '无标题页面'}」的正文和画布替换模板「{template['name']}」？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        self.store.update_template(
            int(template["id"]),
            title=page.get("title") or template.get("title") or template["name"],
            html=page.get("html") or "",
            ink=page.get("ink") or "{}",
            objects=page.get("objects") or "{}",
        )
        self._refresh(select_id=int(template["id"]))

    def _delete(self) -> None:
        template = self._current_template()
        if not template:
            return
        if QMessageBox.question(
            self,
            "删除模板",
            f"确定删除模板「{template['name']}」吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        self.store.delete_template(int(template["id"]))
        self._refresh()
