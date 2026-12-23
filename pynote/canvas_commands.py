"""画布命令：墨迹和浮动图片共用的撤销/重做栈。"""
from __future__ import annotations

import copy
from typing import Any


class CanvasCommand:
    def undo(self, overlay) -> None:
        raise NotImplementedError

    def redo(self, overlay) -> None:
        raise NotImplementedError


class StrokeAdded(CanvasCommand):
    def __init__(self, stroke) -> None:
        self.stroke = stroke

    def undo(self, overlay) -> None:
        overlay._history_remove_stroke(self.stroke)

    def redo(self, overlay) -> None:
        overlay._history_add_stroke(self.stroke)


class StrokesCleared(CanvasCommand):
    def __init__(self, strokes: list) -> None:
        self.strokes = list(strokes)

    def undo(self, overlay) -> None:
        overlay._history_set_strokes(self.strokes)

    def redo(self, overlay) -> None:
        overlay._history_set_strokes([])


class StrokesReplaced(CanvasCommand):
    """替换墨迹列表（框选删除/移动后用于撤销重做）。"""

    def __init__(self, before: list, after: list) -> None:
        self.before = copy.deepcopy(before)
        self.after = copy.deepcopy(after)

    def undo(self, overlay) -> None:
        overlay._history_set_strokes(self.before)

    def redo(self, overlay) -> None:
        overlay._history_set_strokes(self.after)


class ObjectAdded(CanvasCommand):
    def __init__(self, data: dict, index: int) -> None:
        self.data = copy.deepcopy(data)
        self.index = int(index)

    def undo(self, overlay) -> None:
        overlay._history_remove_object(str(self.data.get("id", "")))

    def redo(self, overlay) -> None:
        overlay._history_insert_object(copy.deepcopy(self.data), self.index)


class ObjectRemoved(CanvasCommand):
    def __init__(self, data: dict, index: int) -> None:
        self.data = copy.deepcopy(data)
        self.index = int(index)

    def undo(self, overlay) -> None:
        overlay._history_insert_object(copy.deepcopy(self.data), self.index)

    def redo(self, overlay) -> None:
        overlay._history_remove_object(str(self.data.get("id", "")))


class ObjectGeometry(CanvasCommand):
    def __init__(self, object_id: str, before: tuple[float, float, float, float],
                 after: tuple[float, float, float, float]) -> None:
        self.object_id = str(object_id)
        self.before = tuple(float(value) for value in before)
        self.after = tuple(float(value) for value in after)

    def undo(self, overlay) -> None:
        overlay._history_set_object_geometry(self.object_id, self.before)

    def redo(self, overlay) -> None:
        overlay._history_set_object_geometry(self.object_id, self.after)


class ObjectDataChanged(CanvasCommand):
    def __init__(self, object_id: str, before: dict, after: dict) -> None:
        self.object_id = str(object_id)
        self.before = copy.deepcopy(before)
        self.after = copy.deepcopy(after)

    def undo(self, overlay) -> None:
        overlay._history_replace_object_data(self.object_id, self.before)

    def redo(self, overlay) -> None:
        overlay._history_replace_object_data(self.object_id, self.after)


class ObjectOrderChanged(CanvasCommand):
    def __init__(self, object_id: str, before_index: int, after_index: int) -> None:
        self.object_id = str(object_id)
        self.before_index = int(before_index)
        self.after_index = int(after_index)

    def undo(self, overlay) -> None:
        overlay._history_move_object(self.object_id, self.before_index)

    def redo(self, overlay) -> None:
        overlay._history_move_object(self.object_id, self.after_index)


def geometry_of(data: dict) -> tuple[float, float, float, float]:
    return (
        float(data.get("x", 0.0)),
        float(data.get("y", 0.0)),
        float(data.get("w", 100.0)),
        float(data.get("h", 100.0)),
    )
