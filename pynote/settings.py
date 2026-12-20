"""设置的版本化封装。

以后增加标签视图、模板、同步等设置项时，先写进 ``DEFAULTS``，旧配置文件
会自动补齐缺失项，不需要在每个界面里判断配置是否存在。
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QSettings

SETTINGS_VERSION = 1

DEFAULTS = {
    "theme": "light",
    "todo_shape": "square",
}


class AppSettings:
    def __init__(self, path: Path | str) -> None:
        self._settings = QSettings(str(path), QSettings.IniFormat)
        self._migrate()

    def _migrate(self) -> None:
        try:
            version = int(self._settings.value("settings_version", 0) or 0)
        except (TypeError, ValueError):
            version = 0
        if version < SETTINGS_VERSION:
            for key, value in DEFAULTS.items():
                if not self._settings.contains(key):
                    self._settings.setValue(key, value)
            self._settings.setValue("settings_version", SETTINGS_VERSION)
            self._settings.sync()

    def value(self, key: str, default=None):
        return self._settings.value(key, DEFAULTS.get(key, default))

    def setValue(self, key: str, value) -> None:  # noqa: N802
        self._settings.setValue(key, value)

    def contains(self, key: str) -> bool:
        return self._settings.contains(key)

    def sync(self) -> None:
        self._settings.sync()
