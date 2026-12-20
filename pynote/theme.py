"""主题：配色与全局样式表。"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from string import Template

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap

from .config import DATA_DIR

UI_FONT = "Microsoft YaHei UI"
MONO_FONT = "Consolas"

LIGHT = {
    "bg": "#fbfaf8",
    "sidebar": "#f4f1ed",
    "panel": "#faf9f7",
    "canvas": "#efede9",
    "paper": "#ffffff",
    "border": "#e5e0da",
    "border_strong": "#d5cec5",
    "text": "#252321",
    "dim": "#7d766e",
    "muted": "#a39b91",
    "hover": "#ebe6e0",
    "pressed": "#e2dcd4",
    "accent": "#7719aa",
    "accent_hover": "#8c2bc4",
    "accent_soft": "#f0e6f8",
    "accent_border": "#ddc6ef",
    "danger": "#c0392b",
    "danger_soft": "#fbe9e7",
    "shadow": "#000000",
    "scroll": "#d9d2c9",
    "scroll_hover": "#bcb3a8",
    "tooltip_bg": "#2c2a28",
    "tooltip_text": "#ffffff",
    "selection": "#ece1f6",
    "search_hit": "#ffe9a8",
}

DARK = {
    "bg": "#1b1b1f",
    "sidebar": "#232327",
    "panel": "#202024",
    "canvas": "#17171a",
    "paper": "#26262b",
    "border": "#35353c",
    "border_strong": "#45454e",
    "text": "#e9e5e0",
    "dim": "#a29c94",
    "muted": "#7d776f",
    "hover": "#2e2e34",
    "pressed": "#38383f",
    "accent": "#bb8ad8",
    "accent_hover": "#cba2e4",
    "accent_soft": "#362b41",
    "accent_border": "#4b3a5a",
    "danger": "#e57373",
    "danger_soft": "#3a2323",
    "shadow": "#000000",
    "scroll": "#3f3f47",
    "scroll_hover": "#55555f",
    "tooltip_bg": "#f0ede9",
    "tooltip_text": "#222222",
    "selection": "#3a2c47",
    "search_hit": "#5c4a1c",
}


@dataclass(frozen=True)
class Theme:
    name: str
    c: dict

    @property
    def is_dark(self) -> bool:
        return self.name == "dark"

    def color(self, key: str) -> QColor:
        return QColor(self.c[key])

    def hex(self, key: str) -> str:
        return self.c[key]

    def qss(self) -> str:
        values = dict(self.c)
        values["arrow"] = self.arrow_path().as_posix() if self.arrow_path().exists() else ""
        return Template(_QSS).substitute(values)

    def arrow_path(self) -> Path:
        return DATA_DIR / "ui" / f"chevron-{self.name}.png"


LIGHT_THEME = Theme("light", LIGHT)
DARK_THEME = Theme("dark", DARK)


def ensure_arrow_assets() -> None:
    """生成下拉框的小箭头图片（QSS 无法直接画三角形）。"""
    target = DATA_DIR / "ui"
    target.mkdir(parents=True, exist_ok=True)
    for name, color in (("light", LIGHT["dim"]), ("dark", DARK["dim"])):
        path = target / f"chevron-{name}.png"
        if path.exists():
            continue
        pixmap = QPixmap(36, 36)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        pen = QPen(QColor(color), 3.4)
        pen.setCapStyle(Qt.RoundCap)
        pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(pen)
        painter.drawPolyline([QPointF(9, 14), QPointF(18, 23), QPointF(27, 14)])
        painter.end()
        pixmap.save(str(path))


_QSS = """
* { outline: none; }

QWidget {
    font-family: "Microsoft YaHei UI";
    font-size: 13px;
    color: $text;
}
QMainWindow, QWidget#Root { background: $bg; }
QDialog { background: $bg; }
QLabel { background: transparent; }

/* ---------------------------------------------------------------- 顶栏 */
QFrame#TopBar {
    background: $sidebar;
    border-bottom: 1px solid $border;
}
QLabel#AppName {
    font-size: 15px;
    font-weight: bold;
    color: $text;
    padding-left: 2px;
}
QLabel#Breadcrumb { color: $dim; font-size: 12px; }
QLabel#CrumbSep { color: $muted; font-size: 12px; }

QLineEdit#SearchPill {
    background: $paper;
    border: 1px solid $border;
    border-radius: 16px;
    padding: 5px 12px 5px 30px;
    color: $dim;
    font-size: 12px;
    selection-background-color: $accent_soft;
}
QLineEdit#SearchPill:hover { border-color: $border_strong; background: $hover; }

/* ---------------------------------------------------------------- 侧栏 */
QWidget#Sidebar {
    background: $sidebar;
}
QLabel#SectionLabel {
    color: $muted;
    font-size: 11px;
    font-weight: bold;
    padding-left: 4px;
}
QLabel#SectionCount { color: $muted; font-size: 11px; }
QLabel#PaneTitle { font-size: 14px; font-weight: bold; }
QLabel#PaneSub { color: $muted; font-size: 11px; }
QFrame#PaneHeader { background: transparent; }
QFrame#PageFooter { background: transparent; }

