from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication, QMessageBox

from pynote.main_window import MainWindow
from pynote.store import Store


class RecoveryUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-recovery-ui-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        self.store.ensure_seed()
        self.window = MainWindow(self.store)
        self.window.show()
        self.window.recovery.clear_all()

    def tearDown(self) -> None:
        self.window.recovery.clear_all()
        self.window.close()
        self.store.close()

    def test_pending_journal_can_be_restored(self) -> None:
        page_id = self.window.active_page_id
        journal = self.window.recovery
        journal.write(
            page_id,
            {
                "title": "恢复标题",
                "html": "<p>恢复内容</p>",
                "text": "恢复内容",
                "ink": '{"v":2,"width":100,"height":50,"strokes":[]}',
                "objects": '{"v":2,"width":100,"items":[]}',
            },
        )
        with patch(
            "pynote.main_window.QMessageBox.question",
            return_value=QMessageBox.Yes,
        ):
            self.window.check_recovery()
        page = self.store.get_page(page_id)
        self.assertEqual(page["title"], "恢复标题")
        self.assertEqual(page["text"], "恢复内容")
        self.assertEqual(journal.pending(), [])


if __name__ == "__main__":
    unittest.main()
