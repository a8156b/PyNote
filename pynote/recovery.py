"""崩溃恢复 journal：编辑器未保存内容在异常退出后保留到下次启动。"""
from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from . import asset_codec


class RecoveryJournal:
    def __init__(self, directory: Path | str) -> None:
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=True)

    def _path(self, page_id: int) -> Path:
        return self.directory / f"page-{int(page_id)}.json"

    def write(self, page_id: int, payload: dict) -> None:
        data = dict(payload)
        data["page_id"] = int(page_id)
        data["saved_at"] = time.time()
        target = self._path(page_id)
        temporary = target.with_suffix(".tmp")
        raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
        if asset_codec.has_key():
            asset_codec.write_bytes(temporary, raw)
        else:
            temporary.write_bytes(raw)
        temporary.replace(target)

    def clear(self, page_id: int) -> None:
        try:
            self._path(page_id).unlink(missing_ok=True)
        except OSError:
            pass

    def pending(self) -> list[dict]:
        entries = []
        for path in sorted(self.directory.glob("page-*.json")):
            try:
                raw = path.read_bytes()
                if raw.startswith(asset_codec.MAGIC):
                    raw = asset_codec.read_bytes(path)
                data = json.loads(raw.decode("utf-8"))
            except Exception:
                continue
            if not isinstance(data, dict):
                continue
            page_id = data.get("page_id")
            if not isinstance(page_id, int):
                continue
            saved_at = float(data.get("saved_at") or 0)
            data["saved_time"] = datetime.fromtimestamp(saved_at) if saved_at else None
            entries.append(data)
        return entries

    def clear_all(self) -> None:
        for path in self.directory.glob("page-*.json"):
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
