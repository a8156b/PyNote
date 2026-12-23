from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_FONTDIR", r"C:\Windows\Fonts")

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor
from PySide6.QtPrintSupport import QPrinter
from PySide6.QtWidgets import QApplication

from pynote.canvas_data import encode_ink, encode_objects
from pynote.drawing import Stroke
from pynote.exporter import export_pdf
from pynote.printing import paint_page

try:
    from PySide6.QtPdf import QPdfDocument
except Exception:  # pragma: no cover
    QPdfDocument = None


@unittest.skipIf(QPdfDocument is None, "QtPdf 不可用")
class PdfExportTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_canvas_pdf_keeps_selectable_text_and_overlay(self) -> None:
        directory = Path(tempfile.mkdtemp(prefix="pynote-pdf-"))
        target = directory / "canvas.pdf"
        ink = encode_ink(
            600,
            300,
            [Stroke([QPointF(20, 20), QPointF(160, 80)], QColor("#c0392b"), 4).to_dict()],
        )
        objects = encode_objects(
            600,
            [{"id": "t1", "name": "text", "type": "text", "text": "note", "x": 20, "y": 80, "w": 100, "h": 50}],
        )
        export_pdf(
            {
                "title": "PDF Title",
                "html": "<h1>Heading</h1><p>Selectable body 123</p>",
                "text": "Heading Selectable body 123",
                "created_at": "2026-01-01 10:00:00",
                "ink": ink,
                "objects": objects,
            },
            target,
        )
        document = QPdfDocument()
        document.load(str(target))
        text = document.getAllText(0).text()
        self.assertIn("Selectable body", text)
        self.assertGreater(target.stat().st_size, 10000)

    def test_text_print_scale_is_applied(self) -> None:
        directory = Path(tempfile.mkdtemp(prefix="pynote-print-scale-"))
        target = directory / "scaled.pdf"
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(str(target))
        paint_page(
            printer,
            {
                "title": "Scaled Print",
                "html": "<p>Scaled body text 456</p>",
                "created_at": "2026-01-01 10:00:00",
            },
            scale_percent=80,
        )
        document = QPdfDocument()
        document.load(str(target))
        self.assertGreaterEqual(document.pageCount(), 1)
        self.assertIn("Scaled body", document.getAllText(0).text())


if __name__ == "__main__":
    unittest.main()
