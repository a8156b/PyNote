"""Windows 内置 OCR：识别图片和 PDF 渲染页中的文字。"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter, QTransform


class OcrUnavailable(RuntimeError):
    pass


def available_languages() -> list[tuple[str, str]]:
    try:
        from winrt.windows.media.ocr import OcrEngine

        return [
            (str(language.language_tag), str(language.display_name))
            for language in OcrEngine.available_recognizer_languages
        ]
    except Exception:
        return []


def _engine(language: str | None = None):
    try:
        from winrt.windows.globalization import Language
        from winrt.windows.media.ocr import OcrEngine
    except Exception as error:  # pragma: no cover - depends on Windows install
        raise OcrUnavailable("当前系统没有可用的 Windows OCR 组件") from error
    preferred = [language] if language else []
    preferred.extend(["zh-Hans-CN", "zh-CN", "en-US"])
    for tag in preferred:
        if not tag:
            continue
        try:
            engine = OcrEngine.try_create_from_language(Language(tag))
        except Exception:
            engine = None
        if engine is not None:
            return engine
    try:
        engine = OcrEngine.try_create_from_user_profile_languages()
    except Exception:
        engine = None
    if engine is None:
        raise OcrUnavailable("没有安装可用的 OCR 语言包，请在 Windows 设置中安装中文语言")
    return engine


def is_available() -> bool:
    try:
        _engine()
        return True
    except OcrUnavailable:
        return False


def _clean_line(text: str) -> str:
    text = text.strip()
    return re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", text)


def _trim_content(image: QImage) -> QImage:
    """去掉扫描页/截图四周的大块空白，提升 Windows OCR 对小字的识别率。"""
    try:
        import numpy as np

        width, height = image.width(), image.height()
        raw = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(height, image.bytesPerLine())
        pixels = raw[:, :width * 4].reshape(height, width, 4)
        mask = np.any(pixels[:, :, :3] < 242, axis=2)
        ys, xs = np.where(mask)
        if len(xs) == 0:
            return image
        pad = max(12, int(width * 0.015))
        left = max(0, int(xs.min()) - pad)
        top = max(0, int(ys.min()) - pad)
        right = min(width, int(xs.max()) + pad + 1)
        bottom = min(height, int(ys.max()) + pad + 1)
        if (right - left) < 40 or (bottom - top) < 20:
            return image
        return image.copy(left, top, right - left, bottom - top)
    except Exception:
        return image


def _line_boxes(lines):
    boxes: list[tuple[float, float, float, float, str]] = []
    for line in lines:
        text = _clean_line(line.text)
        words = list(line.words)
        if not text or not words:
            continue
        rects = [word.bounding_rect for word in words]
        top = min(float(rect.y) for rect in rects)
        bottom = max(float(rect.y + rect.height) for rect in rects)
        left = min(float(rect.x) for rect in rects)
        right = max(float(rect.x + rect.width) for rect in rects)
        boxes.append((top, left, bottom, right, text))
    return boxes


def _plain_layout(boxes) -> str:
    if not boxes:
        return ""
    heights = [max(1.0, box[2] - box[0]) for box in boxes]
    typical = sum(heights) / len(heights)
    parts: list[str] = []
    previous_bottom: float | None = None
    for top, _left, bottom, _right, text in boxes:
        if previous_bottom is not None and (top - previous_bottom) > typical * 0.9:
            parts.append("")
        parts.append(text)
        previous_bottom = bottom
    return "\n".join(parts).strip()


def _columns_layout(boxes) -> str | None:
    if len(boxes) < 4:
        return None
    heights = [max(1.0, box[2] - box[0]) for box in boxes]
    typical = sum(heights) / len(heights)
    ordered = sorted(boxes, key=lambda box: box[1])
    merged: list[list[float]] = []
    for _top, left, _bottom, right, _text in ordered:
        if not merged or left > merged[-1][1]:
            merged.append([left, right])
        else:
            merged[-1][1] = max(merged[-1][1], right)
    gaps = [
        (merged[index][1], merged[index + 1][0])
        for index in range(len(merged) - 1)
        if merged[index + 1][0] - merged[index][1] > typical * 1.5
    ]
    if not gaps:
        return None
    gutter_start, gutter_end = max(gaps, key=lambda pair: pair[1] - pair[0])
    split = (gutter_start + gutter_end) / 2
    left_boxes = [box for box in boxes if box[3] <= split]
    right_boxes = [box for box in boxes if box[1] >= split]
    if len(left_boxes) < 2 or len(right_boxes) < 2:
        return None
    left_boxes.sort(key=lambda box: box[0])
    right_boxes.sort(key=lambda box: box[0])
    left_text = "\n".join(box[4] for box in left_boxes)
    right_text = "\n".join(box[4] for box in right_boxes)
    return left_text + "\n\n" + right_text


def _table_layout(lines) -> str | None:
    rows: list[list[str]] = []
    heights: list[float] = []
    for line in lines:
        words = sorted(line.words, key=lambda word: float(word.bounding_rect.x))
        if not words:
            continue
        heights.extend(max(1.0, float(word.bounding_rect.height)) for word in words)
    if not heights:
        return None
    typical = sum(heights) / len(heights)
    for line in lines:
        words = sorted(line.words, key=lambda word: float(word.bounding_rect.x))
        if not words:
            continue
        cells: list[list[str]] = []
        last_right = None
        for word in words:
            rect = word.bounding_rect
            text = _clean_line(word.text)
            if not text:
                continue
            gap = float(rect.x) - float(last_right) if last_right is not None else 0.0
            if not cells or gap > typical * 0.9:
                cells.append([text])
            else:
                cells[-1].append(text)
            last_right = float(rect.x + rect.width)
        if cells:
            rows.append([" ".join(cell) for cell in cells])
    if len(rows) < 2 or max(len(row) for row in rows) < 2:
        return None
    width = max(len(row) for row in rows)
    normalized = [row + [""] * (width - len(row)) for row in rows]
    def escape(cell: str) -> str:
        return cell.replace("|", "\\|")
    header = "| " + " | ".join(escape(cell) for cell in normalized[0]) + " |"
    separator = "| " + " | ".join(["---"] * width) + " |"
    body = ["| " + " | ".join(escape(cell) for cell in row) + " |" for row in normalized[1:]]
    return "\n".join([header, separator, *body])


def _layout_lines(lines, layout: str = "paragraph") -> str:
    lines = list(lines)
    boxes = _line_boxes(lines)
    if not boxes:
        return ""
    if layout == "lines":
        return "\n".join(box[4] for box in boxes).strip()
    if layout == "columns":
        return _columns_layout(boxes) or _plain_layout(boxes)
    if layout == "table":
        return _table_layout(lines) or _plain_layout(boxes)
    return _plain_layout(boxes)


async def _recognize(
    qimage: QImage,
    language: str | None = None,
    layout: str = "paragraph",
) -> str:
    from winrt.windows.graphics.imaging import BitmapDecoder
    from winrt.windows.storage.streams import DataWriter, InMemoryRandomAccessStream

    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    qimage.save(buffer, "PNG")
    data = bytes(buffer.data())
    buffer.close()
    stream = InMemoryRandomAccessStream()
    writer = DataWriter(stream.get_output_stream_at(0))
    writer.write_bytes(data)
    await writer.store_async()
    await writer.flush_async()
    stream.seek(0)
    decoder = await BitmapDecoder.create_async(stream)
    bitmap = await decoder.get_software_bitmap_async()
    result = await _engine(language).recognize_async(bitmap)
    return _layout_lines(result.lines, layout)


def recognize_qimage(
    image: QImage,
    language: str | None = None,
    rotation: int = 0,
    layout: str = "paragraph",
) -> str:
    if image.isNull():
        raise ValueError("图片为空")
    prepared = image.convertToFormat(QImage.Format_ARGB32)
    if prepared.hasAlphaChannel():
        flattened = QImage(prepared.size(), QImage.Format_RGB32)
        flattened.fill(QColor("white"))
        painter = QPainter(flattened)
        painter.drawImage(0, 0, prepared)
        painter.end()
        prepared = flattened
    else:
        prepared = prepared.convertToFormat(QImage.Format_RGB32)
    rotation = int(rotation) % 360
    if rotation in (90, 180, 270):
        prepared = prepared.transformed(QTransform().rotate(rotation), Qt.SmoothTransformation)
    prepared = _trim_content(prepared)
    longest = max(prepared.width(), prepared.height())
    if longest > 9000:
        prepared = prepared.scaled(9000, 9000, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    elif longest < 1600:
        scale = min(3.0, 1600.0 / max(1, longest))
        prepared = prepared.scaled(
            int(prepared.width() * scale),
            int(prepared.height() * scale),
            Qt.KeepAspectRatio,
            Qt.SmoothTransformation,
        )
    loop = asyncio.new_event_loop()
    try:
        return loop.run_until_complete(_recognize(prepared, language, layout))
    finally:
        loop.close()


def recognize_image_file(
    path: Path | str,
    language: str | None = None,
    rotation: int = 0,
    layout: str = "paragraph",
) -> str:
    image = QImage(str(path))
    if image.isNull():
        raise ValueError("无法读取图片")
    return recognize_qimage(image, language, rotation, layout)


def recognize_pdf(
    path: Path | str,
    progress=None,
    language: str | None = None,
    rotation: int = 0,
    layout: str = "paragraph",
) -> list[tuple[int, QImage, str]]:
    from PySide6.QtPdf import QPdfDocument

    pdf = QPdfDocument()
    pdf.load(str(path))
    count = pdf.pageCount()
    if count <= 0:
        raise ValueError("无法读取 PDF 页面")
    pages: list[tuple[int, QImage, str]] = []
    for index in range(count):
        if progress is not None and not progress(index, count):
            break
        size = pdf.pagePointSize(index)
        width = 1600
        height = max(1, int(width * size.height() / max(1.0, size.width())))
        image = pdf.render(index, QSize(width, height))
        if image.isNull():
            continue
        text = recognize_qimage(image, language, rotation, layout)
        pages.append((index + 1, image, text))
    return pages


def text_to_page_html(text: str, layout: str = "paragraph") -> str:
    if layout == "table":
        try:
            import markdown as markdown_lib

            return markdown_lib.markdown(text, extensions=["tables"], output_format="html5")
        except Exception:
            pass
    from .utils import text_to_html

    return text_to_html(text)
