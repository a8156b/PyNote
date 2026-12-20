"""资源文件的轻量元数据读取（不依赖 Qt）。"""
from __future__ import annotations

import hashlib
import mimetypes
import struct
from pathlib import Path


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 256), b""):
            digest.update(chunk)
    return digest.hexdigest()


def guess_mime(path: Path) -> str:
    return mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def image_dimensions(path: Path) -> tuple[int | None, int | None]:
    """读取常见图片格式的宽高；失败时返回 (None, None)。"""
    try:
        with path.open("rb") as handle:
            head = handle.read(32)
            if head.startswith(b"\x89PNG\r\n\x1a\n") and len(head) >= 24:
                width, height = struct.unpack(">II", head[16:24])
                return int(width), int(height)
            if head[:6] in (b"GIF87a", b"GIF89a") and len(head) >= 10:
                width, height = struct.unpack("<HH", head[6:10])
                return int(width), int(height)
            if head.startswith(b"\xff\xd8"):
                handle.seek(2)
                while True:
                    byte = handle.read(1)
                    if not byte:
                        break
                    if byte != b"\xff":
                        continue
                    marker = handle.read(1)
                    while marker == b"\xff":
                        marker = handle.read(1)
                    if not marker:
                        break
                    if marker[0] in (0xD8, 0xD9):
                        continue
                    length_data = handle.read(2)
                    if len(length_data) != 2:
                        break
                    length = struct.unpack(">H", length_data)[0]
                    if length < 2:
                        break
                    if 0xC0 <= marker[0] <= 0xC3 or 0xC5 <= marker[0] <= 0xC7 or 0xC9 <= marker[0] <= 0xCB:
                        data = handle.read(5)
                        if len(data) < 5:
                            break
                        height, width = struct.unpack(">HH", data[1:5])
                        return int(width), int(height)
                    handle.seek(length - 2, 1)
    except (OSError, struct.error):
        pass
    return None, None
