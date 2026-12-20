"""页面画布层：每页独立的墨迹层，以及可拖动/缩放的浮动图片对象。"""
from __future__ import annotations

import math
import uuid
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QTransform
from PySide6.QtWidgets import QDialog, QInputDialog, QMenu, QWidget

from .config import ASSET_DIR
from .canvas_data import decode_json, encode_ink, encode_objects, normalize_ink, normalize_objects
from .canvas_commands import (
    CanvasCommand,
    ObjectAdded,
    ObjectDataChanged,
    ObjectGeometry,
    ObjectOrderChanged,
    ObjectRemoved,
    StrokeAdded,
    StrokesCleared,
    geometry_of,
)
from .drawing import SHAPE_KEYS, Stroke, paint_stroke
from .dialogs import CropDialog
from .file_card import draw_file_card, open_attachment
from .theme import Theme
from .text_box import draw_text_box


class FloatingImageItem(QWidget):
    """浮在文字上方的图片对象；拖动移动，右下角拖动缩放。"""

    changed = Signal()

    HANDLE = 14

    def __init__(self, overlay: "InkOverlay", data: dict, image: QImage) -> None:
        super().__init__(overlay.editor.viewport())
        self.overlay = overlay
        self.data = data
        self.image = image
        self.theme = overlay.theme
        self._selected = False
        self._hover = False
        self._dragging = False
        self._resizing = False
        self._press_global = QPointF()
        self._start = (0.0, 0.0, 0.0, 0.0)
        self._moved = False
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setToolTip("拖动移动图片 · 右下角拖动缩放 · Delete 删除")
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setCursor(Qt.OpenHandCursor)
        self.sync_position()
        self.show()

    # ------------------------------------------------------------------ 布局
    def sync_position(self) -> None:
        scroll_x, scroll_y = self.overlay.scroll_offset()
        x = int(round(float(self.data.get("x", 0)) - scroll_x))
        y = int(round(float(self.data.get("y", 0)) - scroll_y))
        width = max(24, int(round(float(self.data.get("w", 100)))))
        height = max(24, int(round(float(self.data.get("h", 100)))))
        self.setGeometry(x, y, width, height)
        viewport = self.overlay.editor.viewport().rect()
        self.setVisible(QRect(x, y, width, height).intersects(viewport))

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        self.update()

    # ------------------------------------------------------------------ 绘制
    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        self._paint_content(painter)
        self._paint_selection(painter)
        painter.end()

    def _paint_content(self, painter: QPainter) -> None:
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawImage(self.rect(), self.image)

    def _paint_selection(self, painter: QPainter) -> None:
        if self._selected or self._hover:
            color = QColor(self.theme.c["accent"] if self._selected else self.theme.c["border_strong"])
            pen = QPen(color, 2 if self._selected else 1)
            painter.setPen(pen)
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(self.rect().adjusted(1, 1, -1, -1))
        if self._selected:
            color = QColor(self.theme.c["accent"])
            painter.setPen(Qt.NoPen)
            painter.setBrush(color)
            handle = self.HANDLE
            painter.drawRoundedRect(
                QRectF(self.width() - handle, self.height() - handle, handle, handle), 3, 3
            )

    # ------------------------------------------------------------------ 鼠标
    def _on_handle(self, position: QPoint) -> bool:
        return (
            position.x() >= self.width() - self.HANDLE
            and position.y() >= self.height() - self.HANDLE
        )

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        self._selected = True
        self.setFocus()
        self.raise_()
        self.overlay.raise_()
        self.update()
        self._press_global = event.globalPosition()
        self._start = (
            float(self.data.get("x", 0)),
            float(self.data.get("y", 0)),
            float(self.data.get("w", 100)),
            float(self.data.get("h", 100)),
        )
        self._moved = False
        if self._on_handle(event.position().toPoint()):
            self._resizing = True
            self._dragging = False
            self.setCursor(Qt.SizeFDiagCursor)
        else:
            self._dragging = True
            self._resizing = False
            self.setCursor(Qt.ClosedHandCursor)
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._dragging:
            if self.data.get("lock_position"):
                event.accept()
                return
            delta = event.globalPosition() - self._press_global
            if abs(delta.x()) > 0.5 or abs(delta.y()) > 0.5:
                self._moved = True
            viewport = self.overlay.editor.viewport()
            width = max(24.0, self._start[2])
            height = max(24.0, self._start[3])
            max_x = max(0.0, viewport.width() - width)
            doc_height = max(viewport.height(), self.overlay.editor.document().size().height())
            max_y = max(0.0, doc_height - height)
            self.data["x"] = max(0.0, min(max_x, self._start[0] + delta.x()))
            self.data["y"] = max(0.0, min(max_y, self._start[1] + delta.y()))
            self.sync_position()
        elif self._resizing:
            delta = event.globalPosition() - self._press_global
            if abs(delta.x()) > 0.5:
                self._moved = True
            start_w, start_h = self._start[2], self._start[3]
            viewport = self.overlay.editor.viewport()
            max_w = max(40.0, viewport.width() - self.data["x"])
            doc_height = max(viewport.height(), self.overlay.editor.document().size().height())
            max_h = max(40.0, doc_height - self.data["y"])
            if self.data.get("lock_aspect", True):
                aspect = start_w / start_h if start_h else 1.0
                new_w = max(40.0, start_w + delta.x())
                new_w = min(new_w, max_w)
                new_h = max(40.0, new_w / aspect)
                if new_h > max_h:
                    new_h = max_h
                    new_w = new_h * aspect
            else:
                new_w = min(max(40.0, start_w + delta.x()), max_w)
                new_h = min(max(40.0, start_h + delta.y()), max_h)
            self.data["w"] = new_w
            self.data["h"] = new_h
            self.sync_position()
        else:
            if self._on_handle(event.position().toPoint()):
                self.setCursor(Qt.SizeFDiagCursor)
            else:
                self.setCursor(Qt.OpenHandCursor)
        if self._dragging or self._resizing:
            event.accept()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton:
            return
        if self._dragging or self._resizing:
            self._dragging = False
            self._resizing = False
            self.setCursor(Qt.OpenHandCursor)
            if self._moved:
                self.overlay.record_object_geometry(
                    self.data, self._start, geometry_of(self.data)
                )
                self.changed.emit()
            event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta:
            bar = self.overlay.editor.verticalScrollBar()
            bar.setValue(bar.value() - delta)
            event.accept()
            return
        super().wheelEvent(event)

    def focusOutEvent(self, event) -> None:  # noqa: N802
        self._selected = False
        self.update()
        super().focusOutEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.overlay.remove_image_item(self)
            return
        if event.matches(QKeySequence.Undo):
            self.overlay.undo()
            return
        if event.matches(QKeySequence.Redo):
            self.overlay.redo()
            return
        if event.key() == Qt.Key_Escape:
            self._selected = False
            self.update()
            return
        step = 10 if event.modifiers() & Qt.ShiftModifier else 1
        dx = dy = 0
        if event.key() == Qt.Key_Left:
            dx = -step
        elif event.key() == Qt.Key_Right:
            dx = step
        elif event.key() == Qt.Key_Up:
            dy = -step
        elif event.key() == Qt.Key_Down:
            dy = step
        if dx or dy:
            if self.data.get("lock_position"):
                event.accept()
                return
            before = geometry_of(self.data)
            viewport = self.overlay.editor.viewport()
            width = max(24.0, float(self.data.get("w", 100)))
            height = max(24.0, float(self.data.get("h", 100)))
            max_x = max(0.0, viewport.width() - width)
            doc_height = max(viewport.height(), self.overlay.editor.document().size().height())
            max_y = max(0.0, doc_height - height)
            self.data["x"] = max(0.0, min(max_x, float(self.data.get("x", 0)) + dx))
            self.data["y"] = max(0.0, min(max_y, float(self.data.get("y", 0)) + dy))
            self.overlay.record_object_geometry(self.data, before, geometry_of(self.data))
            self.sync_position()
            self.changed.emit()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        if str(self.data.get("type") or "") != "file":
            menu.addAction("顺时针旋转 90°", lambda: self.overlay.rotate_image_item(self, 90))
            menu.addAction("旋转 180°", lambda: self.overlay.rotate_image_item(self, 180))
            menu.addAction("水平翻转", lambda: self.overlay.flip_image_item(self, True))
            menu.addAction("垂直翻转", lambda: self.overlay.flip_image_item(self, False))
            menu.addAction("裁剪…", lambda: self.overlay.crop_image_item(self))
            menu.addSeparator()
            aspect = menu.addAction("锁定比例")
            aspect.setCheckable(True)
            aspect.setChecked(bool(self.data.get("lock_aspect", True)))
            aspect.triggered.connect(
                lambda checked: self.overlay.set_object_lock(self, "lock_aspect", checked)
            )
        position = menu.addAction("锁定位置")
        position.setCheckable(True)
        position.setChecked(bool(self.data.get("lock_position", False)))
        position.triggered.connect(
            lambda checked: self.overlay.set_object_lock(self, "lock_position", checked)
        )
        menu.addSeparator()
        menu.addAction("置于顶层", lambda: self.overlay.bring_object_to_front(self))
        menu.addAction("置于底层", lambda: self.overlay.send_object_to_back(self))
        align_menu = menu.addMenu("对齐页面")
        for label, edge in (
            ("左对齐", "left"),
            ("水平居中", "center"),
            ("右对齐", "right"),
            ("顶对齐", "top"),
            ("垂直居中", "middle"),
            ("底对齐", "bottom"),
        ):
            align_menu.addAction(label, lambda _=False, value=edge: self.overlay.align_object(self, value))
        menu.addSeparator()
        delete = menu.addAction("删除图片")
        delete.triggered.connect(lambda: self.overlay.remove_image_item(self))
        menu.exec(event.globalPos())


