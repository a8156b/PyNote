"""HTML / Markdown / PDF 导入辅助。"""
from __future__ import annotations

import base64
import html
import mimetypes
import re
import urllib.parse
import urllib.request
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QSize
from PySide6.QtGui import QImage

from . import asset_codec
from .config import ASSET_DIR
from .utils import html_to_text, text_to_html

MAX_IMAGE_BYTES = 24 * 1024 * 1024


@dataclass
class ImportedDocument:
    title: str
    html: str
    text: str
    objects: list[dict] = field(default_factory=list)
    canvas_width: int = 600
    warnings: list[str] = field(default_factory=list)


def _read_text(path: Path) -> str:
    data = path.read_bytes()
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _suffix_for(source: str, data: bytes, content_type: str = "") -> str:
    suffix = Path(urllib.parse.urlparse(source).path).suffix.lower()
    if suffix in {".png", ".jpg", ".jpeg", ".gif", ".bmp", ".webp", ".svg", ".ico"}:
        return ".jpg" if suffix == ".jpeg" else suffix
    if content_type:
        guess = mimetypes.guess_extension(content_type.split(";")[0].strip().lower())
        if guess:
            return guess
    image = QImage.fromData(data)
    return ".png" if not image.isNull() else ".bin"


def _save_image(data: bytes, suffix: str) -> str | None:
    if not data:
        return None
    suffix = suffix if suffix.startswith(".") else "." + suffix
    name = f"{uuid.uuid4().hex}{suffix}"
    try:
        asset_codec.write_bytes(ASSET_DIR / name, data)
    except OSError:
        return None
    if QImage.fromData(data).isNull() and suffix != ".svg":
        try:
            (ASSET_DIR / name).unlink(missing_ok=True)
        except OSError:
            pass
        return None
    return name


def _load_image_source(source: str, base_dir: Path) -> tuple[bytes, str, str] | None:
    source = html.unescape(source.strip())
    if not source:
        return None
    if source.startswith("data:"):
        try:
            header, payload = source.split(",", 1)
            mime = header[5:].split(";", 1)[0]
            if ";base64" in header:
                data = base64.b64decode(payload)
            else:
                data = urllib.parse.unquote_to_bytes(payload)
        except Exception:
            return None
        return data, _suffix_for("", data, mime), mime
    parsed = urllib.parse.urlparse(source)
    if parsed.scheme in ("http", "https"):
        try:
            request = urllib.request.Request(
                source, headers={"User-Agent": "PyNote/1.7 (+local notes)"}
            )
            with urllib.request.urlopen(request, timeout=12) as response:
                content_type = response.headers.get("Content-Type", "")
                data = response.read(MAX_IMAGE_BYTES + 1)
            if len(data) > MAX_IMAGE_BYTES:
                return None
            return data, _suffix_for(source, data, content_type), content_type
        except Exception:
            return None
    if parsed.scheme == "file":
        path = Path(urllib.parse.unquote(parsed.path))
    elif parsed.scheme and len(parsed.scheme) > 1:
        return None
    else:
        path = Path(urllib.parse.unquote(source))
        if not path.is_absolute():
            path = base_dir / path
    try:
        data = path.read_bytes()
    except OSError:
        return None
    return data, _suffix_for(str(path), data), ""


def _localize_html_images(content: str, base_dir: Path) -> str:
    pattern = re.compile(
        r'(<img\b[^>]*?\bsrc\s*=\s*)(["\'])(.*?)\2',
        re.IGNORECASE | re.DOTALL,
    )

    def replace(match: re.Match) -> str:
        source = match.group(3).strip()
        if source.startswith("asset:"):
            return match.group(0)
        loaded = _load_image_source(source, base_dir)
        if loaded is None:
            return match.group(0)
        data, suffix, _mime = loaded
        name = _save_image(data, suffix)
        if not name:
            return match.group(0)
        return f'{match.group(1)}"asset:{name}"'

    return pattern.sub(replace, content)


