"""DOCX 导入/导出：标题、段落、列表、表格、图片和基础格式。"""
from __future__ import annotations

import io
import re
import uuid
from pathlib import Path

from PySide6.QtGui import QFont, QTextBlock, QTextCharFormat, QTextCursor, QTextDocument, QTextListFormat

from . import asset_codec
from .config import ASSET_DIR
from .renderer import PageRenderer
from .theme import UI_FONT
from .todo_shapes import parse_todo_line
from .utils import escape_html, full_time, html_to_text


def _first_format(block: QTextBlock) -> QTextCharFormat:
    fmt = block.charFormat()
    if fmt.fontPointSize() <= 0:
        iterator = block.begin()
        if not iterator.atEnd():
            fragment = iterator.fragment()
            if fragment.isValid():
                return fragment.charFormat()
    return fmt


def _asset_bytes(name: str) -> bytes | None:
    try:
        return asset_codec.read_bytes(ASSET_DIR / name)
    except (OSError, ValueError):
        return None


def export_docx(page: dict, path: str | Path) -> None:
    from docx import Document
    from docx.shared import Inches, Pt, RGBColor

    docx = Document()
    title = page.get("title") or "无标题页面"
    docx.core_properties.title = title
    docx.add_heading(title, level=0)
    meta = docx.add_paragraph()
    meta_run = meta.add_run(f"创建于 {full_time(page.get('created_at'))} · 由 PyNote 导出")
    meta_run.italic = True
    meta_run.font.size = Pt(9)
    meta_run.font.color.rgb = RGBColor(0x8A, 0x8A, 0x8A)

    source = QTextDocument()
    font = QFont(UI_FONT)
    font.setPointSizeF(11.0)
    source.setDefaultFont(font)
    source.setHtml(page.get("html") or "")
    skip_until = -1
    seen_tables: set[int] = set()
    block = source.begin()
    while block.isValid():
        if block.position() <= skip_until:
            block = block.next()
            continue
        text = block.text().strip()
        cursor = QTextCursor(block)
        table = cursor.currentTable()
        if table is not None and id(table) not in seen_tables:
            seen_tables.add(id(table))
            skip_until = table.lastPosition()
            docx_table = docx.add_table(rows=table.rows(), cols=table.columns())
            try:
                docx_table.style = "Table Grid"
            except Exception:
                pass
            for row in range(table.rows()):
                for col in range(table.columns()):
                    cell = table.cellAt(row, col)
                    lines = []
                    cell_block = cell.firstCursorPosition().block()
                    while cell_block.isValid() and cell_block.position() <= cell.lastPosition():
                        if cell_block.text().strip():
                            lines.append(cell_block.text().strip())
                        cell_block = cell_block.next()
                    docx_table.cell(row, col).text = "\n".join(lines)
            block = block.next()
            continue
        if not text:
            block = block.next()
            continue

        fmt = _first_format(block)
        families = fmt.fontFamilies() or []
        size = fmt.fontPointSize()
        list_obj = block.textList()
        parsed_todo = parse_todo_line(text)
        if parsed_todo is not None:
            paragraph = docx.add_paragraph()
            paragraph.add_run(text)
        elif list_obj is not None:
            style = (
                "List Number"
                if list_obj.format().style() == QTextListFormat.ListDecimal
                else "List Bullet"
            )
            paragraph = docx.add_paragraph(style=style)
            _add_fragments(paragraph, block, docx)
        elif size >= 18:
            paragraph = docx.add_heading(level=1)
            _add_fragments(paragraph, block, docx, ignore_level=True)
        elif size >= 14.5:
            paragraph = docx.add_heading(level=2)
            _add_fragments(paragraph, block, docx, ignore_level=True)
        elif size >= 12.4 and fmt.fontWeight() >= QFont.Bold:
            paragraph = docx.add_heading(level=3)
            _add_fragments(paragraph, block, docx, ignore_level=True)
        elif block.blockFormat().leftMargin() > 0 and fmt.fontItalic():
            paragraph = docx.add_paragraph()
            paragraph.paragraph_format.left_indent = Inches(0.3)
            _add_fragments(paragraph, block, docx)
        elif any("Consolas" in family for family in families):
            paragraph = docx.add_paragraph()
            run = paragraph.add_run(text)
            run.font.name = "Consolas"
            run.font.size = Pt(9.5)
        else:
            paragraph = docx.add_paragraph()
            _add_fragments(paragraph, block, docx)
        block = block.next()

    from .canvas_data import decode_json, normalize_ink, normalize_objects

    objects, _ = normalize_objects(decode_json(page.get("objects"), {}))
    if objects["items"]:
        docx.add_heading("页面对象", level=2)
        for item in objects["items"]:
            kind = str(item.get("type") or "")
            if kind == "file":
                docx.add_paragraph(f"附件：{item.get('name') or '附件'}")
            elif kind == "text":
                docx.add_paragraph(str(item.get("text") or "文本标注"))
            else:
                data = _asset_bytes(str(item.get("name") or ""))
                if data:
                    try:
                        docx.add_picture(io.BytesIO(data), width=Inches(4.5))
                    except Exception:
                        pass
    ink, _ = normalize_ink(decode_json(page.get("ink"), {}))
    if ink.get("strokes"):
        docx.add_heading("页面预览", level=2)
        renderer = PageRenderer(page)
        image_path = ASSET_DIR / f".docx-preview-{uuid.uuid4().hex}.png"
        if renderer.render_image().save(str(image_path), "PNG"):
            try:
                docx.add_picture(str(image_path), width=Inches(5.8))
            finally:
                image_path.unlink(missing_ok=True)
    docx.save(str(path))


