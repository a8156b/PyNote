"""模板预览：纯 HTML 直接预览，带画布的模板渲染整页缩略图。"""
from __future__ import annotations

import base64

from PySide6.QtCore import QBuffer, QIODevice

from .renderer import PageRenderer
from .utils import escape_html


def template_preview_html(template: dict) -> str:
    category = escape_html(str(template.get("category") or "未分类"))
    description = escape_html(str(template.get("description") or ""))
    header = (
        f"<p style='color:#8c857d;font-size:12px;'>{category} · {description}</p>"
    )
    html = str(template.get("html") or "")
    ink = str(template.get("ink") or "{}")
    objects = str(template.get("objects") or "{}")
    has_canvas = ink not in ("", "{}") or objects not in ("", "{}")
    if not has_canvas:
        return header + html
    page = {
        "title": str(template.get("title") or template.get("name") or "模板预览"),
        "html": html,
        "text": "",
        "ink": ink,
        "objects": objects,
        "created_at": "",
    }
    image = PageRenderer(page).render_image(scale=1)
    if image.isNull():
        return header + html
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    image.save(buffer, "PNG")
    data = base64.b64encode(bytes(buffer.data())).decode("ascii")
    buffer.close()
    return header + f'<p><img src="data:image/png;base64,{data}" style="max-width:100%;" /></p>'
