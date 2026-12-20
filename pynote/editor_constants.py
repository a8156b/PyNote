"""编辑器共用的字号、样式和颜色常量。"""
from __future__ import annotations

from .theme import MONO_FONT

BODY_PT = 11.0
MAX_IMAGE_W = 640
MAX_IMAGE_H = 760

TEXT_COLORS = [
    ("自动", None),
    ("紫色", "#7719aa"),
    ("红色", "#c0392b"),
    ("橙色", "#d9730d"),
    ("绿色", "#0f7b6c"),
    ("蓝色", "#1d4ed8"),
    ("灰色", "#7d766e"),
    ("黑色", "#111111"),
]

HIGHLIGHTS = [
    ("无高亮", None),
    ("黄色", "#fff2a8"),
    ("绿色", "#c9f0d5"),
    ("蓝色", "#cfe3ff"),
    ("粉色", "#ffd6e7"),
    ("橙色", "#ffe0bd"),
    ("紫色", "#e8d9f7"),
]

STYLES = {
    "正文": dict(size=11.0, bold=False, italic=False, before=0, after=6, indent=0, family=None),
    "标题 1": dict(size=20.0, bold=True, italic=False, before=16, after=8, indent=0, family=None),
    "标题 2": dict(size=15.5, bold=True, italic=False, before=13, after=6, indent=0, family=None),
    "标题 3": dict(size=13.0, bold=True, italic=False, before=10, after=4, indent=0, family=None),
    "引用": dict(size=11.0, bold=False, italic=True, before=4, after=6, indent=14, family=None),
    "代码": dict(size=10.0, bold=False, italic=False, before=4, after=6, indent=10, family=MONO_FONT),
}


