from __future__ import annotations

import unittest

from PySide6.QtWidgets import QApplication, QWidget

from pynote.commands import Command, CommandRegistry
from pynote.icons import Icons


class CommandRegistryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_register_trigger_and_action(self) -> None:
        calls = []
        registry = CommandRegistry(Icons("#000", "#777"))
        registry.register(Command("test.hello", "测试命令", lambda: calls.append("ok"), "Ctrl+Alt+H", "check"))
        registry.trigger("test.hello")
        self.assertEqual(calls, ["ok"])
        self.assertEqual(registry.shortcut("test.hello"), "Ctrl+Alt+H")
        host = QWidget()
        action = registry.action("test.hello", host)
        self.assertEqual(action.text(), "测试命令")
        self.assertEqual(action.shortcut().toString(), "Ctrl+Alt+H")
        self.assertIsNone(registry.action("missing", host))
        host.deleteLater()

    def test_enabled_state_and_shortcut_refresh(self) -> None:
        enabled = {"value": False}
        registry = CommandRegistry(Icons("#000", "#777"))
        command = registry.register(
            Command(
                "test.gated",
                "条件命令",
                lambda: None,
                "Ctrl+Alt+G",
                enabled_when=lambda: enabled["value"],
            )
        )
        host = QWidget()
        registry.install_shortcuts(host)
        self.assertFalse(command._shortcut.isEnabled())
        action = registry.action("test.gated", host)
        self.assertFalse(action.isEnabled())
        enabled["value"] = True
        registry.refresh()
        self.assertTrue(command._shortcut.isEnabled())
        registry.trigger("test.gated")
        host.deleteLater()


if __name__ == "__main__":
    unittest.main()
