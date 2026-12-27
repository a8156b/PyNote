"""导出：HTML / Markdown / PDF。"""
from __future__ import annotations

import base64
import math
import re
import urllib.parse
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice, QMarginsF, QRectF, QSizeF
from PySide6.QtGui import (
    QFont,
    QImage,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QTextBlock,
    QTextCharFormat,
    QTextCursor,
    QTextDocument,
    QTextListFormat,
)
from PySide6.QtWidgets import QWidget

from . import asset_codec
from .renderer import PageRenderer, page_body_html, render_page_image
from .theme import MONO_FONT, UI_FONT
from .todo_shapes import parse_todo_line
from .utils import escape_html, full_time, safe_filename

_IMG_SRC_RE = re.compile(r'src="asset:([^"]+)"')


def _asset_data_uri(name: str) -> str | None:
    try:
        data = asset_codec.read_bytes(asset_codec.ASSET_DIR / name)
    except (OSError, ValueError):
        return None
    return f"data:image/png;base64,{base64.b64encode(data).decode('ascii')}"


def _image_data_uri(image: QImage) -> str:
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    data = base64.b64encode(bytes(buffer.data())).decode("ascii")
    buffer.close()
    return f"data:image/png;base64,{data}"


def embedded_html(page: dict) -> str:
    """把 asset: 图片替换成 base64，得到可单独分享的 HTML。"""
    html = page.get("html") or ""

    def replace(match: re.Match) -> str:
        uri = _asset_data_uri(match.group(1))
        return f'src="{uri}"' if uri else match.group(0)

    return _IMG_SRC_RE.sub(replace, html)


def export_html(page: dict, path: str | Path) -> None:
    title = page.get("title") or "无标题页面"
    renderer = PageRenderer(page)
    if renderer.has_canvas:
        image = renderer.render_image()
        document = f'''<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape_html(title)}</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ margin: 0; background: #f5f3f0; }}
  .page {{ max-width: {max(480, image.width() // 2 + 32)}px; margin: 32px auto 64px;
           background: #fff; box-shadow: 0 2px 18px rgba(0,0,0,.07); }}
  img {{ display: block; width: 100%; height: auto; }}
</style>
</head>
<body>
<div class="page"><img src="{_image_data_uri(image)}" alt="{escape_html(title)}"></div>
</body>
</html>
'''
        Path(path).write_text(document, encoding="utf-8")
        return
    html = embedded_html(page)
    body = page_body_html({"html": html})
    document = f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{escape_html(title)}</title>
