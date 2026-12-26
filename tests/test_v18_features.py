from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

from pynote.ocr_dialog import OcrReviewDialog
from pynote.store import Store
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


if __name__ == "__main__":
    unittest.main()