class FloatingFileItem(FloatingImageItem):
    """浮在正文上的附件卡片：拖动移动、右下角缩放、双击打开。"""

    def __init__(self, overlay: "InkOverlay", data: dict) -> None:
        super().__init__(overlay, data, QImage())
        self.setToolTip("双击打开附件 · 拖动移动 · 右下角拖动缩放 · Delete 删除")

    def _paint_content(self, painter: QPainter) -> None:
        draw_file_card(painter, QRectF(self.rect()).adjusted(1, 1, -1, -1), self.data, self.theme.c)

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            open_attachment(self, self.data)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        open_action = menu.addAction("打开附件")
        open_action.triggered.connect(lambda: open_attachment(self, self.data))
        menu.addSeparator()
        delete = menu.addAction("删除附件")
        delete.triggered.connect(lambda: self.overlay.remove_image_item(self))
        menu.exec(event.globalPos())


class FloatingTextItem(FloatingImageItem):
    """可编辑的浮动文字标注。"""

    def __init__(self, overlay: "InkOverlay", data: dict) -> None:
        super().__init__(overlay, data, QImage())
        self.setToolTip("双击编辑文本 · 拖动移动 · 右下角拖动缩放 · Delete 删除")

    def _paint_content(self, painter: QPainter) -> None:
        draw_text_box(
            painter,
            QRectF(self.rect()).adjusted(1, 1, -1, -1),
            self.data,
            self.theme.c,
            selected=self._selected,
        )

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.LeftButton:
            self.overlay.edit_text_object(self)
            event.accept()
            return
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event) -> None:  # noqa: N802
        menu = QMenu(self)
        menu.addAction("编辑文本", lambda: self.overlay.edit_text_object(self))
        menu.addSeparator()
        menu.addAction("删除文本标注", lambda: self.overlay.remove_image_item(self))
        menu.exec(event.globalPos())


