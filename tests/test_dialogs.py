from __future__ import annotations

import unittest

from PySide6.QtWidgets import QApplication

from pynote.dialogs import PrintOptionsDialog, PromptDialog, TagDialog


class DialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_tag_dialog_returns_checked_and_new_tags(self) -> None:
        dialog = TagDialog(
            None,
            [{"name": "工作", "page_count": 2}, {"name": "重要", "page_count": 1}],
            ["工作"],
        )
        self.assertEqual(dialog.value(), ["工作"])
        dialog.new_edit.setText("新标签，另一个")
        self.assertEqual(dialog.value(), ["工作", "新标签", "另一个"])
        dialog.deleteLater()

    def test_tag_dialog_without_new_tag_input(self) -> None:
        dialog = TagDialog(
            None,
            [{"name": "工作", "page_count": 2}],
            [],
            show_new=False,
        )
        self.assertEqual(dialog.value(), [])
        dialog.deleteLater()

    def test_prompt_dialog_has_no_missing_attribute(self) -> None:
        dialog = PromptDialog(None, "重命名", "名称", "旧名称")
        self.assertEqual(dialog.value(), "旧名称")
        dialog.deleteLater()

    def test_print_options_defaults(self) -> None:
        dialog = PrintOptionsDialog(None)
        self.assertEqual(
            dialog.value(),
            {"margin_mm": 15, "scale_percent": 100, "scope": "page"},
        )
        dialog.deleteLater()


if __name__ == "__main__":
    unittest.main()
