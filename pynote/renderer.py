"""共享页面渲染器。

导出的整页图片、文字 PDF 和后续打印入口都从这里取页面内容，避免各自维护一套
标题、正文、图片、墨迹的绘制逻辑。编辑器仍然使用原生 QTextEdit，但导出路径
已经统一。
"""
from __future__ import annotations

import re

from PySide6.QtCore import QRectF, Qt, QUrl
from PySide6.QtGui import (
    QColor,
    QFont,
    QImage,
    QPainter,
    QTextDocument,
)

from .canvas_data import decode_json, normalize_ink, normalize_objects
from . import asset_codec
from .drawing import Stroke, paint_stroke
from .file_card import DEFAULT_COLORS, draw_file_card
from .text_box import draw_text_box
from .theme import UI_FONT
from .utils import escape_html, full_time

_BODY_RE = re.compile(r"<body[^>]*>(.*)</body>", re.I | re.S)


def page_body_html(page: dict) -> str:
    raw = page.get("html") or ""
    match = _BODY_RE.search(raw)
    return match.group(1) if match else raw


class AssetDocument(QTextDocument):
    """支持正文中的 ``asset:`` 图片路径。"""

    def loadResource(self, resource_type: int, url: QUrl):  # noqa: N802
        if url.scheme() == "asset":
            name = url.path().lstrip("/")
            if resource_type == QTextDocument.ResourceType.ImageResource:
                image = asset_codec.load_image(name)
                if not image.isNull():
                    return image
        return super().loadResource(resource_type, url)


