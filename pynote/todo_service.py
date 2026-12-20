"""跨页面待办：收集和写回完成状态。"""
from __future__ import annotations

from PySide6.QtGui import QTextCursor, QTextDocument

from .todo_shapes import parse_todo_line, toggle_marker


def _iter_lines(document: QTextDocument):
    """按视觉行遍历文档，同时处理段落和段内换行（<br> / U+2028）。"""
    line_index = 0
    block = document.begin()
    while block.isValid():
        text = block.text()
        offset = 0
        for part in text.split("\u2028"):
            yield line_index, block, block.position() + offset, part
            line_index += 1
            offset += len(part) + 1
        block = block.next()


def _match_todo(document: QTextDocument, line_index: int, content: str):
    expected = (content or "").strip()
    fallback = None
    for index, block, position, line in _iter_lines(document):
        stripped = line.lstrip(" \t\u00a0")
        parsed = parse_todo_line(stripped)
        if parsed is None or parsed[1]:
            continue
        if expected and parsed[2].strip() != expected:
            continue
        marker_position = position + (len(line) - len(stripped))
        candidate = (block, marker_position, parsed)
        if index == line_index:
            return candidate
        if fallback is None:
            fallback = candidate
    return fallback


def toggle_todo_in_page(
    page: dict,
    line_index: int,
    content: str,
) -> tuple[str, str] | None:
    """把指定行未完成待办切换为完成，返回新的 ``(html, text)``。

    先按行号定位；如果页面期间被编辑过导致行号变化，再按待办内容寻找。
    """
    document = QTextDocument()
    document.setHtml(page.get("html") or "")
    match = _match_todo(document, max(0, int(line_index)), content)
    if match is None:
        return None
    _block, marker_position, _parsed = match
    marker = document.characterAt(marker_position) or _parsed[0].empty
    new_marker = toggle_marker(marker)
    if new_marker == marker:
        return None
    cursor = QTextCursor(document)
    cursor.setPosition(marker_position)
    cursor.setPosition(marker_position + 1, QTextCursor.KeepAnchor)
    cursor.insertText(new_marker)
    return document.toHtml(), document.toPlainText()


def find_todo_position(document: QTextDocument, line_index: int, content: str) -> int | None:
    match = _match_todo(document, max(0, int(line_index)), content)
    return match[1] if match is not None else None
