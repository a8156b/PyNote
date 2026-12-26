"""OCR 结果审校与处理方式选择。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class OcrReviewDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None,
        entries: list[dict],
        can_append: bool,
    ) -> None:
        super().__init__(parent)
        self.entries = entries
        self.action: str | None = None
        self._current_index = 0
        self.setWindowTitle("OCR 识别结果")
        self.setModal(True)
        self.resize(760, 560)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        title = QLabel("OCR 识别结果", self)
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        hint = QLabel(
            "可以直接修改识别文字，然后选择创建新页面或追加到当前页面。PDF 的每一页会生成一个独立页面。",
            self,
        )
        hint.setObjectName("DialogHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.page_combo = QComboBox(self)
        for entry in entries:
            self.page_combo.addItem(str(entry.get("title") or "识别结果"))
        self.page_combo.currentIndexChanged.connect(self._page_changed)
        layout.addWidget(self.page_combo)
        self.text_edit = QPlainTextEdit(self)
        self.text_edit.setPlaceholderText("没有识别到文字，可以在这里补充")
        self.text_edit.setMinimumHeight(260)
        layout.addWidget(self.text_edit, 1)
        for entry in entries:
            entry["review_text"] = str(entry.get("text") or "")
        if entries:
            self.text_edit.setPlainText(entries[0]["review_text"])

        row = QHBoxLayout()
        self.append_button = QPushButton("追加到当前页面", self)
        self.append_button.setEnabled(can_append)
        self.new_button = QPushButton("创建新页面", self)
        self.new_button.setObjectName("DialogPrimary")
        cancel = QPushButton("取消", self)
        row.addWidget(self.append_button)
        row.addStretch(1)
        row.addWidget(cancel)
        row.addWidget(self.new_button)
        layout.addLayout(row)
        self.append_button.clicked.connect(lambda: self._finish("append"))
        self.new_button.clicked.connect(lambda: self._finish("new"))
        cancel.clicked.connect(self.reject)

    def _save_current(self, index: int) -> None:
        if 0 <= index < len(self.entries):
            self.entries[index]["review_text"] = self.text_edit.toPlainText()

    def _page_changed(self, index: int) -> None:
        if index == self._current_index:
            return
        self._save_current(self._current_index)
        self._current_index = index
        if 0 <= index < len(self.entries):
            self.text_edit.blockSignals(True)
            self.text_edit.setPlainText(str(self.entries[index].get("review_text") or ""))
            self.text_edit.blockSignals(False)

    def _finish(self, action: str) -> None:
        self._save_current(self.page_combo.currentIndex())
        self.action = action
        self.accept()

    def reviewed_entries(self) -> list[dict]:
        return self.entries