<style>
  :root {{ color-scheme: light; }}
  body {{ margin: 0; background: #f5f3f0; color: #252321;
         font-family: "Microsoft YaHei UI", "PingFang SC", "Segoe UI", sans-serif;
         font-size: 15px; line-height: 1.7; }}
  .page {{ max-width: 860px; margin: 36px auto 64px; background: #fff;
           padding: 46px 56px 60px; border-radius: 8px;
           box-shadow: 0 2px 18px rgba(0,0,0,.07); }}
  h1 {{ font-size: 28px; margin: 0 0 6px; }}
  .meta {{ color: #9a938b; font-size: 12px; margin-bottom: 26px; }}
  hr {{ border: 0; border-top: 1px solid #e5e0da; margin: 18px 0; }}
  img {{ max-width: 100%; border-radius: 4px; }}
  blockquote {{ margin: 12px 0; padding: 2px 0 2px 14px; border-left: 3px solid #ddc6ef;
                color: #6f6860; }}
  table {{ border-collapse: collapse; }}
  td, th {{ border: 1px solid #ddd7d0; padding: 6px 10px; }}
  pre, code {{ font-family: Consolas, "Cascadia Mono", monospace; background: #f4f2ef;
              border-radius: 4px; }}
  pre {{ padding: 10px 12px; overflow: auto; }}
</style>
</head>
<body>
<div class="page">
<h1>{escape_html(title)}</h1>
<p class="meta">创建于 {full_time(page.get('created_at'))} · 由 PyNote 导出</p>
{body}
</div>
</body>
</html>
"""
    Path(path).write_text(document, encoding="utf-8")


# ----------------------------------------------------------------- Markdown
def _first_format(block: QTextBlock) -> QTextCharFormat:
    fmt = block.charFormat()
    if fmt.fontPointSize() <= 0:
        iterator = block.begin()
        if not iterator.atEnd():
            fragment = iterator.fragment()
            if fragment.isValid():
                return fragment.charFormat()
    return fmt


def _inline_markdown(block: QTextBlock, image_uri=None) -> str:
    parts: list[str] = []
    iterator = block.begin()
    while not iterator.atEnd():
        fragment = iterator.fragment()
        iterator += 1
        if fragment.isValid():
            fmt = fragment.charFormat()
            text = fragment.text()
            if fmt.isImageFormat():
                image_fmt = fmt.toImageFormat()
                name = image_fmt.name()
                if name.startswith("asset:"):
                    uri = image_uri(name[6:]) if image_uri else _asset_data_uri(name[6:])
                    if uri:
                        parts.append(f"![图片]({uri})")
                continue
            if not text:
                continue
            text = text.replace("\u2029", " ").replace("\ufffc", "")
            if fmt.isAnchor() and fmt.anchorHref():
                text = f"[{text}]({fmt.anchorHref()})"
            if fmt.fontStrikeOut():
                text = f"~~{text}~~"
            if fmt.fontItalic():
                text = f"*{text}*"
            if fmt.fontWeight() >= QFont.Bold:
                text = f"**{text}**"
            families = fmt.fontFamilies() or []
            if families and "Consolas" in families[0]:
                text = f"`{text}`"
            parts.append(text)
    return "".join(parts)


def _table_markdown(table) -> str:
    rows: list[str] = []
    for row in range(table.rows()):
        cells: list[str] = []
        for col in range(table.columns()):
            cell = table.cellAt(row, col)
            block = cell.firstCursorPosition().block()
            lines: list[str] = []
            while block.isValid() and block.position() <= cell.lastPosition():
                if block.text().strip():
                    lines.append(block.text().strip().replace("|", "\\|"))
                block = block.next()
            cells.append("<br>".join(lines) or " ")
        rows.append("| " + " | ".join(cells) + " |")
    if not rows:
        return ""
    separator = "| " + " | ".join(["---"] * table.columns()) + " |"
    rows.insert(1, separator)
    return "\n".join(rows)


def html_to_markdown(html: str, image_uri=None) -> str:
    doc = QTextDocument()
    font = QFont(UI_FONT)
    font.setPointSizeF(11.0)
    doc.setDefaultFont(font)
    doc.setHtml(html)
    chunks: list[str] = []
    code_lines: list[str] = []
    skip_until = -1
    seen_tables: set[int] = set()
    previous_was_list = False

    def flush_code() -> None:
        if code_lines:
            chunks.append("```\n" + "\n".join(code_lines) + "\n```")
            code_lines.clear()

    block = doc.begin()
    while block.isValid():
        if block.position() <= skip_until:
            block = block.next()
            continue
        text = block.text().strip()
        fmt = _first_format(block)
        cursor = QTextCursor(block)
        table = cursor.currentTable()
        if table is not None and id(table) not in seen_tables:
            flush_code()
            md = _table_markdown(table)
            if md:
                chunks.append(md)
            seen_tables.add(id(table))
            skip_until = table.lastPosition()
            previous_was_list = False
            block = block.next()
            continue

        families = fmt.fontFamilies() or []
        family = families[0] if families else ""
        is_code = MONO_FONT in family or "Consolas" in family
        if is_code:
            code_lines.append(block.text())
            block = block.next()
            continue
        flush_code()

        if not text:
            previous_was_list = False
            block = block.next()
            continue

        list_obj = block.textList()
        size = fmt.fontPointSize()
        parsed_todo = parse_todo_line(text)
        if list_obj is not None and text:
            item = _inline_markdown(block, image_uri).strip()
            if parsed_todo is not None:
                shape, checked, rest = parsed_todo
                marker = shape.checked if checked else shape.empty
                if item.startswith(marker):
                    item = item[len(marker):].lstrip()
                else:
                    item = rest.strip()
                prefix = "- [x] " if checked else "- [ ] "
            elif list_obj.format().style() == QTextListFormat.ListDecimal:
                prefix = f"{list_obj.itemNumber(block) + 1}. "
            else:
                prefix = "- "
            indent = "  " * max(0, list_obj.format().indent() - 1)
            chunks.append(f"{indent}{prefix}{item}".rstrip())
            previous_was_list = True
            block = block.next()
            continue

        if parsed_todo is not None:
            shape, checked, rest = parsed_todo
            content = _inline_markdown(block, image_uri).strip()
            marker = shape.checked if checked else shape.empty
            if content.startswith(marker):
                content = content[len(marker):].lstrip()
            else:
                content = rest.strip()
            mark = "x" if checked else " "
            chunks.append(f"- [{mark}] {content}".rstrip())
            previous_was_list = True
            block = block.next()
            continue

        if size >= 18:
            chunks.append(f"# {text}")
        elif size >= 14.5:
            chunks.append(f"## {text}")
        elif size >= 12.4 and fmt.fontWeight() >= QFont.Bold:
            chunks.append(f"### {text}")
        elif block.blockFormat().leftMargin() > 0 and fmt.fontItalic():
            quote = "\n".join("> " + line for line in _inline_markdown(block, image_uri).splitlines())
            chunks.append(quote)
        else:
            chunks.append(_inline_markdown(block, image_uri) or text)
        previous_was_list = False
        block = block.next()
    flush_code()
    return "\n\n".join(chunk for chunk in chunks if chunk.strip())


def export_markdown(page: dict, path: str | Path, resource_mode: bool = False) -> None:
    title = page.get("title") or "无标题页面"
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    assets_dir = target.parent / f"{safe_filename(target.stem) or 'page'}_assets"
    copied: set[str] = set()

    def asset_uri(name: str) -> str | None:
        if not resource_mode:
            return _asset_data_uri(name)
        safe_name = Path(name).name
        if not safe_name:
            return None
        if safe_name not in copied:
            try:
                data = asset_codec.read_bytes(asset_codec.ASSET_DIR / safe_name)
            except (OSError, ValueError):
                return None
            assets_dir.mkdir(parents=True, exist_ok=True)
            (assets_dir / safe_name).write_bytes(data)
            copied.add(safe_name)
        return urllib.parse.quote(f"{assets_dir.name}/{safe_name}", safe="/")

    body = html_to_markdown(page.get("html") or "", image_uri=asset_uri if resource_mode else None)
    if body.lstrip().startswith(f"# {title}"):
        content = body
    else:
        content = f"# {title}\n\n{body}"
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    content += f"\n\n---\n\n*创建于 {full_time(page.get('created_at'))} · 由 PyNote 导出 · {stamp}*\n"
    if PageRenderer(page).has_canvas:
        if resource_mode:
            image = render_page_image(page)
            if not image.isNull():
                assets_dir.mkdir(parents=True, exist_ok=True)
                preview_name = "page-preview.png"
                image.save(str(assets_dir / preview_name), "PNG")
                copied.add(preview_name)
                uri = urllib.parse.quote(f"{assets_dir.name}/{preview_name}", safe="/")
            else:
                uri = ""
        else:
            uri = _image_data_uri(render_page_image(page))
        content += (
            "\n\n## 页面预览\n\n"
            "![包含绘图层和浮动图片的页面](" + uri + ")\n\n"
            "*此页含手绘或浮动图片，附整页预览图。*\n"
        )
        if resource_mode:
            for item in PageRenderer(page)._items:
                if str(item.get("type") or "") == "file":
                    asset_uri(str(item.get("asset") or ""))
                elif str(item.get("type") or "") != "text":
                    asset_uri(str(item.get("name") or ""))
    target.write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------- PDF
def _export_canvas_pdf(page: dict, path: str | Path) -> None:
    renderer = PageRenderer(page)
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Millimeter)
    writer.setResolution(110)
    writer.setTitle(page.get("title") or "PyNote 页面")
    page_rect = writer.pageLayout().paintRectPixels(writer.resolution())
    device_scale = writer.resolution() / 96.0
    unit_width = page_rect.width() / device_scale
    unit_height = page_rect.height() / device_scale

    doc = renderer.text_document(document_margin=0, export_header=True)
    doc.setPageSize(QSizeF(unit_width, unit_height))
    doc.documentLayout().documentSize()
    header_height = renderer.header_height()
    overlay_content_height = max(
        1.0,
        renderer._ink_height,
        max(
            (float(item.get("y", 0)) + float(item.get("h", 0)) for item in renderer._items),
            default=1.0,
        ),
    )
    overlay_total_height = header_height + overlay_content_height
    page_count = max(
        doc.pageCount(),
        int(math.ceil(overlay_total_height / max(1.0, unit_height))),
        1,
    )
    overlay = renderer.render_overlay(top_offset=header_height, height=overlay_content_height, scale=2)

    painter = QPainter(writer)
    for index in range(page_count):
        if index:
            writer.newPage()
        painter.save()
        painter.translate(page_rect.x(), page_rect.y())
        painter.scale(device_scale, device_scale)
        painter.setClipRect(QRectF(0, 0, unit_width, unit_height))
        painter.translate(0, -index * unit_height)
        doc.drawContents(painter, QRectF(0, index * unit_height, unit_width, unit_height))
        painter.restore()

        overlay_top = index * unit_height
        source_top = overlay_top * 2.0
        if source_top < overlay.height():
            source_height = min(unit_height * 2.0, overlay.height() - source_top)
            if source_height > 0:
                painter.save()
                painter.translate(page_rect.x(), page_rect.y())
                painter.scale(device_scale, device_scale)
                painter.setClipRect(QRectF(0, 0, unit_width, unit_height))
                painter.drawImage(
                    QRectF(0, 0, unit_width, source_height / 2.0),
                    overlay,
                    QRectF(0, source_top, overlay.width(), source_height),
                )
                painter.restore()
    painter.end()


def export_pdf(page: dict, path: str | Path) -> None:
    renderer = PageRenderer(page)
    if renderer.has_canvas:
        _export_canvas_pdf(page, path)
        return
    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.A4))
    writer.setPageMargins(QMarginsF(17, 17, 17, 17), QPageLayout.Millimeter)
    writer.setResolution(110)
    writer.setTitle(page.get("title") or "PyNote 页面")

    doc = renderer.text_document(document_margin=10, export_header=True)
    doc.print_(writer)


def export_page(page: dict, path: str | Path, resource_mode: bool = False) -> str:
    suffix = Path(path).suffix.lower()
    if suffix in (".htm", ".html"):
        export_html(page, path)
        return "HTML"
    if suffix in (".md", ".markdown"):
        export_markdown(page, path, resource_mode=resource_mode)
        return "Markdown"
    if suffix == ".pdf":
        export_pdf(page, path)
        return "PDF"
    if suffix == ".docx":
        from .docx_io import export_docx

        export_docx(page, path)
        return "DOCX"
    export_html(page, path)
    return "HTML"
