"""附件/文件卡片的路径解析与绘制。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QMessageBox

from .config import ASSET_DIR
from . import asset_codec
from .theme import UI_FONT

DEFAULT_COLORS = {
    "paper": "#ffffff",
    "panel": "#faf9f7",
    "border": "#e5e0da",
    "border_strong": "#d5cec5",
    "accent": "#7719aa",
    "accent_soft": "#f0e6f8",
    "text": "#252321",
    "dim": "#7d766e",
    "muted": "#a39b91",
    "danger": "#c0392b",
}


def file_path(data: dict, asset_dir: Path | str = ASSET_DIR) -> Path | None:
    asset = str(data.get("asset") or "").strip()
    if asset:
        return Path(asset_dir) / Path(asset).name
    external = str(data.get("path") or "").strip()
    if external:
        return Path(external)
    return None


def file_exists(data: dict, asset_dir: Path | str = ASSET_DIR) -> bool:
    path = file_path(data, asset_dir)
    return bool(path and path.is_file())


def format_size(size: int | float | None) -> str:
    if not size:
        return ""
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(value)} B"
            return f"{value:.1f} {unit}"
        value /= 1024
    return ""


def file_extension(data: dict) -> str:
    ext = str(data.get("ext") or "").strip().lstrip(".")
    if ext:
        return ext.upper()
    name = str(data.get("name") or "")
    return Path(name).suffix.lstrip(".").upper() or "FILE"


def draw_file_card(
    painter: QPainter,
    rect: QRectF,
    data: dict,
    colors: dict | None = None,
) -> None:
    colors = colors or DEFAULT_COLORS
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setRenderHint(QPainter.TextAntialiasing)
    card = QRectF(rect)
    painter.setPen(QPen(QColor(colors["border_strong"]), 1))
    painter.setBrush(QColor(colors["paper"]))
    painter.drawRoundedRect(card, 9, 9)

    badge_width = min(48.0, max(28.0, card.width() * 0.2))
    badge = QRectF(card.left() + 12, card.top() + 12, badge_width, max(24.0, card.height() - 24))
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor(colors["accent_soft"]))
    painter.drawRoundedRect(badge, 8, 8)
    ext = file_extension(data)
    badge_font = QFont(UI_FONT)
    badge_font.setPixelSize(10 if len(ext) > 3 else 11)
    badge_font.setBold(True)
    painter.setFont(badge_font)
    painter.setPen(QColor(colors["accent"]))
    painter.drawText(badge, Qt.AlignCenter, ext[:5])

    content_left = badge.right() + 12
    content_width = max(10.0, card.right() - content_left - 12)
    name = str(data.get("name") or "附件")
    name_font = QFont(UI_FONT)
    name_font.setPixelSize(13)
    name_font.setBold(True)
    painter.setFont(name_font)
    painter.setPen(QColor(colors["text"]))
    name_rect = QRectF(content_left, card.top() + 10, content_width, 22)
    metrics = QFontMetrics(name_font)
    painter.drawText(
        name_rect,
        Qt.AlignVCenter | Qt.AlignLeft,
        metrics.elidedText(name, Qt.ElideMiddle, int(content_width)),
    )

    meta_parts = []
    if data.get("ext") or Path(name).suffix:
        meta_parts.append(file_extension(data))
    size_text = format_size(data.get("size"))
    if size_text:
        meta_parts.append(size_text)
    if file_exists(data):
        meta_parts.append("已复制" if data.get("asset") else "外部链接")
    else:
        meta_parts.append("文件缺失")
    meta_font = QFont(UI_FONT)
    meta_font.setPixelSize(10)
    painter.setFont(meta_font)
    painter.setPen(QColor(colors["danger"] if not file_exists(data) else colors["dim"]))
    meta_rect = QRectF(content_left, card.top() + 35, content_width, 20)
    metrics = QFontMetrics(meta_font)
    meta_text = " · ".join(part for part in meta_parts if part)
    painter.drawText(
        meta_rect,
        Qt.AlignVCenter | Qt.AlignLeft,
        metrics.elidedText(meta_text, Qt.ElideRight, int(content_width)),
    )
    painter.restore()


def open_attachment(parent, data: dict) -> bool:
    asset = str(data.get("asset") or "").strip()
    path = file_path(data)
    if asset:
        try:
            path = asset_codec.materialize(Path(asset).name)
        except (OSError, ValueError) as error:
            QMessageBox.warning(parent, "无法打开附件", f"无法解密附件：\n{error}")
            return False
    if not path or not path.is_file():
        QMessageBox.warning(
            parent,
            "无法打开附件",
            f"找不到文件：\n{path or '未记录文件路径'}",
        )
        return False
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices

    QDesktopServices.openUrl(QUrl.fromLocalFile(str(path)))
    return True
