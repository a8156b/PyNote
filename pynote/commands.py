"""命令与快捷键注册表。

主菜单、更多菜单和全局快捷键都从这里取标题、图标、快捷键和处理函数，
避免同一个功能在三处各写一遍。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QWidget


@dataclass
class Command:
    id: str
    title: str
    handler: Callable[[], None]
    shortcut: str = ""
    icon: str = ""
    enabled_when: Callable[[], bool] | None = None
    tooltip: str = ""
    _shortcut: QShortcut | None = field(default=None, repr=False, compare=False)

    def enabled(self) -> bool:
        try:
            return bool(self.enabled_when()) if self.enabled_when else True
        except Exception:
            return False


class CommandRegistry:
    def __init__(self, icons, parent: QWidget | None = None) -> None:
        self.icons = icons
        self.parent = parent
        self._commands: dict[str, Command] = {}

    def register(self, command: Command) -> Command:
        if command.id in self._commands:
            raise ValueError(f"重复的命令 id：{command.id}")
        self._commands[command.id] = command
        return command

    def get(self, command_id: str) -> Command | None:
        return self._commands.get(command_id)

    def commands(self) -> list[Command]:
        return list(self._commands.values())

    def shortcut(self, command_id: str) -> str:
        command = self._commands.get(command_id)
        return command.shortcut if command else ""

    def install_shortcuts(self, parent: QWidget, context=Qt.ApplicationShortcut) -> None:
        for command in self._commands.values():
            if not command.shortcut:
                continue
            shortcut = QShortcut(QKeySequence(command.shortcut), parent)
            shortcut.setContext(context)
            shortcut.activated.connect(command.handler)
            command._shortcut = shortcut
        self.refresh()

    def refresh(self) -> None:
        for command in self._commands.values():
            if command._shortcut is not None:
                command._shortcut.setEnabled(command.enabled())

    def trigger(self, command_id: str) -> None:
        command = self._commands.get(command_id)
        if command and command.enabled():
            command.handler()

    def action(self, command_id: str, parent: QWidget) -> QAction | None:
        command = self._commands.get(command_id)
        if command is None:
            return None
        action = QAction(command.title, parent)
        if command.icon:
            action.setIcon(self.icons.icon(command.icon, 16))
        if command.shortcut:
            action.setShortcut(QKeySequence(command.shortcut))
        action.setEnabled(command.enabled())
        action.triggered.connect(lambda _=False, handler=command.handler: handler())
        return action
