"""资源文件加密：密码开启后，assets 目录中的图片/附件以 AES-GCM 加密保存。"""
from __future__ import annotations

import base64
import os
import tempfile
from pathlib import Path

from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QImage

from .config import ASSET_DIR

MAGIC = b"PyNoteEnc1\0"
_key: bytes | None = None
_materialized: list[Path] = []


def derive_key(password: str, salt: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

    return PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=32,
        salt=salt,
        iterations=310_000,
    ).derive(password.encode("utf-8"))


def new_salt() -> bytes:
    return os.urandom(16)


def set_key(key: bytes | None) -> None:
    global _key
    _key = key


def has_key() -> bool:
    return _key is not None


def _encrypt(data: bytes) -> bytes:
    if _key is None:
        return data
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = os.urandom(12)
    return MAGIC + nonce + AESGCM(_key).encrypt(nonce, data, None)


def _decrypt(data: bytes) -> bytes:
    if not data.startswith(MAGIC):
        return data
    if _key is None:
        raise ValueError("资源已加密，需要解锁")
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    nonce = data[len(MAGIC):len(MAGIC) + 12]
    return AESGCM(_key).decrypt(nonce, data[len(MAGIC) + 12:], None)


def read_bytes(path: Path | str) -> bytes:
    return _decrypt(Path(path).read_bytes())


def write_bytes(path: Path | str, data: bytes) -> None:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.write_bytes(_encrypt(data))
    temp.replace(target)


def load_image(name: str, asset_dir: Path | str = ASSET_DIR) -> QImage:
    path = Path(asset_dir) / name
    if not path.is_file():
        return QImage()
    try:
        data = read_bytes(path)
    except (OSError, ValueError):
        return QImage()
    image = QImage()
    image.loadFromData(data)
    return image


def save_image(name: str, image: QImage, asset_dir: Path | str = ASSET_DIR) -> bool:
    if image.isNull():
        return False
    buffer = QBuffer()
    buffer.open(QIODevice.WriteOnly)
    if not image.save(buffer, "PNG"):
        return False
    try:
        write_bytes(Path(asset_dir) / name, bytes(buffer.data()))
    except OSError:
        return False
    finally:
        buffer.close()
    return True


def copy_file(source: Path | str, name: str, asset_dir: Path | str = ASSET_DIR) -> None:
    write_bytes(Path(asset_dir) / name, Path(source).read_bytes())


def image_dimensions(data: bytes) -> tuple[int | None, int | None]:
    image = QImage.fromData(data)
    if image.isNull():
        return None, None
    return image.width(), image.height()


def materialize(name: str, asset_dir: Path | str = ASSET_DIR) -> Path:
    """把加密资源解密到临时文件，供系统默认程序打开。"""
    path = Path(asset_dir) / name
    if not path.is_file():
        return path
    data = path.read_bytes()
    if not data.startswith(MAGIC):
        return path
    directory = Path(tempfile.gettempdir()) / "PyNote-open"
    directory.mkdir(parents=True, exist_ok=True)
    suffix = Path(name).suffix
    target = directory / f"{os.urandom(8).hex()}{suffix}"
    target.write_bytes(_decrypt(data))
    _materialized.append(target)
    return target


def decrypt_file_in_place(path: Path | str) -> None:
    target = Path(path)
    data = target.read_bytes()
    if not data.startswith(MAGIC):
        return
    plain = _decrypt(data)
    temp = target.with_name(target.name + ".plain-tmp")
    temp.write_bytes(plain)
    temp.replace(target)


def cleanup_materialized() -> None:
    while _materialized:
        path = _materialized.pop()
        try:
            path.unlink(missing_ok=True)
        except OSError:
            pass
