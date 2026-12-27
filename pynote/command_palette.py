"""命令面板：搜索并执行主窗口命令。"""
from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QVBoxLayout,
    QWidget,
)

from .commands import CommandRegistry


class CommandPalette(QDialog):
    def __init__(self, parent: QWidget | None, registry: CommandRegistry) -> None:
        super().__init__(parent)
        self.registry = registry
        self.setWindowTitle("命令面板")
        self.setModal(True)
        self.resize(620, 480)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        self.search_edit = QLineEdit(self)
        self.search_edit.setPlaceholderText("输入命令名称或快捷键…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setMinimumHeight(38)
        layout.addWidget(self.search_edit)
        self.list = QListWidget(self)
        self.list.setObjectName("SearchList")
        layout.addWidget(self.list, 1)
        self.hint = QLabel("↑↓ 选择 · Enter 执行 · Esc 关闭", self)
        self.hint.setObjectName("DialogHint")
        layout.addWidget(self.hint)
        self.search_edit.textChanged.connect(self._refresh)
        self.search_edit.returnPressed.connect(self._execute_current)
        self.list.itemActivated.connect(lambda _item: self._execute_current())
        self._refresh("")

    def _refresh(self, query: str) -> None:
        needle = (query or "").strip().casefold()
        self.list.clear()
        for command in self.registry.commands():
            haystack = f"{command.title} {command.id} {command.shortcut}".casefold()
            if needle and needle not in haystack:
                continue
            shortcut = f"    {command.shortcut}" if command.shortcut else ""
            item = QListWidgetItem(f"{command.title}{shortcut}")
            item.setData(Qt.UserRole, command.id)
            item.setToolTip(command.tooltip or command.title)
            if not command.enabled():
                item.setFlags(item.flags() & ~Qt.ItemIsEnabled)
            self.list.addItem(item)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _execute_current(self) -> None:
        item = self.list.currentItem()
        if item is None or not (item.flags() & Qt.ItemIsEnabled):
            return
        command_id = str(item.data(Qt.UserRole) or "")
        if not command_id:
            return
        self.accept()
        QTimer.singleShot(0, lambda: self.registry.trigger(command_id))
