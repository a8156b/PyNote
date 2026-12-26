"""Windows 内置 OCR：识别图片和 PDF 渲染页中的文字。"""
from __future__ import annotations

import asyncio
import re
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QSize, Qt
from PySide6.QtGui import QColor, QImage, QPainter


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


def _layout_lines(lines) -> str:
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


async def _recognize(qimage: QImage, language: str | None = None) -> str:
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
    return _layout_lines(result.lines)


def recognize_qimage(image: QImage, language: str | None = None) -> str:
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
        return loop.run_until_complete(_recognize(prepared, language))
    finally:
        loop.close()


def recognize_image_file(path: Path | str, language: str | None = None) -> str:
    image = QImage(str(path))
    if image.isNull():
        raise ValueError("无法读取图片")
    return recognize_qimage(image, language)


def recognize_pdf(path: Path | str, progress=None, language: str | None = None) -> list[tuple[int, QImage, str]]:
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
        text = recognize_qimage(image, language)
        pages.append((index + 1, image, text))
    return pages
