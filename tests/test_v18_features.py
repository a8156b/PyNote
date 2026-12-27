from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

from pynote import asset_codec, ocr
from pynote.config import ASSET_DIR
from pynote.ocr_dialog import OcrOptionsDialog, OcrReviewDialog
from pynote.store import Store
from pynote.template_io import export_template_package, import_template_package
from pynote.template_preview import template_preview_html
from pynote.template_manager import TemplateManagerDialog


class V18FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="pynote-v18-"))
        self.store = Store(self.root / "notes.db", self.root / "backups", self.root / "assets")
        self.store.ensure_seed()
        self.template_id = self.store.create_template(
            "自定义模板", "说明", "<p>内容</p>", "标题", category="工作"
        )

    def tearDown(self) -> None:
        self.store.close()

    def test_template_categories_rename_edit_and_delete(self) -> None:
        self.store.update_template(
            self.template_id,
            name="改名后的模板",
            description="新说明",
            category="学习",
            title="新标题",
            html="<p>新内容</p>",
        )
        template = self.store.get_template(self.template_id)
        self.assertEqual(template["name"], "改名后的模板")
        self.assertEqual(template["category"], "学习")
        self.assertEqual(template["description"], "新说明")
        self.assertIn("新内容", template["html"])
        builtin = next(item for item in self.store.list_templates() if item["builtin"])
        self.assertTrue(str(builtin.get("category") or ""))
        with self.assertRaises(ValueError):
            self.store.update_template(int(builtin["id"]), name="不允许改")
        manager = TemplateManagerDialog(None, self.store, None)
        self.assertEqual(manager.list.count(), 1)
        manager.close()
        self.store.delete_template(self.template_id)
        self.assertIsNone(self.store.get_template(self.template_id))

    def test_ocr_review_edits_each_page_and_chooses_action(self) -> None:
        entries = [
            {"title": "第 1 页", "text": "第一页原文", "image": None},
            {"title": "第 2 页", "text": "第二页原文", "image": None},
        ]
        dialog = OcrReviewDialog(None, entries, can_append=True)
        dialog.text_edit.setPlainText("第一页修改")
        dialog.page_combo.setCurrentIndex(1)
        self.assertEqual(dialog.text_edit.toPlainText(), "第二页原文")
        dialog.text_edit.setPlainText("第二页修改")
        dialog.new_button.click()
        self.assertEqual(dialog.action, "new")
        reviewed = dialog.reviewed_entries()
        self.assertEqual(reviewed[0]["review_text"], "第一页修改")
        self.assertEqual(reviewed[1]["review_text"], "第二页修改")

    def test_ocr_review_append_is_disabled_without_current_page(self) -> None:
        dialog = OcrReviewDialog(
            None, [{"title": "图片", "text": "原文", "image": None}], can_append=False
        )
        self.assertFalse(dialog.append_button.isEnabled())
        dialog.close()

    def test_template_package_round_trip_copies_assets(self) -> None:
        from PySide6.QtGui import QColor, QImage

        image_name = f"template-{self.template_id}.png"
        image = QImage(8, 6, QImage.Format_RGB32)
        image.fill(QColor("#c0392b"))
        self.assertTrue(asset_codec.save_image(image_name, image))
        self.store.update_template(
            self.template_id,
            html=f'<p>模板正文</p><img src="asset:{image_name}" />',
            category="学习",
        )
        target = self.root / "templates.zip"
        self.assertEqual(export_template_package(self.store, [self.template_id], target), 1)
        (ASSET_DIR / image_name).unlink(missing_ok=True)
        self.store.delete_template(self.template_id)
        self.assertEqual(import_template_package(self.store, target), 1)
        imported = next(
            item for item in self.store.list_templates() if item["name"] == "自定义模板"
        )
        self.assertEqual(imported["category"], "学习")
        self.assertIn("模板正文", imported["html"])
        self.assertTrue((ASSET_DIR / image_name).is_file())

    def test_ocr_options_and_layout_modes(self) -> None:
        dialog = OcrOptionsDialog(None, [("zh-Hans-CN", "中文")], "zh-Hans-CN", 90, "columns")
        self.assertEqual(
            dialog.value(), {"language": "zh-Hans-CN", "rotation": 90, "layout": "columns"}
        )
        dialog.close()

        class FakeRect:
            def __init__(self, x: int, y: int, width: int = 30, height: int = 20) -> None:
                self.x, self.y, self.width, self.height = x, y, width, height

        class FakeWord:
            def __init__(self, text: str, x: int, y: int) -> None:
                self.text = text
                self.bounding_rect = FakeRect(x, y)

        class FakeLine:
            def __init__(self, words: list[FakeWord]) -> None:
                self.words = words
                self.text = " ".join(word.text for word in words)

        table_lines = [
            FakeLine([FakeWord("列A", 10, 10), FakeWord("列B", 300, 10)]),
            FakeLine([FakeWord("1", 10, 50), FakeWord("2", 300, 50)]),
        ]
        table = ocr._layout_lines(table_lines, "table")
        self.assertIn("| 列A | 列B |", table)
        columns_lines = [
            FakeLine([FakeWord("左一", 10, 10)]),
            FakeLine([FakeWord("左二", 10, 50)]),
            FakeLine([FakeWord("右一", 320, 10)]),
            FakeLine([FakeWord("右二", 320, 50)]),
        ]
        columns = ocr._layout_lines(columns_lines, "columns")
        self.assertEqual(columns, "左一\n左二\n\n右一\n右二")

    def test_canvas_template_preview_renders_image(self) -> None:
        self.store.update_template(
            self.template_id,
            ink='{"v":2,"width":600,"height":120,"strokes":[{"points":[[10,10],[80,80]],"color":"#c0392b","width":3,"mode":"pen","shape":"free"}]}',
        )
        template = self.store.get_template(self.template_id)
        preview = template_preview_html(template)
        self.assertIn("data:image/png;base64,", preview)


if __name__ == "__main__":
    unittest.main()
