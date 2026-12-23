"""页面画布层：每页独立的墨迹层，以及可拖动/缩放的浮动图片对象。"""
from __future__ import annotations

import math
import copy
import uuid
from pathlib import Path

from PySide6.QtCore import QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QPolygonF, QTransform
from PySide6.QtWidgets import QDialog, QInputDialog, QMenu, QWidget

from . import asset_codec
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
    StrokesReplaced,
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
        self._group_starts: list[tuple[object, tuple[float, float, float, float]]] = []
        self._press_global = QPointF()
        self._start = (0.0, 0.0, 0.0, 0.0)
        self._moved = False
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setToolTip("拖动移动图片 · 右下角拖动缩放 · Ctrl+点击多选 · Delete 删除")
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
        if event.modifiers() & Qt.ControlModifier:
            self.overlay.select_object(self, additive=True)
            self.setFocus()
            event.accept()
            return
        if not self.overlay.is_object_selected(self):
            self.overlay.select_object(self, additive=False)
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
        targets = self.overlay.selected_object_items(self)
        self._group_starts = [
            (target, geometry_of(target.data))
            for target in targets
            if target is not self
        ]
        if self._on_handle(event.position().toPoint()):
            self._resizing = True
            self._dragging = False
            self._group_starts = []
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
            for target, start in self._group_starts:
                if target.data.get("lock_position"):
                    continue
                start_x, start_y, start_w, start_h = start
                max_target_x = max(0.0, viewport.width() - start_w)
                max_target_y = max(0.0, doc_height - start_h)
                target.data["x"] = max(0.0, min(max_target_x, start_x + delta.x()))
                target.data["y"] = max(0.0, min(max_target_y, start_y + delta.y()))
                target.sync_position()
                target.update()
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
                for target, start in self._group_starts:
                    if target.data.get("lock_position"):
                        continue
                    after = geometry_of(target.data)
                    if after != tuple(float(value) for value in start):
                        self.overlay.record_object_geometry(target.data, start, after)
                        target.changed.emit()
            self._group_starts = []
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
        if not self.overlay.is_object_selected(self):
            self._selected = False
        self.update()
        super().focusOutEvent(event)

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.overlay.delete_image_items(self)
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
        if not self.overlay.is_object_selected(self):
            self.overlay.select_object(self)
        menu = QMenu(self)
        if str(self.data.get("type") or "") != "file":
            menu.addAction("顺时针旋转 90°", lambda: self.overlay.rotate_image_items(self, 90))
            menu.addAction("旋转 180°", lambda: self.overlay.rotate_image_items(self, 180))
            menu.addAction("水平翻转", lambda: self.overlay.flip_image_items(self, True))
            menu.addAction("垂直翻转", lambda: self.overlay.flip_image_items(self, False))
            menu.addAction("裁剪…", lambda: self.overlay.crop_image_items(self))
            menu.addSeparator()
            aspect = menu.addAction("锁定比例")
            aspect.setCheckable(True)
            aspect.setChecked(bool(self.data.get("lock_aspect", True)))
            aspect.triggered.connect(
                lambda checked: self.overlay.set_object_lock_for(self, "lock_aspect", checked)
            )
        position = menu.addAction("锁定位置")
        position.setCheckable(True)
        position.setChecked(bool(self.data.get("lock_position", False)))
        position.triggered.connect(
            lambda checked: self.overlay.set_object_lock_for(self, "lock_position", checked)
        )
        menu.addSeparator()
        menu.addAction("置于顶层", lambda: self.overlay.bring_objects_to_front(self))
        menu.addAction("置于底层", lambda: self.overlay.send_objects_to_back(self))
        align_menu = menu.addMenu("对齐页面")
        for label, edge in (
            ("左对齐", "left"),
            ("水平居中", "center"),
            ("右对齐", "right"),
            ("顶对齐", "top"),
            ("垂直居中", "middle"),
            ("底对齐", "bottom"),
        ):
            align_menu.addAction(label, lambda _=False, value=edge: self.overlay.align_objects(self, value))
        menu.addSeparator()
        delete = menu.addAction("删除图片")
        delete.triggered.connect(lambda: self.overlay.delete_image_items(self))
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
        if not self.overlay.is_object_selected(self):
            self.overlay.select_object(self)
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
        if not self.overlay.is_object_selected(self):
            self.overlay.select_object(self)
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
        self._selected_object_ids: set[str] = set()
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
        self._selected_strokes: list[Stroke] = []
        self._selecting = False
        self._lasso_points: list[QPointF] = []
        self._moving_selection = False
        self._move_start = QPointF()
        self._move_delta = QPointF()
        self._move_pairs: list[tuple[Stroke, list[QPointF]]] = []
        self._move_before: list[Stroke] = []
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
        else:
            self.clear_stroke_selection()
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

    # -------------------------------------------------------- 对象多选
    def is_object_selected(self, item: "FloatingImageItem") -> bool:
        return str(item.data.get("id", "")) in self._selected_object_ids

    def select_object(self, item: "FloatingImageItem", additive: bool = False) -> None:
        object_id = str(item.data.get("id", ""))
        if additive:
            if object_id in self._selected_object_ids:
                self._selected_object_ids.discard(object_id)
            else:
                self._selected_object_ids.add(object_id)
        else:
            self._selected_object_ids = {object_id}
        for widget in self.image_items:
            widget._selected = str(widget.data.get("id", "")) in self._selected_object_ids
            widget.update()

    def clear_object_selection(self) -> None:
        self._selected_object_ids.clear()
        for widget in self.image_items:
            widget._selected = False
            widget.update()

    def selected_object_items(self, item: "FloatingImageItem") -> list["FloatingImageItem"]:
        if not self.is_object_selected(item):
            return [item]
        selected = [
            widget
            for widget in self.image_items
            if str(widget.data.get("id", "")) in self._selected_object_ids
        ]
        return selected or [item]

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
        self.clear_stroke_selection()
        self.update()

    # -------------------------------------------------------- 墨迹选择/移动
    def clear_stroke_selection(self) -> None:
        self._selected_strokes.clear()
        self._moving_selection = False
        self._selecting = False
        self._lasso_points.clear()

    def stroke_selection_bounds(self) -> QRectF:
        if not self._selected_strokes:
            return QRectF()
        points = [point for stroke in self._selected_strokes for point in stroke.points]
        if not points:
            return QRectF()
        xs = [point.x() for point in points]
        ys = [point.y() for point in points]
        return QRectF(min(xs) - 6, min(ys) - 6, max(xs) - min(xs) + 12, max(ys) - min(ys) + 12)

    def delete_selected_strokes(self) -> None:
        if not self._selected_strokes:
            return
        selected = set(id(stroke) for stroke in self._selected_strokes)
        before = copy.deepcopy(self.strokes)
        after = [stroke for stroke in self.strokes if id(stroke) not in selected]
        self.strokes[:] = after
        self.clear_stroke_selection()
        self._record(StrokesReplaced(before, after))
        self._notify_canvas_changed()

    def _lasso_contains(self, point: QPointF) -> bool:
        polygon = QPolygonF(self._lasso_points)
        return polygon.containsPoint(point, Qt.OddEvenFill)

    def _finish_lasso(self) -> None:
        if len(self._lasso_points) >= 3:
            self._selected_strokes = [
                stroke
                for stroke in self.strokes
                if any(self._lasso_contains(point) for point in stroke.points)
            ]
        else:
            self._selected_strokes = []
        self._selecting = False
        self._lasso_points.clear()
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
        self._selected_object_ids.discard(str(object_id))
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
                        image = asset_codec.load_image(str(existing.get("name") or ""))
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
        name = f"{uuid.uuid4().hex}.png"
        if not asset_codec.save_image(name, image):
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
        self._crop_item_pixels(item, left, top, width, height)

    def _crop_item_pixels(self, item: FloatingImageItem, left: int, top: int, width: int, height: int) -> None:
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

    def rotate_image_items(self, item: FloatingImageItem, degrees: int) -> None:
        for target in self.selected_object_items(item):
            self.rotate_image_item(target, degrees)

    def flip_image_items(self, item: FloatingImageItem, horizontal: bool) -> None:
        for target in self.selected_object_items(item):
            self.flip_image_item(target, horizontal)

    def crop_image_items(self, item: FloatingImageItem) -> None:
        targets = [
            target
            for target in self.selected_object_items(item)
            if str(target.data.get("type") or "") != "file"
            and str(target.data.get("type") or "") != "text"
            and not target.image.isNull()
        ]
        if not targets:
            return
        first = targets[0]
        dialog = CropDialog(self, first.image.width(), first.image.height())
        if dialog.exec() != QDialog.Accepted:
            return
        left, top, width, height = dialog.value()
        base_w = max(1, first.image.width())
        base_h = max(1, first.image.height())
        ratios = (left / base_w, top / base_h, width / base_w, height / base_h)
        for target in targets:
            image_w, image_h = target.image.width(), target.image.height()
            cut_left = min(image_w - 1, round(ratios[0] * image_w))
            cut_top = min(image_h - 1, round(ratios[1] * image_h))
            cut_width = max(1, min(image_w - cut_left, round(ratios[2] * image_w)))
            cut_height = max(1, min(image_h - cut_top, round(ratios[3] * image_h)))
            self._crop_item_pixels(target, cut_left, cut_top, cut_width, cut_height)

    def set_object_lock_for(self, item: FloatingImageItem, key: str, locked: bool) -> None:
        for target in self.selected_object_items(item):
            self.set_object_lock(target, key, locked)

    def bring_objects_to_front(self, item: FloatingImageItem) -> None:
        for target in self.selected_object_items(item):
            self.bring_object_to_front(target)

    def send_objects_to_back(self, item: FloatingImageItem) -> None:
        for target in reversed(self.selected_object_items(item)):
            self.send_object_to_back(target)

    def align_objects(self, item: FloatingImageItem, edge: str) -> None:
        for target in self.selected_object_items(item):
            self.align_object(target, edge)

    def delete_image_items(self, item: FloatingImageItem) -> None:
        for target in list(self.selected_object_items(item)):
            self.remove_image_item(target)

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
        if not self.strokes and self._current is None and not self._selecting:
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
        if self._selected_strokes:
            bounds = self.stroke_selection_bounds()
            painter.setPen(QPen(QColor(self.theme.c["accent"]), 1.5, Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            painter.drawRoundedRect(bounds, 4, 4)
        if self._selecting and len(self._lasso_points) > 1:
            painter.setPen(QPen(QColor(self.theme.c["accent"]), 1.5, Qt.DashLine))
            painter.setBrush(Qt.NoBrush)
            polygon = QPolygonF(self._lasso_points)
            if len(self._lasso_points) >= 3:
                painter.drawPolygon(polygon)
            else:
                painter.drawPolyline(polygon)
        painter.end()
        screen = QPainter(self)
        screen.drawImage(0, 0, image)
        screen.end()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if not self._active or event.button() != Qt.LeftButton:
            return
        scroll_x, scroll_y = self.scroll_offset()
        point = QPointF(event.position().x() + scroll_x, event.position().y() + scroll_y)
        if event.modifiers() & Qt.ControlModifier:
            self._current = None
            self._selecting = True
            self._selected_strokes.clear()
            self._lasso_points = [point]
            self.update()
            event.accept()
            return
        if self._selected_strokes and self.stroke_selection_bounds().contains(point):
            self._moving_selection = True
            self._move_start = point
            self._move_delta = QPointF()
            self._move_before = copy.deepcopy(self.strokes)
            self._move_pairs = [
                (stroke, [QPointF(p) for p in stroke.points])
                for stroke in self._selected_strokes
            ]
            event.accept()
            return
        if self._selected_strokes:
            self.clear_stroke_selection()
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
        if self._selecting and self._active and (event.buttons() & Qt.LeftButton):
            scroll_x, scroll_y = self.scroll_offset()
            point = QPointF(event.position().x() + scroll_x, event.position().y() + scroll_y)
            if not self._lasso_points or (point - self._lasso_points[-1]).manhattanLength() > 0.8:
                self._lasso_points.append(point)
            self.update()
            event.accept()
            return
        if self._moving_selection and self._active and (event.buttons() & Qt.LeftButton):
            scroll_x, scroll_y = self.scroll_offset()
            point = QPointF(event.position().x() + scroll_x, event.position().y() + scroll_y)
            delta = point - self._move_start
            self._move_delta = delta
            for stroke, original in self._move_pairs:
                stroke.points = [QPointF(p.x() + delta.x(), p.y() + delta.y()) for p in original]
            self.update()
            event.accept()
            return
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
        if event.button() != Qt.LeftButton:
            return
        if self._selecting:
            self._finish_lasso()
            event.accept()
            return
        if self._moving_selection:
            self._moving_selection = False
            if self._move_delta.manhattanLength() > 0.5:
                self._selected_strokes = [
                    stroke
                    for stroke in self.strokes
                    if any(stroke is pair[0] for pair in self._move_pairs)
                ]
                self._record(StrokesReplaced(self._move_before, copy.deepcopy(self.strokes)))
                self._notify_canvas_changed()
            self._move_pairs = []
            self._move_before = []
            event.accept()
            return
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
        if self._selected_strokes and event.key() in (Qt.Key_Delete, Qt.Key_Backspace):
            self.delete_selected_strokes()
            event.accept()
            return
        if self._selected_strokes and event.key() == Qt.Key_Escape:
            self.clear_stroke_selection()
            self.update()
            event.accept()
            return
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
        image = asset_codec.load_image(str(data["name"]))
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
        self.clear_stroke_selection()
        self.clear_object_selection()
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
