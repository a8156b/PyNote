from __future__ import annotations

import os
import tempfile
import unittest
import zipfile
from pathlib import Path

os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication

from pynote import asset_codec
from pynote.config import ASSET_DIR
from pynote.docx_io import export_docx, import_docx
from pynote.document_import import import_document, import_html, import_markdown
from pynote.exporter import export_markdown, export_pdf
from pynote.document_import import import_pdf
from pynote.share_export import export_share_zip


class ImportExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="pynote-io-"))
        self.image_name = f"io-{os.urandom(4).hex()}.png"
        image = QImage(8, 6, QImage.Format_RGB32)
        image.fill(QColor("#c0392b"))
        asset_codec.save_image(self.image_name, image)
        self.png = self.root / "pic.png"
        self.png.write_bytes((ASSET_DIR / self.image_name).read_bytes())

    def test_html_import_localizes_images(self) -> None:
        source = self.root / "sample.html"
        source.write_text(
            '<html><head><title>导入网页</title><style>p{color:red}</style></head>'
            '<body><h1>标题</h1><p>正文</p><img src="pic.png"></body></html>',
            encoding="utf-8",
        )
        imported = import_html(source)
        self.assertEqual(imported.title, "导入网页")
        self.assertIn("asset:", imported.html)
        self.assertNotIn("<style", imported.html)
        name = imported.html.split("asset:", 1)[1].split('"', 1)[0]
        self.assertTrue((ASSET_DIR / name).is_file())
        self.assertIn("正文", imported.text)

    def test_markdown_import_tables_todos_code_and_images(self) -> None:
        source = self.root / "sample.md"
        source.write_text(
            "# 导入文档\n\n- [ ] 待办\n- [x] 完成\n\n"
            "| 列A | 列B |\n| --- | --- |\n| 1 | 2 |\n\n"
            "```python\nprint('hi')\n```\n\n![示意图](pic.png)\n",
            encoding="utf-8",
        )
        imported = import_markdown(source)
        self.assertEqual(imported.title, "导入文档")
        self.assertIn("<table", imported.html)
        self.assertIn("☐", imported.html)
        self.assertIn("☑", imported.html)
        self.assertIn("Consolas", imported.html)
        self.assertIn("asset:", imported.html)
        self.assertNotIn("导入文档", imported.text)

    def test_docx_round_trip_keeps_text_table_image_and_heading(self) -> None:
        page = {
            "id": 1,
            "title": "DOCX 文档",
            "html": (
                "<h1>一级标题</h1><p>普通正文 <b>加粗</b></p>"
                "<ol><li>第一项</li><li>第二项</li></ol>"
                '<table border="1"><tr><td>单元格A</td><td>单元格B</td></tr></table>'
                f'<p><img src="asset:{self.image_name}" /></p>'
            ),
            "text": "一级标题 普通正文 加粗 第一项 第二项 单元格A 单元格B",
            "created_at": "2026-01-01 10:00:00",
            "ink": "{}",
            "objects": "{}",
        }
        target = self.root / "roundtrip.docx"
        export_docx(page, target)
        self.assertTrue(target.exists())
        imported = import_docx(target)
        self.assertEqual(imported.title, "DOCX 文档")
        self.assertIn("一级标题", imported.html)
        self.assertIn("加粗", imported.html)
        self.assertIn("第一项", imported.html)
        self.assertIn("<table", imported.html)
        self.assertIn("单元格A", imported.text)
        self.assertIn("asset:", imported.html)

    def test_pdf_import_creates_attachment_and_preview(self) -> None:
        source = self.root / "demo.pdf"
        export_pdf(
            {
                "title": "PDF 来源",
                "html": "<h1>PDF 来源</h1><p>Preview body</p>",
                "text": "PDF 来源 Preview body",
                "created_at": "2026-01-01 10:00:00",
                "ink": "{}",
                "objects": "{}",
            },
            source,
        )
        imported = import_pdf(source)
        self.assertEqual(imported.title, "demo")
        self.assertGreaterEqual(len(imported.objects), 1)
        self.assertTrue(any(item.get("type") == "file" for item in imported.objects))
        self.assertTrue(any(item.get("type") != "file" for item in imported.objects))

    def test_share_zip_contains_index_pages_and_assets(self) -> None:
        page = {
            "id": 1,
            "title": "分享页面",
            "html": f'<p>内容</p><p><img src="asset:{self.image_name}" /></p>',
            "text": "内容",
            "created_at": "2026-01-01 10:00:00",
            "ink": "{}",
            "objects": "{}",
        }
        target = self.root / "share.zip"
        self.assertEqual(export_share_zip([page], target, "测试分享"), 1)
        with zipfile.ZipFile(target) as archive:
            names = set(archive.namelist())
        self.assertIn("index.html", names)
        self.assertIn("pages/page-001.html", names)
        self.assertIn(f"assets/{self.image_name}", names)

    def test_markdown_resource_mode_creates_relative_assets(self) -> None:
        target = self.root / "resource.md"
        page = {
            "id": 1,
            "title": "资源导出",
            "html": f'<p>正文</p><p><img src="asset:{self.image_name}" /></p>',
            "text": "正文",
            "created_at": "2026-01-01 10:00:00",
            "ink": "{}",
            "objects": "{}",
        }
        export_markdown(page, target, resource_mode=True)
        content = target.read_text(encoding="utf-8")
        self.assertNotIn("data:image", content)
        self.assertIn("resource_assets", content)
        self.assertTrue((self.root / "resource_assets" / self.image_name).is_file())


if __name__ == "__main__":
    unittest.main()
