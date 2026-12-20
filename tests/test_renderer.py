from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

from pynote.exporter import export_html, export_markdown
from pynote.renderer import PageRenderer, page_has_canvas


class RendererTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_text_document_contains_title_and_body(self) -> None:
        page = {
            "title": "渲染测试",
            "html": "<p>正文内容</p>",
            "created_at": "2025-01-01T00:00:00",
        }
        document = PageRenderer(page).text_document()
        text = document.toPlainText()
        self.assertIn("渲染测试", text)
        self.assertIn("正文内容", text)

    def test_canvas_image_renders_ink_and_floating_object(self) -> None:
        page = {
            "title": "画布渲染",
            "html": "<p>正文</p>",
            "created_at": "2025-01-01T00:00:00",
            "ink": json.dumps(
                {
                    "v": 2,
                    "width": 600,
                    "height": 400,
                    "strokes": [
                        {
                            "points": [[10, 10], [200, 200]],
                            "color": "#7719aa",
                            "width": 3,
                            "mode": "pen",
                            "shape": "free",
                        }
                    ],
                }
            ),
            "objects": "{}",
        }
        self.assertTrue(page_has_canvas(page))
        renderer = PageRenderer(page)
        image = renderer.render_image(scale=1)
        self.assertFalse(image.isNull())
        self.assertGreaterEqual(image.width(), 600)
        self.assertGreaterEqual(image.height(), 300)

    def test_export_html_and_markdown_still_work(self) -> None:
        directory = Path(tempfile.mkdtemp(prefix="pynote-renderer-"))
        page = {
            "title": "普通页面",
            "html": "<p>可复制正文</p>",
            "text": "可复制正文",
            "created_at": "2025-01-01T00:00:00",
        }
        html_path = directory / "page.html"
        md_path = directory / "page.md"
        export_html(page, html_path)
        export_markdown(page, md_path)
        self.assertIn("可复制正文", html_path.read_text(encoding="utf-8"))
        self.assertIn("可复制正文", md_path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