def _localize_markdown_images(content: str, base_dir: Path) -> str:
    pattern = re.compile(r'(!\[[^\]]*\]\()([^)\s]+)(\s+"[^"]*")?\)')

    def replace(match: re.Match) -> str:
        source = match.group(2).strip("<>")
        if source.startswith("asset:"):
            return match.group(0)
        loaded = _load_image_source(source, base_dir)
        if loaded is None:
            return match.group(0)
        data, suffix, _mime = loaded
        name = _save_image(data, suffix)
        if not name:
            return match.group(0)
        return f'{match.group(1)}asset:{name}{match.group(3) or ""})'

    return pattern.sub(replace, content)


def import_html(path: Path) -> ImportedDocument:
    content = _read_text(path)
    title_match = re.search(r"<title[^>]*>(.*?)</title>", content, re.I | re.S)
    title = html_to_text(title_match.group(1)).strip() if title_match else ""
    title = title or path.stem
    content = _localize_html_images(content, path.parent)
    content = re.sub(r"<script\b.*?</script>", "", content, flags=re.I | re.S)
    content = re.sub(r"<style\b.*?</style>", "", content, flags=re.I | re.S)
    return ImportedDocument(title=title, html=content, text=html_to_text(content))


def import_markdown(path: Path) -> ImportedDocument:
    content = _read_text(path)
    title = path.stem
    lines = content.splitlines()
    for index, line in enumerate(lines):
        if not line.strip():
            continue
        heading = re.match(r"^\s*#\s+(.+?)\s*#*\s*$", line)
        if heading:
            title = heading.group(1).strip()
            lines.pop(index)
            content = "\n".join(lines)
        break
    content = _localize_markdown_images(content, path.parent)
    try:
        import markdown as markdown_lib

        html_body = markdown_lib.markdown(
            content,
            extensions=["tables", "fenced_code", "sane_lists", "nl2br"],
            output_format="html5",
        )
    except ImportError:
        html_body = text_to_html(content)
    html_body = re.sub(r"(<li[^>]*>)\[\s\]\s*", r"\1☐ ", html_body, flags=re.I)
    html_body = re.sub(r"(<li[^>]*>)\[[xX]\]\s*", r"\1☑ ", html_body)
    html_body = re.sub(
        r"<pre><code([^>]*)>",
        r'<pre style="font-family:Consolas;"><code\1>',
        html_body,
    )
    return ImportedDocument(title=title, html=html_body, text=html_to_text(html_body))


def import_pdf(path: Path) -> ImportedDocument:
    source = path.read_bytes()
    asset = f"{uuid.uuid4().hex}.pdf"
    asset_codec.write_bytes(ASSET_DIR / asset, source)
    title = path.stem
    objects: list[dict] = []
    preview_height = 0.0
    try:
        from PySide6.QtPdf import QPdfDocument

        pdf = QPdfDocument()
        pdf.load(str(path))
        if pdf.pageCount() > 0:
            size = pdf.pagePointSize(0)
            width = 520.0
            height = width * (size.height() / max(1.0, size.width()))
            rendered = pdf.render(0, QSize(1040, max(1, int(height * 2))))
            if not rendered.isNull():
                preview_name = f"{uuid.uuid4().hex}.png"
                if asset_codec.save_image(preview_name, rendered):
                    objects.append(
                        {
                            "id": uuid.uuid4().hex,
                            "name": preview_name,
                            "x": 20,
                            "y": 20,
                            "w": width,
                            "h": height,
                        }
                    )
                    preview_height = height + 28
    except Exception:
        preview_height = 0
    objects.append(
        {
            "id": uuid.uuid4().hex,
            "type": "file",
            "name": path.name,
            "asset": asset,
            "path": "",
            "size": len(source),
            "ext": "pdf",
            "x": 20,
            "y": max(20.0, preview_height),
            "w": 310,
            "h": 76,
        }
    )
    body = f"<p>PDF 附件：{html.escape(path.name)}</p><p>已生成首页预览；文字识别（OCR）将在后续版本提供。</p>"
    return ImportedDocument(
        title=title,
        html=body,
        text=html_to_text(body),
        objects=objects,
    )


def import_document(path: Path | str) -> ImportedDocument:
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix in (".html", ".htm"):
        return import_html(path)
    if suffix in (".md", ".markdown"):
        return import_markdown(path)
    if suffix == ".docx":
        from .docx_io import import_docx

        return import_docx(path)
    if suffix == ".pdf":
        return import_pdf(path)
    content = _read_text(path)
    return ImportedDocument(title=path.stem, html=text_to_html(content), text=content)
