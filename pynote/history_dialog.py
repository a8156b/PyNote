"""页面历史版本：浏览快照并恢复。"""
from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .store import Store
from .utils import escape_html, full_time


class HistoryDialog(QDialog):
    restored = Signal(int)

    def __init__(self, parent: QWidget | None, store: Store, page_id: int) -> None:
        super().__init__(parent)
        self.store = store
        self.page_id = page_id
        self.revisions = store.list_revisions(page_id)
        self.setWindowTitle("页面历史")
        self.setModal(True)
        self.resize(820, 560)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self._build_ui()

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        title = QLabel("页面历史版本", self)
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        hint = QLabel(
            "自动保存前的版本会按时间保留，最多保留最近 80 个版本。恢复后会先保存当前版本。",
            self,
        )
        hint.setObjectName("DialogHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        body = QHBoxLayout()
        self.list = QListWidget(self)
        self.list.setMinimumWidth(220)
        self.list.setObjectName("HistoryList")
        for revision in self.revisions:
            item = QListWidgetItem(full_time(revision.get("created_at")) or revision.get("created_at"))
            item.setData(Qt.UserRole, revision)
            self.list.addItem(item)
        body.addWidget(self.list, 1)

        self.preview = QTextBrowser(self)
        self.preview.setObjectName("TemplatePreview")
        self.preview.setOpenExternalLinks(False)
        body.addWidget(self.preview, 2)
        layout.addLayout(body, 1)

        self.empty_label = QLabel("当前页面还没有历史版本。编辑并自动保存后会出现。", self)
        self.empty_label.setObjectName("DialogHint")
        self.empty_label.setWordWrap(True)
        layout.addWidget(self.empty_label)
        self.empty_label.setVisible(not self.revisions)

        buttons = QDialogButtonBox(self)
        self.restore_button = QPushButton("恢复此版本", self)
        self.restore_button.setObjectName("DialogPrimary")
        self.restore_button.setEnabled(bool(self.revisions))
        buttons.addButton(self.restore_button, QDialogButtonBox.AcceptRole)
        close_button = QPushButton("关闭", self)
        buttons.addButton(close_button, QDialogButtonBox.RejectRole)
        buttons.rejected.connect(self.reject)
        self.restore_button.clicked.connect(self._restore)
        layout.addWidget(buttons)
        self.list.currentRowChanged.connect(self._show_preview)
        if self.revisions:
            self.list.setCurrentRow(0)

    def _show_preview(self, row: int) -> None:
        if not (0 <= row < len(self.revisions)):
            self.preview.clear()
            return
        revision = self.revisions[row]
        title = revision.get("title") or "无标题页面"
        self.preview.setHtml(
            f"<h2>{escape_html(title)}</h2><p style='color:#8c857d;font-size:12px;'>"
            f"{full_time(revision.get('created_at'))}</p><hr />"
            + (revision.get("html") or "")
        )

    def _restore(self) -> None:
        row = self.list.currentRow()
        if not (0 <= row < len(self.revisions)):
            return
        revision = self.revisions[row]
        if QMessageBox.question(
            self,
            "恢复历史版本",
            f"确定恢复到 {full_time(revision.get('created_at'))} 的版本吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        page_id = self.store.restore_revision(int(revision["id"]))
        if page_id is not None:
            self.restored.emit(page_id)
            self.accept()
