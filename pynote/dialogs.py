"""通用对话框：重命名、插入链接、插入表格、移动页面、确认框。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QLocale, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QRadioButton,
    QSpinBox,
    QSplitter,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .utils import escape_html


class _BaseDialog(QDialog):
    def __init__(self, parent: QWidget | None, title: str) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(380)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        self.root = QVBoxLayout(self)
        self.root.setContentsMargins(22, 20, 22, 18)
        self.root.setSpacing(12)

    def _buttons(self, ok_text: str = "确定") -> QDialogButtonBox:
        box = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        box.button(QDialogButtonBox.Ok).setText(ok_text)
        box.button(QDialogButtonBox.Cancel).setText("取消")
        box.accepted.connect(self.accept)
        box.rejected.connect(self.reject)
        self.root.addWidget(box)
        return box


class PromptDialog(_BaseDialog):
    def __init__(
        self,
        parent: QWidget | None,
        title: str,
        label: str,
        text: str = "",
        placeholder: str = "",
        ok_text: str = "确定",
    ) -> None:
        super().__init__(parent, title)
        hint = QLabel(label, self)
        hint.setObjectName("DialogHint")
        self.root.addWidget(hint)
        self.edit = QLineEdit(text, self)
        self.edit.setPlaceholderText(placeholder)
        self.edit.setMinimumHeight(34)
        self.root.addWidget(self.edit)
        self._buttons(ok_text)
        self.edit.selectAll()
        self.edit.setFocus()

    def value(self) -> str:
        return self.edit.text().strip()


class InsertLinkDialog(_BaseDialog):
    def __init__(self, parent: QWidget | None, label: str = "", url: str = "") -> None:
        super().__init__(parent, "插入链接")
        hint = QLabel("显示的文字", self)
        hint.setObjectName("DialogHint")
        self.root.addWidget(hint)
        self.label_edit = QLineEdit(label, self)
        self.label_edit.setPlaceholderText("例如：PySide6 文档")
        self.root.addWidget(self.label_edit)
        hint2 = QLabel("链接地址", self)
        hint2.setObjectName("DialogHint")
        self.root.addWidget(hint2)
        self.url_edit = QLineEdit(url, self)
        self.url_edit.setPlaceholderText("https://…")
        self.root.addWidget(self.url_edit)
        self._buttons("插入")
        (self.url_edit if not url else self.label_edit).setFocus()
        self.url_edit.selectAll()

    def value(self) -> tuple[str, str]:
        label = self.label_edit.text().strip()
        url = self.url_edit.text().strip()
        if url and "://" not in url and not url.startswith(("mailto:", "file:", "#")):
            url = "https://" + url
        return label or url, url


class InsertTableDialog(_BaseDialog):
    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent, "插入表格")
        hint = QLabel("选择表格大小", self)
        hint.setObjectName("DialogHint")
        self.root.addWidget(hint)
        row = QWidget(self)
        from PySide6.QtWidgets import QHBoxLayout

        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.rows = QSpinBox(row)
        self.rows.setLocale(QLocale(QLocale.English, QLocale.UnitedStates))
        self.rows.setRange(1, 20)
        self.rows.setValue(3)
        self.rows.setAlignment(Qt.AlignCenter)
        self.rows.setButtonSymbols(QSpinBox.NoButtons)
        self.rows.setFixedWidth(90)
        self.rows.setToolTip("行数（1 - 20）")
        self.cols = QSpinBox(row)
        self.cols.setLocale(QLocale(QLocale.English, QLocale.UnitedStates))
        self.cols.setRange(1, 12)
        self.cols.setValue(3)
        self.cols.setAlignment(Qt.AlignCenter)
        self.cols.setButtonSymbols(QSpinBox.NoButtons)
        self.cols.setFixedWidth(90)
        self.cols.setToolTip("列数（1 - 12）")
        times = QLabel("×", row)
        times.setObjectName("DialogTimes")
        times.setAlignment(Qt.AlignCenter)
        times.setFixedWidth(18)
        layout.addWidget(self.rows)
        layout.addWidget(times)
        layout.addWidget(self.cols)
        layout.addStretch(1)
        self.root.addWidget(row)
        self._buttons("插入")

    def value(self) -> tuple[int, int]:
        return self.rows.value(), self.cols.value()


class MovePageDialog(_BaseDialog):
    def __init__(self, parent: QWidget | None, notebooks: list[dict], sections_by_book: dict, current: int) -> None:
        super().__init__(parent, "移动页面")
        hint = QLabel("选择目标分区", self)
        hint.setObjectName("DialogHint")
        self.root.addWidget(hint)
        self.combo = QComboBox(self)
        for book in notebooks:
            for section in sections_by_book.get(book["id"], []):
                self.combo.addItem(f"{book['name']}  ›  {section['name']}", section["id"])
                if section["id"] == current:
                    self.combo.setCurrentIndex(self.combo.count() - 1)
        self.root.addWidget(self.combo)
        self._buttons("移动")

    def value(self) -> int | None:
        return self.combo.currentData()


class TagDialog(_BaseDialog):
    """编辑当前页面的标签：勾选已有标签，或输入新标签。"""

    def __init__(
        self,
        parent: QWidget | None,
        tags: list[dict],
        selected: list[str],
        title: str = "页面标签",
        hint_text: str = "勾选已有标签，多个标签用逗号分隔。",
        show_new: bool = True,
    ) -> None:
        super().__init__(parent, title)
        self._show_new = show_new
        self.setMinimumWidth(440)
        hint = QLabel(hint_text, self)
        hint.setObjectName("DialogHint")
        self.root.addWidget(hint)

        self.list = QListWidget(self)
        self.list.setMinimumHeight(180)
        selected_keys = {name.casefold() for name in selected}
        existing_keys: set[str] = set()
        for tag in tags:
            item = QListWidgetItem(f"# {tag['name']}   ·   {tag.get('page_count', 0)} 页")
            item.setData(Qt.UserRole, tag["name"])
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if tag["name"].casefold() in selected_keys else Qt.Unchecked)
            self.list.addItem(item)
            existing_keys.add(tag["name"].casefold())
        self.root.addWidget(self.list)

        self.new_edit = QLineEdit(self)
        self.new_edit.setPlaceholderText("新标签，例如：工作, 重要")
        missing = [name for name in selected if name.casefold() not in existing_keys]
        if missing:
            self.new_edit.setText(", ".join(missing))
        if show_new:
            self.new_edit.setMinimumHeight(34)
            self.root.addWidget(self.new_edit)
        else:
            self.new_edit.hide()
        self._buttons("保存")
        if show_new:
            self.new_edit.returnPressed.connect(self.accept)

    def value(self) -> list[str]:
        names: list[str] = []
        for row in range(self.list.count()):
            item = self.list.item(row)
            if item.checkState() == Qt.Checked:
                names.append(str(item.data(Qt.UserRole)))
        if self._show_new:
            names.extend(part.strip() for part in self.new_edit.text().replace("，", ",").split(","))
        return [name for name in names if name]


class AttachmentDialog(_BaseDialog):
    """选择附件是复制到资源目录，还是只记录原路径。"""

    def __init__(self, parent: QWidget | None, paths: list[str]) -> None:
        super().__init__(parent, "插入附件")
        names = [Path(path).name for path in paths]
        preview = "、".join(names[:3])
        if len(names) > 3:
            preview += f" 等 {len(names)} 个文件"
        hint = QLabel(f"将插入：{preview}", self)
        hint.setObjectName("DialogHint")
        hint.setWordWrap(True)
        self.root.addWidget(hint)

        self.copy_radio = QRadioButton("复制到笔记资源目录（推荐，移动原文件后仍可打开）", self)
        self.copy_radio.setChecked(True)
        self.link_radio = QRadioButton("只记录原文件路径（不复制，移动或删除原文件后无法打开）", self)
        self.root.addWidget(self.copy_radio)
        self.root.addWidget(self.link_radio)
        note = QLabel("复制的附件会保存在数据目录的 assets 文件夹中。", self)
        note.setObjectName("DialogHint")
        note.setWordWrap(True)
        self.root.addWidget(note)
        self._buttons("插入")

    def copy_to_library(self) -> bool:
        return self.copy_radio.isChecked()


class CropDialog(_BaseDialog):
    """按当前显示方向，从图像四边裁剪像素。"""

    def __init__(self, parent: QWidget | None, width: int, height: int) -> None:
        super().__init__(parent, "裁剪图片")
        self._width = max(1, int(width))
        self._height = max(1, int(height))
        hint = QLabel(f"当前图片 {self._width} × {self._height} 像素，填写要裁掉的四边像素。", self)
        hint.setObjectName("DialogHint")
        hint.setWordWrap(True)
        self.root.addWidget(hint)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.left = self._spinbox(self._width - 1)
        self.right = self._spinbox(self._width - 1)
        self.top = self._spinbox(self._height - 1)
        self.bottom = self._spinbox(self._height - 1)
        for row, (label, widget) in enumerate(
            (
                ("左边缘", self.left),
                ("右边缘", self.right),
                ("上边缘", self.top),
                ("下边缘", self.bottom),
            )
        ):
            grid.addWidget(QLabel(label, self), row, 0)
            grid.addWidget(widget, row, 1)
        self.root.addLayout(grid)
        self._buttons("裁剪")

    def _spinbox(self, maximum: int) -> QSpinBox:
        box = QSpinBox(self)
        box.setLocale(QLocale(QLocale.English, QLocale.UnitedStates))
        box.setRange(0, max(0, maximum))
        box.setButtonSymbols(QSpinBox.NoButtons)
        box.setFixedWidth(90)
        box.setAlignment(Qt.AlignCenter)
        return box

    def value(self) -> tuple[int, int, int, int]:
        left = min(self.left.value(), self._width - 1)
        top = min(self.top.value(), self._height - 1)
        right = min(self.right.value(), self._width - left - 1)
        bottom = min(self.bottom.value(), self._height - top - 1)
        width = max(1, self._width - left - right)
        height = max(1, self._height - top - bottom)
        return left, top, width, height


class PrintOptionsDialog(_BaseDialog):
    def __init__(self, parent: QWidget | None) -> None:
        super().__init__(parent, "打印预览")
        hint = QLabel("设置页边距、整页图片缩放比例和打印范围。", self)
        hint.setObjectName("DialogHint")
        hint.setWordWrap(True)
        self.root.addWidget(hint)
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)
        self.margin = QSpinBox(self)
        self.margin.setLocale(QLocale(QLocale.English, QLocale.UnitedStates))
        self.margin.setRange(0, 40)
        self.margin.setValue(15)
        self.margin.setSuffix(" mm")
        self.margin.setButtonSymbols(QSpinBox.NoButtons)
        self.scale = QSpinBox(self)
        self.scale.setLocale(QLocale(QLocale.English, QLocale.UnitedStates))
        self.scale.setRange(50, 150)
        self.scale.setValue(100)
        self.scale.setSuffix(" %")
        self.scale.setButtonSymbols(QSpinBox.NoButtons)
        self.scope = QComboBox(self)
        self.scope.addItem("当前页面", "page")
        self.scope.addItem("当前分区全部页面", "section")
        for row, (label, widget) in enumerate(
            (("页边距", self.margin), ("图片缩放", self.scale), ("范围", self.scope))
        ):
            grid.addWidget(QLabel(label, self), row, 0)
            grid.addWidget(widget, row, 1)
        self.root.addLayout(grid)
        self._buttons("预览")

    def value(self) -> dict:
        return {
            "margin_mm": int(self.margin.value()),
            "scale_percent": int(self.scale.value()),
            "scope": str(self.scope.currentData()),
        }


class TemplateDialog(_BaseDialog):
    """从内置或自定义模板新建页面。"""

    def __init__(self, parent: QWidget | None, templates: list[dict]) -> None:
        super().__init__(parent, "从模板新建页面")
        self.setMinimumSize(680, 460)
        self.templates = templates

        splitter = QSplitter(Qt.Horizontal, self)
        self.list = QListWidget(splitter)
        self.list.setObjectName("TemplateList")
        self.list.setMinimumWidth(210)
        for template in templates:
            category = template.get("category") or "未分类"
            item = QListWidgetItem(f"{category} · {template.get('name') or '未命名模板'}")
            item.setData(Qt.UserRole, int(template["id"]))
            item.setToolTip(template.get("description") or "")
            self.list.addItem(item)
        splitter.addWidget(self.list)

        self.preview = QTextBrowser(splitter)
        self.preview.setOpenExternalLinks(False)
        self.preview.setObjectName("TemplatePreview")
        splitter.addWidget(self.preview)
        splitter.setSizes([230, 430])
        self.root.addWidget(splitter, 1)

        self.list.currentRowChanged.connect(self._show_preview)
        if templates:
            self.list.setCurrentRow(0)
        self._buttons("使用模板")

    def _show_preview(self, row: int) -> None:
        if not (0 <= row < len(self.templates)):
            self.preview.clear()
            return
        template = self.templates[row]
        description = template.get("description") or ""
        self.preview.setHtml(
            f"<p style='color:#8c857d;font-size:12px;'>{escape_html(template.get('category') or '未分类')}"
            f" · {escape_html(description)}</p>"
            + (template.get("html") or "")
        )

    def value(self) -> int | None:
        item = self.list.currentItem()
        return int(item.data(Qt.UserRole)) if item else None


def ask_text(
    parent: QWidget | None,
    title: str,
    label: str,
    text: str = "",
    placeholder: str = "",
    ok_text: str = "确定",
) -> str | None:
    dialog = PromptDialog(parent, title, label, text, placeholder, ok_text)
    if dialog.exec() == QDialog.Accepted:
        return dialog.value()
    return None


def confirm(
    parent: QWidget | None,
    title: str,
    text: str,
    detail: str = "",
    ok_text: str = "删除",
    danger: bool = True,
) -> bool:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Warning if danger else QMessageBox.Question)
    box.setText(text)
    if detail:
        box.setInformativeText(detail)
    box.setStandardButtons(QMessageBox.Yes | QMessageBox.No)
    yes = box.button(QMessageBox.Yes)
    no = box.button(QMessageBox.No)
    yes.setText(ok_text)
    no.setText("取消")
    box.setDefaultButton(QMessageBox.No)
    if danger:
        yes.setStyleSheet("color: #c0392b;")
    return box.exec() == QMessageBox.Yes


def show_message(parent: QWidget | None, title: str, text: str, detail: str = "") -> None:
    box = QMessageBox(parent)
    box.setWindowTitle(title)
    box.setIcon(QMessageBox.Information)
    box.setText(text)
    if detail:
        box.setInformativeText(detail)
    box.setStandardButtons(QMessageBox.Ok)
    box.button(QMessageBox.Ok).setText("知道了")
    box.exec()
