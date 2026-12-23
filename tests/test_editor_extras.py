from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from pynote.canvas import FloatingTextItem
from pynote.formula import latex_to_html, render_formula_png
from pynote.main_window import MainWindow
from pynote.store import Store


class EditorExtrasTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-editor-extras-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        self.store.ensure_seed()
        self.window = MainWindow(self.store)
        self.window.show()
        self.editor = self.window.editor
        self.overlay = self.editor.ink_overlay

    def tearDown(self) -> None:
        self.window.close()
        self.store.close()

    def test_text_box_add_and_undo(self) -> None:
        self.overlay.add_text("标注内容", x=10, y=20)
        self.assertEqual(self.overlay.objects[0]["type"], "text")
        self.assertIsInstance(self.overlay.image_items[0], FloatingTextItem)
        self.overlay.undo()
        self.assertEqual(self.overlay.objects, [])
        self.overlay.redo()
        self.assertEqual(len(self.overlay.objects), 1)

    def test_insert_textbox_command(self) -> None:
        cursor = self.editor.editor.textCursor()
        self.editor.editor.setTextCursor(cursor)
        with patch(
            "pynote.editor_insert.QInputDialog.getMultiLineText",
            return_value=("新的标注", True),
        ):
            self.editor._insert_textbox()
        self.assertEqual(self.overlay.objects[0]["text"], "新的标注")

    def test_insert_callout(self) -> None:
        with patch(
            "pynote.editor_insert.QInputDialog.getMultiLineText",
            return_value=("注意事项", True),
        ):
            self.editor._insert_callout()
        text = self.editor.editor.toPlainText()
        self.assertIn("提示", text)
        self.assertIn("注意事项", text)

    def test_markdown_shortcut_applies_style(self) -> None:
        self.editor.editor.setPlainText("")
        self.editor._apply_markdown_shortcut("##")
        self.assertEqual(self.editor.style_combo.currentText(), "标题 2")

    def test_code_style_highlights_keywords(self) -> None:
        self.editor.editor.setPlainText("def foo():\n    return 1")
        self.editor._apply_style("代码")
        self.editor._code_highlighter.rehighlight()
        block = self.editor.editor.document().begin()
        self.assertEqual(block.charFormat().fontFamilies(), ["Consolas"])
        ranges = block.layout().formats()
        self.assertTrue(ranges)
        self.assertEqual(
            ranges[0].format.foreground().color().name(),
            self.window.theme.c["accent"],
        )

    def test_formula_conversion_and_insert(self) -> None:
        html = latex_to_html(r"E = mc^2 + \frac{a}{b} + \sqrt{x} + \alpha")
        self.assertIn("<sup>2</sup>", html)
        self.assertIn("&frasl;", html)
        self.assertIn("√(x)", html)
        self.assertIn("α", html)
        self.assertTrue(render_formula_png(r"\frac{1}{2}").startswith(b"\x89PNG"))
        before = len(self.overlay.objects)
        with patch(
            "pynote.editor_insert.QInputDialog.getText",
            return_value=(r"\frac{1}{2}", True),
        ):
            self.editor._insert_formula()
        self.assertEqual(len(self.overlay.objects), before + 1)
        self.assertFalse(self.overlay.image_items[-1].image.isNull())


if __name__ == "__main__":
    unittest.main()
