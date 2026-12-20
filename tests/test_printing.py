from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QApplication

from pynote.printing import paint_page


class PrintingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_print_text_page_to_pdf(self) -> None:
        directory = Path(tempfile.mkdtemp(prefix="pynote-print-"))
        target = directory / "text.pdf"
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(str(target))
        paint_page(
            printer,
            {
                "title": "打印测试",
                "html": "<p>可打印正文</p>",
                "created_at": "2025-01-01T00:00:00",
            },
        )
        self.assertTrue(target.exists())
        self.assertGreater(target.stat().st_size, 100)

    def test_print_canvas_page_to_pdf(self) -> None:
        directory = Path(tempfile.mkdtemp(prefix="pynote-print-canvas-"))
        target = directory / "canvas.pdf"
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(str(target))
        paint_page(
            printer,
            {
                "title": "画布打印",
                "html": "<p>正文</p>",
                "created_at": "2025-01-01T00:00:00",
                "ink": (
                    '{"v":2,"width":600,"height":300,"strokes":'
                    '[{"points":[[1,1],[50,50]],"color":"#000","width":2,"mode":"pen","shape":"free"}]}'
                ),
            },
        )
        self.assertTrue(target.exists())
        self.assertGreater(target.stat().st_size, 100)


if __name__ == "__main__":
    unittest.main()