def _add_fragments(paragraph, block: QTextBlock, docx, ignore_level: bool = False) -> None:
    from docx.shared import Inches

    iterator = block.begin()
    while not iterator.atEnd():
        fragment = iterator.fragment()
        iterator += 1
        if not fragment.isValid():
            continue
        fmt = fragment.charFormat()
        if fmt.isImageFormat():
            name = fmt.toImageFormat().name()
            if name.startswith("asset:"):
                data = _asset_bytes(name[6:])
                if data:
                    try:
                        paragraph.add_run().add_picture(io.BytesIO(data), width=Inches(4.0))
                    except Exception:
                        pass
            continue
        text = fragment.text().replace("\ufffc", "")
        if not text:
            continue
        run = paragraph.add_run(text)
        if fmt.fontWeight() >= QFont.Bold:
            run.bold = True
        if fmt.fontItalic():
            run.italic = True
        if fmt.fontUnderline():
            run.underline = True
        if fmt.fontStrikeOut():
            run.font.strike = True
        families = fmt.fontFamilies() or []
        if any("Consolas" in family for family in families):
            run.font.name = "Consolas"
        if fmt.isAnchor() and fmt.anchorHref():
            run.font.underline = True


def _save_docx_image(blob: bytes, suffix: str) -> str | None:
    name = f"{uuid.uuid4().hex}{suffix or '.png'}"
    try:
        asset_codec.write_bytes(ASSET_DIR / name, blob)
    except OSError:
        return None
    return name


def _paragraph_inline(paragraph, document) -> str:
    from docx.oxml.ns import qn

    parts: list[str] = []
    for run in paragraph.runs:
        text = run.text or ""
        plain = escape_html(text).replace("\n", "<br>").replace("\t", "&nbsp;&nbsp;")
        for blip in run._element.xpath(".//a:blip"):
            rid = blip.get(qn("r:embed"))
            if not rid:
                continue
            try:
                part = document.part.related_parts[rid]
                blob = part.blob
            except Exception:
                continue
            suffix = Path(str(getattr(part, "partname", "image.png"))).suffix.lower() or ".png"
            name = _save_docx_image(blob, suffix)
            if name:
                plain += f'<img src="asset:{name}" alt="图片" />'
        if not plain:
            continue
        if getattr(run.font, "name", None) and "Consolas" in str(run.font.name):
            plain = f"<code>{plain}</code>"
        if run.bold:
            plain = f"<b>{plain}</b>"
        if run.italic:
            plain = f"<i>{plain}</i>"
        if run.underline:
            plain = f"<u>{plain}</u>"
        if getattr(run.font, "strike", False):
            plain = f"<s>{plain}</s>"
        parts.append(plain)
    return "".join(parts)


def import_docx(path: Path | str) -> "ImportedDocument":
    from docx import Document
    from docx.oxml.ns import qn
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    from .document_import import ImportedDocument

    path = Path(path)
    document = Document(str(path))
    title = str(document.core_properties.title or "").strip() or path.stem
    chunks: list[str] = []
    current_list = ""
    for child in document.element.body.iterchildren():
        if child.tag == qn("w:p"):
            paragraph = Paragraph(child, document)
            style = (paragraph.style.name if paragraph.style is not None else "") or ""
            lower_style = style.lower()
            if lower_style in ("title", "标题"):
                title = paragraph.text.strip() or title
                continue
            heading = re.match(r"(?:heading|标题)\s*(\d+)", lower_style)
            list_kind = ""
            if "list bullet" in lower_style or "列表项目符号" in style:
                list_kind = "ul"
            elif "list number" in lower_style or "列表编号" in style:
                list_kind = "ol"
            if current_list and list_kind != current_list:
                chunks.append(f"</{current_list}>")
                current_list = ""
            inline = _paragraph_inline(paragraph, document)
            if not inline.strip():
                continue
            if list_kind:
                if current_list != list_kind:
                    chunks.append(f"<{list_kind}>")
                    current_list = list_kind
                chunks.append(f"<li>{inline}</li>")
            elif heading:
                level = max(1, min(6, int(heading.group(1))))
                chunks.append(f"<h{level}>{inline}</h{level}>")
            elif "quote" in lower_style or "引用" in style:
                chunks.append(f"<blockquote>{inline}</blockquote>")
            elif "code" in lower_style or "代码" in style:
                plain = escape_html(paragraph.text).replace("\n", "<br>")
                chunks.append(f'<pre style="font-family:Consolas;">{plain}</pre>')
            else:
                chunks.append(f"<p>{inline}</p>")
        elif child.tag == qn("w:tbl"):
            if current_list:
                chunks.append(f"</{current_list}>")
                current_list = ""
            table = Table(child, document)
            rows: list[str] = []
            for row in table.rows:
                cells = [
                    "<br>".join(escape_html(part.text) for part in cell.paragraphs)
                    for cell in row.cells
                ]
                rows.append("<tr>" + "".join(f"<td>{cell}</td>" for cell in cells) + "</tr>")
            chunks.append('<table border="1" cellspacing="0" cellpadding="4">' + "".join(rows) + "</table>")
    if current_list:
        chunks.append(f"</{current_list}>")
    html_body = "".join(chunks)
    return ImportedDocument(title=title, html=html_body, text=html_to_text(html_body))
