"""应用配置：名称、数据目录、常量。"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

APP_NAME = "PyNote"
APP_VERSION = "1.7.0"
ORG_NAME = "PyNote"

# 分区颜色（接近 OneNote 的分区色）
SECTION_COLORS = [
    "#7719aa",  # 紫
    "#0f7b6c",  # 青绿
    "#c2410c",  # 砖橙
    "#1d4ed8",  # 蓝
    "#b91c1c",  # 红
    "#a16207",  # 金
    "#4d7c0f",  # 橄榄
    "#be185d",  # 玫红
    "#475569",  # 石板灰
    "#7c3aed",  # 靛紫
]

SECTION_COLOR_NAMES = {
    "#7719aa": "紫色",
    "#0f7b6c": "青绿",
    "#c2410c": "砖橙",
    "#1d4ed8": "蓝色",
    "#b91c1c": "红色",
    "#a16207": "金色",
    "#4d7c0f": "橄榄",
    "#be185d": "玫红",
    "#475569": "石板灰",
    "#7c3aed": "靛紫",
}

# 程序所在目录（便携版的数据目录会放在这里）
if getattr(sys, "frozen", False):
    APP_DIR = Path(sys.executable).resolve().parent
    BUNDLE_DIR = Path(getattr(sys, "_MEIPASS", APP_DIR))
else:
    BUNDLE_DIR = Path(__file__).resolve().parent.parent
    APP_DIR = BUNDLE_DIR

ICON_PATH = BUNDLE_DIR / "assets" / "pynote.ico"


def _probe_dir(path: Path) -> bool:
    """真正写一个文件，确认目录可用，而不只是存在。"""
    try:
        path.mkdir(parents=True, exist_ok=True)
        probe = path / ".pynote-write-test"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _data_root() -> tuple[Path, str, bool]:
    """按优先级选择一个可写的数据目录，并返回来源说明。

    正常情况使用 %APPDATA%\\PyNote；如果漫游配置目录被策略或权限限制，
    依次退到本地应用数据、程序目录下的 data、临时目录。
    """
    override = os.environ.get("PYNOTE_DATA_DIR")
    candidates: list[tuple[Path, str, bool]] = []
    if override:
        candidates.append((Path(override).expanduser(), "环境变量 PYNOTE_DATA_DIR", False))

    appdata = os.environ.get("APPDATA")
    if appdata:
        candidates.append((Path(appdata) / APP_NAME, "用户配置目录 %APPDATA%", False))

    localappdata = os.environ.get("LOCALAPPDATA")
    if localappdata:
        candidates.append((Path(localappdata) / APP_NAME / "data", "本地应用数据 %LOCALAPPDATA%", True))

    candidates.append((APP_DIR / "data", "程序目录（便携模式）", True))
    candidates.append((Path(tempfile.gettempdir()) / APP_NAME, "系统临时目录", True))

    for path, source, is_fallback in candidates:
        if _probe_dir(path):
            return path, source, is_fallback

    # 所有位置都不可写时仍然返回首选路径，让上层给出明确错误。
    return candidates[0][0], candidates[0][1], True


DATA_DIR, DATA_DIR_SOURCE, DATA_DIR_FALLBACK = _data_root()
ASSET_DIR = DATA_DIR / "assets"
BACKUP_DIR = DATA_DIR / "backups"
DB_PATH = DATA_DIR / "notes.db"


def ensure_dirs() -> None:
    for path in (DATA_DIR, ASSET_DIR, BACKUP_DIR):
        path.mkdir(parents=True, exist_ok=True)
