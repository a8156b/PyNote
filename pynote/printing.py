"""打印入口：通过共享 PageRenderer 输出当前页面。"""
from __future__ import annotations

from PySide6.QtCore import QMarginsF, QRectF
from PySide6.QtGui import QPageLayout, QPageSize, QPainter
from PySide6.QtPrintSupport import QPrinter, QPrintPreviewDialog

from .renderer import PageRenderer


def paint_page(printer: QPrinter, page: dict, scale_percent: int = 100) -> None:
    """把一页渲染到打印机（也用于打印预览）。"""
    renderer = PageRenderer(page)
    if not renderer.has_canvas:
        renderer.text_document(document_margin=10, export_header=True).print_(printer)
        return

    image = renderer.render_image(scale=2)
    painter = QPainter(printer)
    page_rect = printer.pageLayout().paintRectPixels(printer.resolution())
    target_width = page_rect.width() * max(50, min(150, int(scale_percent))) / 100.0
    scale = target_width / max(1, image.width())
    source_height = max(1, int(page_rect.height() / max(scale, 0.0001)))
    x = page_rect.x() + (page_rect.width() - target_width) / 2
    y = 0
    first = True
    while y < image.height():
        if not first:
            printer.newPage()
        chunk = min(source_height, image.height() - y)
        target = QRectF(
            x,
            page_rect.y(),
            target_width,
            chunk * scale,
        )
        painter.drawImage(target, image, QRectF(0, y, image.width(), chunk))
        y += chunk
        first = False
    painter.end()


def paint_pages(printer: QPrinter, pages: list[dict], scale_percent: int = 100) -> None:
    for index, page in enumerate(pages):
        if index:
            printer.newPage()
        paint_page(printer, page, scale_percent)


def show_print_preview(parent, pages, margin_mm: int = 15, scale_percent: int = 100) -> None:
    if isinstance(pages, dict):
        pages = [pages]
    pages = [page for page in pages if page]
    if not pages:
        return
    printer = QPrinter(QPrinter.HighResolution)
    printer.setPageSize(QPageSize(QPageSize.A4))
    margin = max(0, min(40, int(margin_mm)))
    printer.setPageMargins(QMarginsF(margin, margin, margin, margin), QPageLayout.Millimeter)
    printer.setDocName(pages[0].get("title") or "PyNote 页面")
    preview = QPrintPreviewDialog(printer, parent)
    preview.setWindowTitle(f"打印预览 - {pages[0].get('title') or '无标题页面'}")
    preview.paintRequested.connect(lambda target: paint_pages(target, pages, scale_percent))
    preview.exec()