class InkOverlay(QWidget):
    """覆盖在编辑区上的透明层。未进入绘制模式时不拦截鼠标。"""

    changed = Signal()
    stateChanged = Signal()

    def __init__(self, editor, theme: Theme) -> None:
        super().__init__(editor.viewport())
        self.editor = editor
        self.theme = theme
        self.strokes: list[Stroke] = []
        self.objects: list[dict] = []
        self.image_items: list[FloatingImageItem] = []
        self._active = False
        self._mode = "pen"
        self._shape = "free"
        self._color = QColor(theme.c["text"])
        self._width = 4.0
        self._fill = ""
        self._dash = False
        self._opacity = 1.0
        self._arrow = "end"
        self._current: Stroke | None = None
        self._undo_stack: list[CanvasCommand] = []
        self._redo_stack: list[CanvasCommand] = []
        self.canvas_width = 0.0
        self.canvas_height = 0.0
        self.setObjectName("InkOverlay")
        self.setAttribute(Qt.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAutoFillBackground(False)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setGeometry(editor.viewport().rect())
        self.setCursor(Qt.CrossCursor)
        self.show()
        self.raise_()

    # ------------------------------------------------------------------ 视图
    def scroll_offset(self) -> tuple[int, int]:
        return (
            self.editor.horizontalScrollBar().value(),
            self.editor.verticalScrollBar().value(),
        )

    def resize_overlay(self) -> None:
        self.setGeometry(self.editor.viewport().rect())
        self.sync_items()
        self.update()

    def sync_items(self) -> None:
        for item in self.image_items:
            item.sync_position()
        self.raise_()

    def set_theme(self, theme: Theme) -> None:
        self.theme = theme
        for item in self.image_items:
            item.set_theme(theme)
        self.update()

    def set_active(self, active: bool) -> None:
        self._active = active
        self.setAttribute(Qt.WA_TransparentForMouseEvents, not active)
        if active:
            self.raise_()
            self.setFocus()
        self.update()

    # ------------------------------------------------------------------ 工具
    def set_mode(self, mode: str) -> None:
        self._mode = mode
        self._shape = "free"
        self.setCursor(Qt.PointingHandCursor if mode == "eraser" else Qt.CrossCursor)

    def set_shape(self, shape: str) -> None:
        if shape not in SHAPE_KEYS:
            return
        self._shape = shape
        self._mode = "pen"
        self.setCursor(Qt.CrossCursor)

    def set_color(self, color: str | QColor) -> None:
        self._color = QColor(color)

    def set_width(self, width: float) -> None:
        self._width = max(1.0, float(width))

    def set_fill(self, color: str) -> None:
        self._fill = str(color or "")

    def set_dash(self, enabled: bool) -> None:
        self._dash = bool(enabled)

    def set_opacity(self, value: float) -> None:
        self._opacity = max(0.05, min(1.0, float(value)))

    def set_arrow_style(self, style: str) -> None:
        if style in ("end", "both", "none"):
            self._arrow = style

    def can_undo(self) -> bool:
        return bool(self._undo_stack)

    def can_redo(self) -> bool:
        return bool(self._redo_stack)

    def _record(self, command: CanvasCommand) -> None:
        self._undo_stack.append(command)
        self._redo_stack.clear()

    def _notify_canvas_changed(self) -> None:
        self.update()
        self.changed.emit()
        self.stateChanged.emit()

    def undo(self) -> None:
        if not self._undo_stack:
            return
        command = self._undo_stack.pop()
        command.undo(self)
        self._redo_stack.append(command)
        self._notify_canvas_changed()

    def redo(self) -> None:
        if not self._redo_stack:
            return
        command = self._redo_stack.pop()
        command.redo(self)
        self._undo_stack.append(command)
        self._notify_canvas_changed()

    def clear_ink(self) -> None:
        if self.strokes:
            snapshot = list(self.strokes)
            self.strokes.clear()
            self._record(StrokesCleared(snapshot))
            self._notify_canvas_changed()

    # ------------------------------------------------------------- 命令历史
    def _history_add_stroke(self, stroke: Stroke) -> None:
        if not any(existing is stroke for existing in self.strokes):
            self.strokes.append(stroke)
        self.update()

    def _history_remove_stroke(self, stroke: Stroke) -> None:
        for index, existing in enumerate(self.strokes):
            if existing is stroke:
                del self.strokes[index]
                break
        self.update()

    def _history_set_strokes(self, strokes: list[Stroke]) -> None:
        self.strokes[:] = list(strokes)
        self.update()

    def record_object_geometry(
        self,
        data: dict,
        before: tuple[float, float, float, float],
        after: tuple[float, float, float, float],
    ) -> None:
        if tuple(float(value) for value in before) == tuple(float(value) for value in after):
            return
        self._record(ObjectGeometry(str(data.get("id", "")), tuple(before), tuple(after)))

    def _history_remove_object(self, object_id: str) -> None:
        for index, data in enumerate(self.objects):
            if str(data.get("id", "")) == object_id:
                del self.objects[index]
                if index < len(self.image_items):
                    item = self.image_items.pop(index)
                    item.hide()
                    item.deleteLater()
                break
        self.update()

    def _history_insert_object(self, data: dict, index: int) -> None:
        item = self._create_object(data)
        if item is None:
            return
        index = max(0, min(int(index), len(self.objects)))
        self.objects.insert(index, data)
        self.image_items.insert(index, item)
        self.raise_()

    def _history_set_object_geometry(
        self,
        object_id: str,
        geometry: tuple[float, float, float, float],
    ) -> None:
        for index, data in enumerate(self.objects):
            if str(data.get("id", "")) == object_id:
                x, y, w, h = geometry
                data["x"], data["y"] = float(x), float(y)
                data["w"], data["h"] = max(24.0, float(w)), max(24.0, float(h))
                if index < len(self.image_items):
                    self.image_items[index].sync_position()
                    self.image_items[index].update()
                break
        self.update()

    def _history_replace_object_data(self, object_id: str, data: dict) -> None:
        for index, existing in enumerate(self.objects):
            if str(existing.get("id", "")) == object_id:
                existing.clear()
                existing.update(data)
                if index < len(self.image_items):
                    item = self.image_items[index]
                    if str(existing.get("type") or "") != "file":
                        image = QImage(str(ASSET_DIR / str(existing.get("name") or "")))
                        if not image.isNull():
                            item.image = image
                    item.sync_position()
                    item.update()
                break
        self.update()

    def _history_move_object(self, object_id: str, index: int) -> None:
        for current, data in enumerate(self.objects):
            if str(data.get("id", "")) != object_id:
                continue
            item = self.image_items.pop(current)
            self.objects.pop(current)
            target = max(0, min(int(index), len(self.objects)))
            self.objects.insert(target, data)
            self.image_items.insert(target, item)
            for widget in self.image_items:
                widget.raise_()
            self.raise_()
            self.update()
            return

    def _save_image_asset(self, image: QImage) -> str | None:
        if image.isNull():
            return None
        ASSET_DIR.mkdir(parents=True, exist_ok=True)
        name = f"{uuid.uuid4().hex}.png"
        if not image.save(str(ASSET_DIR / name), "PNG"):
            return None
        return name

    def _apply_object_data(self, item: FloatingImageItem, data: dict) -> None:
        before = dict(item.data)
        after = dict(data)
        self._history_replace_object_data(str(before.get("id", "")), after)
        item.data.clear()
        item.data.update(after)
        self._record(ObjectDataChanged(str(before.get("id", "")), before, after))
        self._notify_canvas_changed()

    def rotate_image_item(self, item: FloatingImageItem, degrees: int) -> None:
        if str(item.data.get("type") or "") == "file" or item.image.isNull():
            return
        transformed = item.image.transformed(QTransform().rotate(int(degrees)))
        saved = self._save_image_asset(transformed)
        if saved is None:
            return
        after = dict(item.data)
        after["name"] = saved
        after.pop("asset_id", None)
        if int(degrees) % 180 == 90:
            after["w"], after["h"] = after.get("h", 100), after.get("w", 100)
        self._apply_object_data(item, after)

    def flip_image_item(self, item: FloatingImageItem, horizontal: bool) -> None:
        if str(item.data.get("type") or "") == "file" or item.image.isNull():
            return
        flipped = item.image.mirrored(horizontal, not horizontal)
        saved = self._save_image_asset(flipped)
        if saved is None:
            return
        after = dict(item.data)
        after["name"] = saved
        after.pop("asset_id", None)
        self._apply_object_data(item, after)

    def crop_image_item(self, item: FloatingImageItem) -> None:
        if str(item.data.get("type") or "") == "file" or item.image.isNull():
            return
        dialog = CropDialog(self, item.image.width(), item.image.height())
        if dialog.exec() != QDialog.Accepted:
            return
        left, top, width, height = dialog.value()
        cropped = item.image.copy(left, top, width, height)
        saved = self._save_image_asset(cropped)
        if saved is None:
            return
        after = dict(item.data)
        old_width = max(1, item.image.width())
        old_height = max(1, item.image.height())
        after["name"] = saved
        after.pop("asset_id", None)
        after["w"] = max(24.0, float(after.get("w", 100)) * width / old_width)
        after["h"] = max(24.0, float(after.get("h", 100)) * height / old_height)
        self._apply_object_data(item, after)

    def set_object_lock(self, item: FloatingImageItem, key: str, locked: bool) -> None:
        after = dict(item.data)
        after[key] = bool(locked)
        self._apply_object_data(item, after)

    def bring_object_to_front(self, item: FloatingImageItem) -> None:
        if item.data not in self.objects:
            return
        before = self.objects.index(item.data)
        after = len(self.objects) - 1
        if before == after:
            return
        self._history_move_object(str(item.data.get("id", "")), after)
        self._record(ObjectOrderChanged(str(item.data.get("id", "")), before, after))
        self._notify_canvas_changed()

    def send_object_to_back(self, item: FloatingImageItem) -> None:
        if item.data not in self.objects:
            return
        before = self.objects.index(item.data)
        if before == 0:
            return
        self._history_move_object(str(item.data.get("id", "")), 0)
        self._record(ObjectOrderChanged(str(item.data.get("id", "")), before, 0))
        self._notify_canvas_changed()

    def align_object(self, item: FloatingImageItem, edge: str) -> None:
        if item.data not in self.objects:
            return
        viewport = self.editor.viewport()
        width = float(item.data.get("w", 100))
        height = float(item.data.get("h", 100))
        max_x = max(0.0, viewport.width() - width)
        max_y = max(0.0, max(viewport.height(), self.editor.document().size().height()) - height)
        x = float(item.data.get("x", 0))
        y = float(item.data.get("y", 0))
        if edge == "left":
            x = 0.0
        elif edge == "center":
            x = max_x / 2
        elif edge == "right":
            x = max_x
        elif edge == "top":
            y = 0.0
        elif edge == "middle":
            y = max_y / 2
        elif edge == "bottom":
            y = max_y
        before = geometry_of(item.data)
        item.data["x"], item.data["y"] = x, y
        item.sync_position()
        after = geometry_of(item.data)
        if before != after:
            self._record(ObjectGeometry(str(item.data.get("id", "")), before, after))
        self._notify_canvas_changed()

    # ------------------------------------------------------------------ 序列化
    def load_state(self, ink_raw, objects_raw) -> bool:
        """载入并升级画布 JSON，返回是否发生过旧格式升级。"""
        self.clear_all()
        ink, ink_upgraded = normalize_ink(decode_json(ink_raw, {}))
        raw_strokes = ink["strokes"]
        width = float(ink.get("width", 0) or 0)
        height = float(ink.get("height", 0) or 0)
        self.canvas_width = width
        self.canvas_height = height
        for raw in raw_strokes:
            stroke = Stroke.from_dict(raw) if isinstance(raw, dict) else None
            if stroke is not None:
                self.strokes.append(stroke)

        objects, objects_upgraded = normalize_objects(decode_json(objects_raw, []))
        self.canvas_width = self.canvas_width or float(objects.get("width", 0) or 0)
        for raw in objects["items"]:
            data = dict(raw)
            data["id"] = str(raw.get("id") or uuid.uuid4().hex)
            data["name"] = str(raw["name"])
            data["x"] = float(raw.get("x", 20))
            data["y"] = float(raw.get("y", 20))
            data["w"] = max(24.0, float(raw.get("w", 120)))
            data["h"] = max(24.0, float(raw.get("h", 80)))
            self._append_object(data, emit=False)
        self.resize_overlay()
        self.update()
        self.stateChanged.emit()
        has_content = bool(self.strokes or self.objects)
        return bool(has_content and (ink_upgraded or objects_upgraded))

    def state_json(self) -> tuple[str, str]:
        width = self.editor.viewport().width()
        height = max(int(self.editor.document().size().height()), self.editor.viewport().height())
        return (
            encode_ink(width, height, [stroke.to_dict() for stroke in self.strokes]),
            encode_objects(width, self.objects),
        )

    # ------------------------------------------------------------------ 墨迹
    def paintEvent(self, event) -> None:  # noqa: N802
        if not self.strokes and self._current is None:
            return
        image = QImage(self.size(), QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        painter.setRenderHint(QPainter.Antialiasing)
        scroll_x, scroll_y = self.scroll_offset()
        painter.translate(-scroll_x, -scroll_y)
        for stroke in self.strokes:
            paint_stroke(painter, stroke)
        if self._current is not None:
            paint_stroke(painter, self._current)
        painter.end()
        screen = QPainter(self)
        screen.drawImage(0, 0, image)
        screen.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._active or event.button() != Qt.LeftButton:
            return
        scroll_x, scroll_y = self.scroll_offset()
        point = QPointF(event.position().x() + scroll_x, event.position().y() + scroll_y)
        self._current = Stroke(
            [point],
            QColor(self._color),
            self._width,
            self._mode,
            self._shape,
            fill=self._fill,
            dash=self._dash,
            opacity=self._opacity,
            arrow=self._arrow,
        )
        self.update()
        event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if not self._active or self._current is None or not (event.buttons() & Qt.LeftButton):
            return
        scroll_x, scroll_y = self.scroll_offset()
        point = QPointF(event.position().x() + scroll_x, event.position().y() + scroll_y)
        if self._shape != "free":
            if event.modifiers() & Qt.ShiftModifier:
                point = self._constrain_shape(self._current.points[0], point)
            if len(self._current.points) == 1:
                self._current.points.append(point)
            else:
                self._current.points[-1] = point
            self.update()
            event.accept()
            return
        if not self._current.points or (point - self._current.points[-1]).manhattanLength() > 0.8:
            self._current.points.append(point)
            self.update()
        event.accept()

    def _constrain_shape(self, start: QPointF, point: QPointF) -> QPointF:
        dx = point.x() - start.x()
        dy = point.y() - start.y()
        if self._shape in ("line", "arrow"):
            length = math.hypot(dx, dy)
            if length < 1:
                return point
            angle = round(math.atan2(dy, dx) / (math.pi / 4)) * (math.pi / 4)
            return QPointF(start.x() + math.cos(angle) * length, start.y() + math.sin(angle) * length)
        size = max(abs(dx), abs(dy))
        return QPointF(
            start.x() + math.copysign(size, dx if dx else 1),
            start.y() + math.copysign(size, dy if dy else 1),
        )

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.LeftButton or self._current is None:
            return
        if self._shape != "free" and (
            len(self._current.points) < 2
            or (self._current.points[-1] - self._current.points[0]).manhattanLength() < 2
        ):
            self._current = None
            self.update()
            return
        if self._current.points:
            stroke = self._current
            self.strokes.append(stroke)
            self._record(StrokeAdded(stroke))
        self._current = None
        self._notify_canvas_changed()
        event.accept()

    def wheelEvent(self, event) -> None:  # noqa: N802
        delta = event.angleDelta().y()
        if delta:
            bar = self.editor.verticalScrollBar()
            bar.setValue(bar.value() - delta)
            event.accept()
            return
        super().wheelEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.matches(QKeySequence.Undo):
            self.undo()
            return
        if event.matches(QKeySequence.Redo):
            self.redo()
            return
        super().keyPressEvent(event)

    # ------------------------------------------------------------------ 图片
    def add_image(self, name: str, width: float, height: float, x: float, y: float) -> None:
        data = {
            "id": uuid.uuid4().hex,
            "name": name,
            "x": max(0.0, float(x)),
            "y": max(0.0, float(y)),
            "w": max(24.0, float(width)),
            "h": max(24.0, float(height)),
        }
        self.add_object(data)

    def add_file(
        self,
        name: str,
        asset: str = "",
        path: str = "",
        size: int = 0,
        width: float = 280,
        height: float = 76,
        x: float = 0,
        y: float = 0,
    ) -> None:
        data = {
            "id": uuid.uuid4().hex,
            "type": "file",
            "name": name,
            "asset": asset,
            "path": path,
            "size": int(size or 0),
            "ext": Path(name).suffix.lstrip(".").lower(),
            "x": max(0.0, float(x)),
            "y": max(0.0, float(y)),
            "w": max(120.0, float(width)),
            "h": max(48.0, float(height)),
        }
        self.add_object(data)

    def add_text(self, text: str, width: float = 280, height: float = 84, x: float = 0, y: float = 0) -> None:
        data = {
            "id": uuid.uuid4().hex,
            "type": "text",
            "name": "文本标注",
            "text": str(text or "文本标注"),
            "x": max(0.0, float(x)),
            "y": max(0.0, float(y)),
            "w": max(120.0, float(width)),
            "h": max(48.0, float(height)),
        }
        self.add_object(data)

    def edit_text_object(self, item: FloatingTextItem) -> None:
        text, accepted = QInputDialog.getMultiLineText(
            self, "编辑文本标注", "文本内容", str(item.data.get("text") or "")
        )
        if not accepted:
            return
        after = dict(item.data)
        after["text"] = str(text or "").strip()
        if after["text"] == item.data.get("text"):
            return
        self._apply_object_data(item, after)

    def add_object(self, data: dict) -> None:
        index = len(self.objects)
        item = self._append_object(data, emit=False)
        if item is not None:
            self._record(ObjectAdded(data, index))
            self._notify_canvas_changed()

    def add_objects(self, objects: list[dict]) -> None:
        for raw in objects:
            if isinstance(raw, dict) and raw.get("name"):
                self._append_object(raw, emit=False)

    def _create_object(self, data: dict) -> FloatingImageItem | None:
        if str(data.get("type") or "") == "file":
            item = FloatingFileItem(self, data)
            item.changed.connect(self._on_object_changed)
            return item
        if str(data.get("type") or "") == "text":
            item = FloatingTextItem(self, data)
            item.changed.connect(self._on_object_changed)
            return item
        path = ASSET_DIR / str(data["name"])
        image = QImage(str(path))
        if image.isNull():
            return None
        data.setdefault("id", uuid.uuid4().hex)
        item = FloatingImageItem(self, data, image)
        item.changed.connect(self._on_object_changed)
        return item

    def _append_object(self, data: dict, emit: bool) -> FloatingImageItem | None:
        item = self._create_object(data)
        if item is None:
            return None
        self.objects.append(data)
        self.image_items.append(item)
        self.raise_()
        if emit:
            self._notify_canvas_changed()
        return item

    def remove_image_item(self, item: FloatingImageItem) -> None:
        if item.data not in self.objects:
            return
        index = self.objects.index(item.data)
        data = dict(item.data)
        self._history_remove_object(str(data.get("id", "")))
        self._record(ObjectRemoved(data, index))
        self._notify_canvas_changed()

    def _on_object_changed(self) -> None:
        self.raise_()
        self.update()
        self.changed.emit()
        self.stateChanged.emit()

    def clear_all(self) -> None:
        self.strokes.clear()
        self._current = None
        self._undo_stack.clear()
        self._redo_stack.clear()
        for item in self.image_items:
            item.hide()
            item.deleteLater()
        self.image_items.clear()
        self.objects.clear()
        self.update()
        self.stateChanged.emit()
