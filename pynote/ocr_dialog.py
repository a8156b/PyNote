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


class OcrOptionsDialog(QDialog):
    def __init__(
        self,
        parent: QWidget | None,
        languages: list[tuple[str, str]],
        language_tag: str = "",
        rotation: int = 0,
        layout: str = "paragraph",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("OCR 选项")
        self.setModal(True)
        self.setMinimumWidth(520)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(20, 18, 20, 16)
        outer.setSpacing(10)
        title = QLabel("OCR 识别选项", self)
        title.setObjectName("DialogTitle")
        outer.addWidget(title)
        hint = QLabel("语言来自 Windows 已安装的 OCR 语言包；旋转和版面选项会应用于本次识别的所有页面。", self)
        hint.setObjectName("DialogHint")
        hint.setWordWrap(True)
        outer.addWidget(hint)
        row = QHBoxLayout()
        row.addWidget(QLabel("语言", self))
        self.language_combo = QComboBox(self)
        for tag, name in languages:
            self.language_combo.addItem(name, tag)
        position = self.language_combo.findData(language_tag)
        if position < 0:
            position = next(
                (index for index, (tag, _name) in enumerate(languages) if "zh" in tag.lower()), 0
            )
        self.language_combo.setCurrentIndex(position)
        row.addWidget(self.language_combo, 1)
        outer.addLayout(row)
        row = QHBoxLayout()
        row.addWidget(QLabel("旋转", self))
        self.rotation_combo = QComboBox(self)
        for label, value in (
            ("不旋转", 0),
            ("顺时针 90°", 90),
            ("旋转 180°", 180),
            ("顺时针 270°", 270),
        ):
            self.rotation_combo.addItem(label, value)
        position = self.rotation_combo.findData(int(rotation))
        self.rotation_combo.setCurrentIndex(position if position >= 0 else 0)
        row.addWidget(self.rotation_combo)
        row.addSpacing(14)
        row.addWidget(QLabel("版面", self))
        self.layout_combo = QComboBox(self)
        for label, value in (
            ("段落阅读（推荐）", "paragraph"),
            ("保留原始换行", "lines"),
            ("多栏阅读（实验）", "columns"),
            ("表格转 Markdown（实验）", "table"),
        ):
            self.layout_combo.addItem(label, value)
        position = self.layout_combo.findData(layout)
        self.layout_combo.setCurrentIndex(position if position >= 0 else 0)
        row.addWidget(self.layout_combo, 1)
        outer.addLayout(row)
        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel = QPushButton("取消", self)
        start = QPushButton("开始识别", self)
        start.setObjectName("DialogPrimary")
        actions.addWidget(cancel)
        actions.addWidget(start)
        outer.addLayout(actions)
        cancel.clicked.connect(self.reject)
        start.clicked.connect(self.accept)

    def value(self) -> dict:
        return {
            "language": str(self.language_combo.currentData() or ""),
            "rotation": int(self.rotation_combo.currentData() or 0),
            "layout": str(self.layout_combo.currentData() or "paragraph"),
        }
