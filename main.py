"""PyNote —— 一个本地优先的 OneNote 风格笔记本。"""
from __future__ import annotations

import sys
import traceback
from pathlib import Path

from PySide6.QtCore import QLockFile, QTimer
from PySide6.QtGui import QFont, QIcon
from PySide6.QtWidgets import QApplication, QInputDialog, QLineEdit, QMessageBox

from pynote.config import APP_NAME, APP_VERSION, DATA_DIR, ICON_PATH, ensure_dirs
from pynote.main_window import MainWindow
from pynote.store import Store, StoreLockedError
from pynote.theme import UI_FONT


def _install_excepthook() -> None:
    log_path = DATA_DIR / "error.log"

    def handler(exc_type, exc, tb) -> None:
        try:
            DATA_DIR.mkdir(parents=True, exist_ok=True)
            with log_path.open("a", encoding="utf-8") as handle:
                handle.write("\n" + "=" * 60 + "\n")
                traceback.print_exception(exc_type, exc, tb, file=handle)
        except OSError:
            pass
        QMessageBox.critical(
            None,
            "PyNote 出错了",
            f"发生了意外错误：\n{exc}\n\n详细信息已写入：\n{log_path}",
        )

    sys.excepthook = handler


def main() -> int:
    _install_excepthook()
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(APP_VERSION)
    app.setOrganizationName("PyNote")
    app.setStyle("Fusion")
    app.setFont(QFont(UI_FONT, 9))
    if ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(ICON_PATH)))

    ensure_dirs()
    lock = QLockFile(str(DATA_DIR / "pynote.lock"))
    lock.setStaleLockTime(30_000)
    if not lock.tryLock(200):
        QMessageBox.information(None, APP_NAME, "PyNote 已经在运行了。\n请在任务栏中切换到已打开的窗口。")
        return 0

    try:
        password = None
        while True:
            try:
                store = Store(password=password)
                break
            except StoreLockedError as error:
                password, accepted = QInputDialog.getText(
                    None,
                    "解锁 PyNote",
                    f"{error}\n请输入访问密码：",
                    QLineEdit.Password,
                )
                if not accepted or not password:
                    return 0
        store.ensure_seed()
        window = MainWindow(store)
        window.show()
        QTimer.singleShot(300, window.check_recovery)
        return app.exec()
    finally:
        lock.unlock()


if __name__ == "__main__":
    raise SystemExit(main())