QPushButton#NewPageButton {
    background: transparent;
    border: 1px dashed $border_strong;
    border-radius: 7px;
    padding: 7px;
    color: $dim;
    font-size: 12px;
}
QPushButton#NewPageButton:hover {
    border-color: $accent;
    color: $accent;
    background: $accent_soft;
}
QPushButton#NewPageButton:pressed { background: $pressed; }

QPushButton#GhostButton {
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 5px 8px;
    color: $dim;
    font-size: 12px;
}
QPushButton#GhostButton:hover { background: $hover; color: $text; }

/* ---------------------------------------------------------------- 画布 */
QWidget#CanvasArea, QFrame#CanvasArea { background: $canvas; }
QFrame#Toolbar {
    background: $canvas;
    border-bottom: 1px solid $border;
}

QFrame#InkBar {
    background: $panel;
    border-bottom: 1px solid $border;
}

QLabel#InkLabel {
    color: $dim;
    font-size: 11px;
}

QLabel#InkValue {
    color: $dim;
    font-size: 10px;
}

QSlider#InkWidth {
    min-height: 20px;
    max-height: 20px;
}

QSlider#InkWidth::groove:horizontal {
    height: 4px;
    background: $border_strong;
    border-radius: 2px;
}

QSlider#InkWidth::sub-page:horizontal {
    background: $accent;
    border-radius: 2px;
}

QSlider#InkWidth::add-page:horizontal {
    background: $border_strong;
    border-radius: 2px;
}

QSlider#InkWidth::handle:horizontal {
    width: 12px;
    margin: -4px 0px;
    border-radius: 6px;
    background: $accent;
}
QFrame#Paper {
    background: $paper;
    border: 1px solid $border;
    border-radius: 7px;
}
QFrame#PaperHeader { background: transparent; }
QFrame#HLine { background: $border; border: none; }
QFrame#ToolSep { background: $border; border: none; }

QLineEdit#TitleEdit {
    background: transparent;
    border: none;
    padding: 0px;
    color: $text;
    font-size: 25px;
    font-weight: bold;
    selection-background-color: $selection;
    selection-color: $text;
}
QLabel#Meta { color: $muted; font-size: 11px; }
QToolButton#TagButton {
    color: $accent;
    font-size: 11px;
    padding: 2px 6px;
    border-radius: 5px;
}
QToolButton#TagButton:hover { background: $accent_soft; }
QLabel#EmptyTitle { color: $text; font-size: 16px; font-weight: bold; }
QLabel#EmptyHint { color: $muted; font-size: 12px; }
QWidget#EmptyPage { background: transparent; }

QTextEdit#NoteEditor {
    background: $paper;
    border: none;
    color: $text;
    font-size: 15px;
    selection-background-color: $selection;
    selection-color: $text;
}
QTextEdit#NoteEditor QScrollBar:vertical { background: transparent; }

/* ------------------------------------------------------------- 输入控件 */
QToolButton {
    background: transparent;
    border: none;
    border-radius: 6px;
    padding: 4px;
    color: $text;
}
QToolButton:hover { background: $hover; }
QToolButton:pressed { background: $pressed; }
QToolButton:checked { background: $accent_soft; }
QToolButton:disabled { color: $muted; }
QToolButton::menu-indicator { image: none; width: 0px; }
QToolButton#Ghost { padding: 5px; }

QComboBox {
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    padding: 3px 8px;
    color: $text;
}
QComboBox:hover { background: $hover; border-color: $border; }
QComboBox:focus { border-color: $accent; }
QComboBox::drop-down { border: none; width: 16px; }
QComboBox::down-arrow {
    image: url("$arrow");
    width: 10px;
    height: 10px;
    margin-right: 5px;
}
QComboBox QAbstractItemView {
    background: $paper;
    border: 1px solid $border;
    border-radius: 6px;
    padding: 4px;
    color: $text;
    selection-background-color: $accent_soft;
    selection-color: $text;
    outline: 0;
}
QAbstractItemView::item { min-height: 22px; }

QLineEdit {
    background: $paper;
    border: 1px solid $border;
    border-radius: 6px;
    padding: 6px 8px;
    color: $text;
    selection-background-color: $selection;
    selection-color: $text;
}
QLineEdit:focus { border-color: $accent; }

QSpinBox {
    background: $paper;
    border: 1px solid $border;
    border-radius: 6px;
    padding: 5px 8px;
    color: $text;
}
QSpinBox::up-button, QSpinBox::down-button { width: 14px; border: none; background: transparent; }

