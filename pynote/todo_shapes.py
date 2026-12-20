"""待办标识的形状定义，供编辑器、导出和搜索共用。"""
from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class TodoShape:
    key: str
    name: str
    empty: str
    checked: str


SHAPES: tuple[TodoShape, ...] = (
    TodoShape("square", "方块", "\u2610", "\u2611"),   # ☐ ☑
    TodoShape("circle", "圆形", "\u25ef", "\u2b24"),  # ◯ ⬤
    TodoShape("triangle", "三角", "\u25b3", "\u25b2"),  # △ ▲
    TodoShape("diamond", "菱形", "\u25c7", "\u25c6"),  # ◇ ◆
    TodoShape("star", "星形", "\u2606", "\u2605"),    # ☆ ★
)

SHAPE_BY_KEY: dict[str, TodoShape] = {shape.key: shape for shape in SHAPES}

# 字符 -> (形状, 是否已勾选)
MARKERS: dict[str, tuple[TodoShape, bool]] = {}
PAIRS: dict[str, str] = {}
for _shape in SHAPES:
    MARKERS[_shape.empty] = (_shape, False)
    MARKERS[_shape.checked] = (_shape, True)
    PAIRS[_shape.empty] = _shape.checked
    PAIRS[_shape.checked] = _shape.empty

# 兼容旧版本使用的小圆圈
_legacy_circle = SHAPE_BY_KEY["circle"]
MARKERS["\u25cb"] = (_legacy_circle, False)
MARKERS["\u25cf"] = (_legacy_circle, True)
PAIRS["\u25cb"] = "\u25cf"
PAIRS["\u25cf"] = "\u25cb"

EMPTY_MARKERS = {char for char, (_, checked) in MARKERS.items() if not checked}
CHECKED_MARKERS = {char for char, (_, checked) in MARKERS.items() if checked}
ALL_MARKERS = set(MARKERS)


def get_shape(key: str | None) -> TodoShape:
    return SHAPE_BY_KEY.get(key or "", SHAPES[0])


def marker_info(char: str) -> tuple[TodoShape, bool] | None:
    return MARKERS.get(char)


def toggle_marker(char: str) -> str:
    return PAIRS.get(char, char)


def first_marker(text: str) -> str | None:
    if text and text[0] in ALL_MARKERS:
        return text[0]
    return None


def parse_todo_line(text: str) -> tuple[TodoShape, bool, str] | None:
    """解析「标记 + 空格 + 内容」形式的待办行。"""
    if not text:
        return None
    info = MARKERS.get(text[0])
    if info is None:
        return None
    if len(text) > 1 and text[1] not in (" ", "\u00a0", "\t"):
        return None
    return info[0], info[1], text[2:] if len(text) > 1 else ""
