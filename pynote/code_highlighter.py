"""代码块的基础语法高亮（不依赖第三方库）。"""
from __future__ import annotations

import re

from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat, QTextFormat

from .theme import Theme

KEYWORDS = {
    "def", "class", "return", "if", "elif", "else", "for", "while", "in",
    "import", "from", "as", "try", "except", "finally", "with", "lambda",
    "yield", "True", "False", "None", "and", "or", "not", "pass", "break",
    "continue", "function", "const", "let", "var", "async", "await", "public",
    "private", "static", "new", "this",
}


class CodeHighlighter(QSyntaxHighlighter):
    def __init__(self, document, theme: Theme) -> None:
        super().__init__(document)
        self.theme = theme
        self._formats: list[tuple[re.Pattern, QTextCharFormat]] = []
        self._build_formats()

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self._build_formats()
        self.rehighlight()

    def _build_formats(self) -> None:
        self._formats = []

        def fmt(color: str, bold: bool = False, italic: bool = False) -> QTextCharFormat:
            value = QTextCharFormat()
            value.setForeground(QColor(color))
            if bold:
                value.setFontWeight(QFont.Bold)
            if italic:
                value.setFontItalic(True)
            return value

        keyword = fmt(self.theme.c["accent"], bold=True)
        self._formats.append(
            (re.compile(r"\b(" + "|".join(sorted(KEYWORDS, key=len, reverse=True)) + r")\b"), keyword)
        )
        self._formats.append((re.compile(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\''), fmt("#0f7b6c")))
        self._formats.append((re.compile(r"#[^\n]*|//[^\n]*"), fmt(self.theme.c["muted"], italic=True)))
        self._formats.append((re.compile(r"\b\d+(?:\.\d+)?\b"), fmt("#1d4ed8")))

    def _is_code_block(self, block) -> bool:
        block_format = block.blockFormat()
        if block_format.property(QTextFormat.UserProperty) == "code":
            return True
        char_format = block.charFormat()
        families = char_format.fontFamilies() or []
        if any("Consolas" in str(family) or "Mono" in str(family) for family in families):
            return True
        iterator = block.begin()
        if not iterator.atEnd():
            fragment = iterator.fragment()
            if fragment.isValid():
                families = fragment.charFormat().fontFamilies() or []
                return any("Consolas" in str(family) or "Mono" in str(family) for family in families)
        return False

    def highlightBlock(self, text: str) -> None:  # noqa: N802
        if not self._is_code_block(self.currentBlock()):
            return
        for pattern, fmt in self._formats:
            for match in pattern.finditer(text):
                self.setFormat(match.start(), match.end() - match.start(), fmt)