class PageRenderer:
    def __init__(self, page: dict, content_width: int | None = None) -> None:
        self.page = page
        self._width, self._ink_height, self._strokes, self._items = self._parts(page)
        self.content_width = int(content_width or self._width)

    @staticmethod
    def _parts(page: dict) -> tuple[int, float, list[Stroke], list[dict]]:
        ink, _ = normalize_ink(decode_json(page.get("ink"), {}))
        objects, _ = normalize_objects(decode_json(page.get("objects"), {}))
        raw_strokes = ink["strokes"]
        width = float(ink.get("width", 0) or 0)
        height = float(ink.get("height", 0) or 0)
        width = width or float(objects.get("width", 0) or 0)
        items = objects["items"]

        strokes: list[Stroke] = []
        for raw in raw_strokes:
            if isinstance(raw, dict):
                stroke = Stroke.from_dict(raw)
                if stroke is not None:
                    strokes.append(stroke)
        clean_items: list[dict] = []
        for raw in items:
            if not isinstance(raw, dict) or not raw.get("name"):
                continue
            entry = dict(raw)
            entry["name"] = str(raw["name"])
            entry["x"] = float(raw.get("x", 0))
            entry["y"] = float(raw.get("y", 0))
            entry["w"] = max(8.0, float(raw.get("w", 120)))
            entry["h"] = max(8.0, float(raw.get("h", 80)))
            clean_items.append(entry)
        return int(max(320, width or 760)), height, strokes, clean_items

    @property
    def has_canvas(self) -> bool:
        return bool(self._strokes or self._items)

    @property
    def parts(self) -> tuple[int, float, list[Stroke], list[dict]]:
        return self._width, self._ink_height, self._strokes, self._items

    def body_html(self) -> str:
        return page_body_html(self.page)

    def header_html(self) -> str:
        title = escape_html(self.page.get("title") or "无标题页面")
        created = full_time(self.page.get("created_at"))
        return (
            f'<h1 style="font-size:21pt; font-weight:600;">{title}</h1>'
            f'<p style="color:#8a8a8a; font-size:9.5pt;">创建于 {created} · 由 PyNote 导出</p><hr />'
        )

    def header_height(self) -> float:
        doc = AssetDocument()
        font = QFont(UI_FONT)
        font.setPointSizeF(11.0)
        doc.setDefaultFont(font)
        doc.setDocumentMargin(0)
        doc.setHtml(self.header_html())
        doc.setTextWidth(self.content_width)
        doc.documentLayout().documentSize()
        return max(1.0, float(doc.size().height()))

    def text_document(self, document_margin: float = 10, export_header: bool = True) -> AssetDocument:
        doc = AssetDocument()
        font = QFont(UI_FONT)
        font.setPointSizeF(11.0)
        doc.setDefaultFont(font)
        doc.setDocumentMargin(document_margin)
        header = self.header_html() if export_header else ""
        doc.setHtml(header + self.body_html())
        return doc

    def render_overlay(self, top_offset: float = 0.0, height: float | None = None, scale: int = 2) -> QImage:
        """只渲染墨迹和浮动对象（透明背景），供可选择文字 PDF 叠加。"""
        content_width = self.content_width
        ink_height, strokes, items = self._ink_height, self._strokes, self._items
        object_height = 0.0
        for item in items:
            object_height = max(object_height, float(item["y"]) + float(item["h"]))
        canvas_height = max(float(height or 0.0), ink_height, object_height, 1.0)
        image = QImage(
            max(1, int(content_width * scale)),
            max(1, int((top_offset + canvas_height) * scale)),
            QImage.Format_ARGB32_Premultiplied,
        )
        image.fill(Qt.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(scale, scale)
        for item in items:
            target_rect = QRectF(float(item["x"]), top_offset + float(item["y"]), float(item["w"]), float(item["h"]))
            if str(item.get("type") or "") == "file":
                draw_file_card(painter, target_rect, item, DEFAULT_COLORS)
                continue
            if str(item.get("type") or "") == "text":
                draw_text_box(painter, target_rect, item, DEFAULT_COLORS)
                continue
            image_obj = asset_codec.load_image(str(item["name"]))
            if not image_obj.isNull():
                painter.drawImage(target_rect, image_obj)
        if strokes:
            painter.save()
            painter.translate(0, top_offset)
            for stroke in strokes:
                paint_stroke(painter, stroke)
            painter.restore()
        painter.end()
        return image

    def render_image(self, scale: int = 2) -> QImage:
        """把标题、正文、浮动图片和墨迹合成为一张整页预览图。"""
        content_width = self.content_width
        ink_height, strokes, items = self._ink_height, self._strokes, self._items
        title = self.page.get("title") or "无标题页面"
        margin = 46
        header = 78

        body_doc = AssetDocument()
        font = QFont(UI_FONT)
        font.setPointSizeF(11.0)
        body_doc.setDefaultFont(font)
        body_doc.setDocumentMargin(0)
        body_doc.setHtml(self.body_html())
        body_doc.setTextWidth(content_width)
        body_doc.documentLayout().documentSize()
        body_height = max(1.0, float(body_doc.size().height()))

        object_height = 0.0
        for item in items:
            object_height = max(object_height, item["y"] + item["h"])
        canvas_height = max(body_height, ink_height, object_height, 120.0)
        width = int(content_width + margin * 2)
        height = int(header + canvas_height + margin * 2)

        image = QImage(width * scale, height * scale, QImage.Format_ARGB32_Premultiplied)
        image.fill(QColor("#ffffff"))
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.scale(scale, scale)

        title_font = QFont(UI_FONT)
        title_font.setPointSizeF(20.0)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor("#252321"))
        painter.drawText(
            QRectF(margin, margin, content_width, 32),
            Qt.AlignLeft | Qt.AlignVCenter,
            title,
        )

        meta_font = QFont(UI_FONT)
        meta_font.setPointSizeF(8.5)
        painter.setFont(meta_font)
        painter.setPen(QColor("#8a8a8a"))
        painter.drawText(
            QRectF(margin, margin + 36, content_width, 18),
            Qt.AlignLeft | Qt.AlignVCenter,
            f"创建于 {full_time(self.page.get('created_at'))} · 由 PyNote 导出",
        )
        painter.setPen(QColor("#e5e0da"))
        painter.drawLine(margin, margin + 60, margin + content_width, margin + 60)

        body_y = margin + header
        painter.save()
        painter.translate(margin, body_y)
        body_doc.drawContents(painter, QRectF(0, 0, content_width, body_height))
        painter.restore()

        for item in items:
            target_rect = QRectF(margin + item["x"], body_y + item["y"], item["w"], item["h"])
            if str(item.get("type") or "") == "file":
                draw_file_card(painter, target_rect, item, DEFAULT_COLORS)
                continue
            if str(item.get("type") or "") == "text":
                draw_text_box(painter, target_rect, item, DEFAULT_COLORS)
                continue
            image_obj = asset_codec.load_image(str(item["name"]))
            if image_obj.isNull():
                continue
            painter.drawImage(target_rect, image_obj)

        if strokes:
            ink_image = QImage(
                max(1, int(content_width * scale)),
                max(1, int(canvas_height * scale)),
                QImage.Format_ARGB32_Premultiplied,
            )
            ink_image.fill(Qt.transparent)
            ink_painter = QPainter(ink_image)
            ink_painter.setRenderHint(QPainter.Antialiasing)
            ink_painter.scale(scale, scale)
            for stroke in strokes:
                paint_stroke(ink_painter, stroke)
            ink_painter.end()
            painter.drawImage(QRectF(margin, body_y, content_width, canvas_height), ink_image)

        painter.end()
        return image


def page_has_canvas(page: dict) -> bool:
    return PageRenderer(page).has_canvas


def render_page_image(page: dict, scale: int = 2) -> QImage:
    return PageRenderer(page).render_image(scale)
