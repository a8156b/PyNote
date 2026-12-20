from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pynote.settings import SETTINGS_VERSION, AppSettings


class SettingsTests(unittest.TestCase):
    def test_existing_values_survive_and_defaults_are_added(self) -> None:
        path = Path(tempfile.mkdtemp(prefix="pynote-settings-")) / "settings.ini"
        from PySide6.QtCore import QSettings

        raw = QSettings(str(path), QSettings.IniFormat)
        raw.setValue("theme", "dark")
        raw.sync()

        settings = AppSettings(path)
        self.assertEqual(settings.value("theme"), "dark")
        self.assertEqual(settings.value("settings_version"), SETTINGS_VERSION)
        self.assertEqual(settings.value("todo_shape"), "square")
        settings.sync()


if __name__ == "__main__":
    unittest.main()
