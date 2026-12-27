from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

from pynote.command_palette import CommandPalette
from pynote.commands import Command, CommandRegistry
from pynote.main_window import MainWindow
from pynote.store import Store


class V20FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="pynote-v20-"))
        self.store = Store(self.root / "notes.db", self.root / "backups", self.root / "assets")
        self.store.ensure_seed()
        self.window = MainWindow(self.store)
        self.window.show()

    def tearDown(self) -> None:
        self.window.close()
        self.store.close()

    def test_command_palette_filters_and_executes(self) -> None:
        calls: list[str] = []
        registry = CommandRegistry(self.window.icons, self.window)
        registry.register(Command("test.alpha", "测试命令 Alpha", lambda: calls.append("alpha"), "Ctrl+Alt+9"))
        registry.register(Command("test.beta", "另一个测试", lambda: calls.append("beta")))
        palette = CommandPalette(self.window, registry)
        palette.search_edit.setText("Alpha")
        self.assertEqual(palette.list.count(), 1)
        palette.search_edit.returnPressed.emit()
        self.app.processEvents()
        self.assertEqual(calls, ["alpha"])

    def test_main_window_registers_command_palette(self) -> None:
        command = self.window.commands.get("app.command_palette")
        self.assertIsNotNone(command)
        self.assertEqual(command.shortcut, "Ctrl+Shift+P")
        self.assertTrue(command.enabled())


if __name__ == "__main__":
    unittest.main()
