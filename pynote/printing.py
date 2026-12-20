"""打印入口：通过共享 PageRenderer 输出当前页面。"""
from __future__ import annotations

from PySide6.QtCore import QMarginsF, QRectF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog

from .renderer import PageRenderer


def paint_page(printer: QPrinter, page: dict) -> None:
    """把一页渲染到打印机（也用于打印预览）。"""
    renderer = PageRenderer(page)
    if not renderer.has_canvas:
        renderer.text_document(document_margin=10, export_header=True).print_(printer)
        return

    image = renderer.render_image(scale=2)
    painter = QPainter(printer)
    page_rect = printer.pageLayout().paintRectPixels(printer.resolution())
    scale = page_rect.width() / max(1, image.width())
    source_height = max(1, int(page_rect.height() / max(scale, 0.0001)))
    y = 0
    first = True
    while y < image.height():
        if not first:
            printer.newPage()
        chunk = min(source_height, image.height() - y)
        target = QRectF(
            page_rect.x(),
            page_rect.y(),
            page_rect.width(),
            chunk * scale,
        )
        painter.drawImage(target, image, QRectF(0, y, image.width(), chunk))
        y += chunk
        first = False
    painter.end()


def show_print_preview(parent, page: dict) -> None:
    printer = QPrinter(QPrinter.HighResolution)
    printer.setPageSize(QPageSize(QPageSize.A4))
    printer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Millimeter)
    printer.setDocName(page.get("title") or "PyNote 页面")
    preview = QPrintPreviewDialog(printer, parent)
    preview.setWindowTitle(f"打印预览 - {page.get('title') or '无标题页面'}")
    preview.paintRequested.connect(lambda target: paint_page(target, page))
    preview.exec()
