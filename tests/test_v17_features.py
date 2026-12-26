from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtGui import QColor, QFont, QImage, QPainter
from PySide6.QtWidgets import QApplication

from pynote import ocr
from pynote.canvas_data import encode_ink, encode_objects
from pynote.exporter import export_pdf
from pynote.store import Store


class V17FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="pynote-v17-"))
        self.store = Store(self.root / "notes.db", self.root / "backups", self.root / "assets")
        self.store.ensure_seed()
        self.book1 = self.store.create_notebook("筛选甲")
        self.book2 = self.store.create_notebook("筛选乙")
        self.sec1 = self.store.create_section(self.book1, "分区一")
        self.sec2 = self.store.create_section(self.book2, "分区二")
        self.alpha = self.store.create_page(
            self.sec1, "Alpha", "<p>alpha apple 中文</p>", "alpha apple 中文", at_top=False
        )
        self.beta = self.store.create_page(
            self.sec2, "Beta", "<p>alpha banana</p>", "alpha banana", at_top=False
        )

    def tearDown(self) -> None:
        self.store.close()

    def test_search_advanced_filters(self) -> None:
        self.assertEqual(
            {row["id"] for row in self.store.search("alpha", notebook_id=self.book1)}, {self.alpha}
        )
        self.assertEqual(
            {row["id"] for row in self.store.search("alpha", section_id=self.sec2)}, {self.beta}
        )
        self.assertEqual(self.store.search("", notebook_id=self.book2)[0]["id"], self.beta)
        self.store.conn.execute(
            "UPDATE pages SET updated_at = '2020-01-01T00:00:00' WHERE id = ?", (self.alpha,)
        )
        self.store.conn.commit()
        self.assertEqual(
            [row["id"] for row in self.store.search("alpha", days=30)], [self.beta]
        )

    def test_saved_search_remembers_all_filters(self) -> None:
        search_id = self.store.save_search(
            "筛选保存", "alpha", None, self.book2, self.sec2, 30
        )
        saved = self.store.get_search(search_id)
        self.assertEqual(saved["notebook_id"], self.book2)
        self.assertEqual(saved["section_id"], self.sec2)
        self.assertEqual(saved["days"], 30)
        self.assertEqual(saved["notebook_name"], "筛选乙")
        self.assertEqual(saved["section_name"], "分区二")

    def test_template_saves_canvas(self) -> None:
        ink = encode_ink(
            600,
            200,
            [{"points": [[10, 10], [80, 80]], "color": "#c0392b", "width": 3, "mode": "pen", "shape": "free"}],
        )
        objects = encode_objects(
            600, [{"id": "o1", "name": "floating.png", "x": 20, "y": 30, "w": 50, "h": 50}]
        )
        template_id = self.store.create_template(
            "带画布模板", "测试", "<h2>模板正文</h2>", "模板标题", ink=ink, objects=objects
        )
        page_id = self.store.create_page_from_template(self.sec1, template_id)
        page = self.store.get_page(page_id)
        self.assertIn("模板正文", page["html"])
        self.assertIn("floating.png", page["objects"])
        self.assertIn("80", page["ink"])

    def test_search_dialog_uses_advanced_filters_and_saves_them(self) -> None:
        from pynote.icons import Icons
        from pynote.search_dialog import SearchDialog
        from pynote.theme import LIGHT_THEME

        dialog = SearchDialog(
            None,
            self.store,
            Icons(LIGHT_THEME.c["text"], LIGHT_THEME.c["accent"]),
            LIGHT_THEME,
        )
        dialog.search_edit.setText("alpha")
        dialog.notebook_combo.setCurrentIndex(dialog.notebook_combo.findData(self.book2))
        dialog._run_search()
        self.assertEqual([item["id"] for item in dialog.results], [self.beta])
        with patch(
            "pynote.search_dialog.QInputDialog.getText",
            return_value=("按笔记本筛选", True),
        ):
            dialog._save_current_search()
        saved = self.store.list_saved_searches()[0]
        self.assertEqual(saved["name"], "按笔记本筛选")
        self.assertEqual(saved["notebook_id"], self.book2)
        dialog.close()

    @unittest.skipUnless(ocr.is_available(), "当前环境没有 Windows OCR 语言包")
    def test_windows_ocr_recognizes_chinese(self) -> None:
        image = QImage(1000, 260, QImage.Format_RGB32)
        image.fill(QColor("white"))
        painter = QPainter(image)
        font = QFont("Microsoft YaHei")
        font.setPixelSize(48)
        painter.setFont(font)
        painter.setPen(QColor("black"))
        painter.drawText(30, 100, "文字识别测试")
        painter.drawText(30, 190, "PYNOTE OCR 2026")
        painter.end()
        text = ocr.recognize_qimage(image)
        self.assertIn("文字识别测试", text)
        self.assertIn("OCR", text)

    @unittest.skipUnless(ocr.is_available(), "当前环境没有 Windows OCR 语言包")
    def test_windows_ocr_recognizes_rendered_pdf_page(self) -> None:
        target = self.root / "scan.pdf"
        export_pdf(
            {
                "title": "OCR 扫描页",
                "html": "<h1>OCR SCAN PAGE</h1><p>HELLO OCR 2026</p>",
                "text": "OCR SCAN PAGE HELLO OCR 2026",
                "created_at": "2026-01-01 00:00:00",
                "ink": "{}",
                "objects": "{}",
            },
            target,
        )
        pages = ocr.recognize_pdf(target, lambda index, total: True)
        self.assertEqual(len(pages), 1)
        self.assertIn("OCR", pages[0][2])


if __name__ == "__main__":
    unittest.main()