/* ---------------------------------------------------------------- 列表 */
QListWidget {
    background: transparent;
    border: none;
    outline: 0;
    padding: 0px;
}
QListWidget::item { border: none; }
QListWidget::item:hover { background: $hover; color: $text; }
QListWidget::item:selected { background: $accent_soft; color: $accent; }
QListWidget#TagList::item { padding: 3px 8px; border-radius: 5px; color: $dim; }
QListWidget#TagList::item:selected { background: $accent_soft; color: $accent; }
QListWidget#TemplateList::item {
    padding: 7px 8px;
    border-radius: 5px;
    color: $text;
}
QListWidget#TemplateList::item:hover { background: $hover; color: $text; }
QListWidget#TemplateList::item:selected { background: $accent_soft; color: $accent; }

QWidget#OutlinePanel {
    background: $panel;
    border-left: 1px solid $border;
}
QFrame#OutlineHeader {
    background: $panel;
    border-bottom: 1px solid $border;
}
QListWidget#OutlineList {
    background: transparent;
    padding: 6px 2px;
}

QTreeWidget {
    background: $paper;
    border: 1px solid $border;
    border-radius: 7px;
    color: $text;
    outline: 0;
}
QTreeWidget::item { padding: 4px 2px; }
QTreeWidget::item:selected { background: $accent_soft; color: $accent; }
QTreeWidget::indicator {
    width: 16px;
    height: 16px;
    border: 1px solid $border_strong;
    border-radius: 4px;
    background: $paper;
}
QTreeWidget::indicator:checked { background: $accent; border-color: $accent; }
QHeaderView::section {
    background: $panel;
    color: $muted;
    border: none;
    border-bottom: 1px solid $border;
    padding: 6px 8px;
    font-size: 11px;
}

QTextBrowser#TemplatePreview {
    background: $paper;
    border: 1px solid $border;
    border-radius: 7px;
    padding: 10px 14px;
    color: $text;
}

/* ---------------------------------------------------------------- 菜单 */
QMenu {
    background: $paper;
    border: 1px solid $border;
    border-radius: 8px;
    padding: 6px;
    color: $text;
}
QMenu::item {
    background: transparent;
    padding: 6px 26px 6px 30px;
    border-radius: 5px;
    font-size: 12px;
}
QMenu::item:selected { background: $accent_soft; color: $accent; }
QMenu::item:disabled { color: $muted; }
QMenu::separator { height: 1px; background: $border; margin: 5px 8px; }
QMenu::icon { left: 8px; }
QMenu::indicator { width: 14px; height: 14px; left: 8px; }

/* ---------------------------------------------------------------- 滚动条 */
QScrollBar:vertical {
    background: transparent;
    width: 9px;
    margin: 4px 3px 4px 0px;
}
QScrollBar::handle:vertical {
    background: $scroll;
    min-height: 30px;
    border-radius: 2px;
}
QScrollBar::handle:vertical:hover { background: $scroll_hover; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }

QScrollBar:horizontal {
    background: transparent;
    height: 10px;
    margin: 0px 3px 2px 3px;
}
QScrollBar::handle:horizontal {
    background: $scroll;
    min-width: 28px;
    border-radius: 3px;
}
QScrollBar::handle:horizontal:hover { background: $scroll_hover; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0px; }
QScrollBar::add-page:horizontal, QScrollBar::sub-page:horizontal { background: transparent; }

/* ---------------------------------------------------------------- 其它 */
QSplitter::handle { background: $border; }
QSplitter::handle:horizontal { width: 1px; }
QSplitter::handle:hover { background: $accent; }

QStatusBar {
    background: $sidebar;
    border-top: 1px solid $border;
    color: $muted;
    font-size: 11px;
}
QStatusBar::item { border: none; }
QStatusBar QLabel { color: $muted; font-size: 11px; }

QToolTip {
    background: $tooltip_bg;
    color: $tooltip_text;
    border: none;
    padding: 5px 8px;
    border-radius: 5px;
    font-size: 12px;
}

QMessageBox { background: $bg; }
QMessageBox QLabel { color: $text; font-size: 13px; }
QMessageBox QPushButton, QDialog QPushButton {
    background: $paper;
    border: 1px solid $border;
    border-radius: 6px;
    padding: 6px 16px;
    min-width: 64px;
    color: $text;
}
QMessageBox QPushButton:hover, QDialog QPushButton:hover { background: $hover; }
QMessageBox QPushButton:default, QDialog QPushButton:default {
    background: $accent;
    border-color: $accent;
    color: #ffffff;
}
QMessageBox QPushButton:default:hover, QDialog QPushButton:default:hover { background: $accent_hover; }

QCheckBox { color: $text; font-size: 13px; spacing: 8px; }
QCheckBox::indicator {
    width: 16px; height: 16px;
    border: 1px solid $border_strong;
    border-radius: 4px;
    background: $paper;
}
QCheckBox::indicator:checked { background: $accent; border-color: $accent; }

QFrame#DialogHeader { background: transparent; }
QLabel#DialogTitle { font-size: 16px; font-weight: bold; }
QLabel#DialogHint { color: $muted; font-size: 11px; }
QLabel#DialogTimes { color: $muted; font-size: 16px; }
QWidget#Sidebar, QWidget#PagePane, QWidget#Root { border: none; }
"""
