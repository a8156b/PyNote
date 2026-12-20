"""画布 JSON 的版本化读写。

旧版本里 ``ink`` 可能是笔画数组，``objects`` 可能是图片数组。它们都会在读取时
升级成带 ``v`` 字段的字典；写回时统一使用当前版本，同时保留未来版本里的未知字段。
"""
from __future__ import annotations

import json
from typing import Any

INK_VERSION = 2
OBJECTS_VERSION = 2


def decode_json(raw: Any, default: Any) -> Any:
    if isinstance(raw, (dict, list)):
        return raw
    if not raw:
        return default
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return default


def _number(value: Any, default: float = 0.0) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def normalize_ink(raw: Any) -> tuple[dict, bool]:
    """返回 ``(ink, upgraded)``；upgraded 表示旧格式被转换。"""
    upgraded = False
    if isinstance(raw, list):
        data = {"width": 0, "height": 0, "strokes": raw}
        upgraded = True
    elif isinstance(raw, dict):
        data = dict(raw)
    else:
        data = {"width": 0, "height": 0, "strokes": []}
        upgraded = True

    strokes = data.get("strokes")
    if not isinstance(strokes, list):
        strokes = []
        upgraded = True
    data["strokes"] = [stroke for stroke in strokes if isinstance(stroke, dict)]
    if len(data["strokes"]) != len(strokes):
        upgraded = True

    width = _number(data.get("width"), 0.0)
    height = _number(data.get("height"), 0.0)
    if data.get("width") != width:
        data["width"] = width
    if data.get("height") != height:
        data["height"] = height

    try:
        version = int(data.get("v", 0))
    except (TypeError, ValueError):
        version = 0
    if version != INK_VERSION:
        data["v"] = INK_VERSION
        upgraded = True
    return data, upgraded


def normalize_objects(raw: Any) -> tuple[dict, bool]:
    """返回 ``(objects, upgraded)``；兼容旧的图片数组格式。"""
    upgraded = False
    if isinstance(raw, list):
        data = {"width": 0, "items": raw}
        upgraded = True
    elif isinstance(raw, dict):
        data = dict(raw)
    else:
        data = {"width": 0, "items": []}
        upgraded = True

    items = data.get("items")
    if not isinstance(items, list):
        items = []
        upgraded = True
    clean: list[dict] = []
    for item in items:
        if not isinstance(item, dict) or not item.get("name"):
            upgraded = True
            continue
        entry = dict(item)
        entry["name"] = str(entry["name"])
        entry["x"] = max(0.0, _number(entry.get("x"), 20.0))
        entry["y"] = max(0.0, _number(entry.get("y"), 20.0))
        entry["w"] = max(24.0, _number(entry.get("w"), 120.0))
        entry["h"] = max(24.0, _number(entry.get("h"), 80.0))
        clean.append(entry)
    if len(clean) != len(items):
        upgraded = True
    data["items"] = clean

    width = _number(data.get("width"), 0.0)
    if data.get("width") != width:
        data["width"] = width
    try:
        version = int(data.get("v", 0))
    except (TypeError, ValueError):
        version = 0
    if version != OBJECTS_VERSION:
        data["v"] = OBJECTS_VERSION
        upgraded = True
    return data, upgraded


def encode_ink(width: float, height: float, strokes: list[dict]) -> str:
    return json.dumps(
        {
            "v": INK_VERSION,
            "width": int(width),
            "height": int(height),
            "strokes": strokes,
        },
        ensure_ascii=False,
    )


def encode_objects(width: float, items: list[dict]) -> str:
    return json.dumps(
        {"v": OBJECTS_VERSION, "width": int(width), "items": items},
        ensure_ascii=False,
    )
