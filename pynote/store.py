"""SQLite 数据层：笔记本 / 分区 / 页面 / 标签 / 模板。

所有内容保存在本地数据库里，页面正文以 HTML 存储。数据库结构由
``migrations.py`` 按版本升级，启动时不会再用临时 ALTER TABLE 猜字段。
"""
from __future__ import annotations

import json
import hashlib
import base64
import re
import sqlite3
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Iterable

from .asset_utils import guess_mime
from . import asset_codec
from .canvas_data import decode_json, normalize_objects
from .config import ASSET_DIR, BACKUP_DIR, DATA_DIR, DB_PATH, SECTION_COLORS, ensure_dirs
from .migrations import SCHEMA_VERSION, has_fts5, migrate
from .templates import BUILTIN_TEMPLATES
from .todo_shapes import parse_todo_line
from .utils import html_to_text, now_str, parse_dt

TAG_COLORS = (
    "#7719aa",
    "#0f7b6c",
    "#c2410c",
    "#1d4ed8",
    "#b91c1c",
    "#a16207",
    "#4d7c0f",
    "#be185d",
    "#475569",
    "#7c3aed",
)

_ASSET_RE = re.compile(r"asset:([^\"'\\s<>)]+)")

_TAGS_SUBQUERY = """(SELECT group_concat(t.name, ', ')
                       FROM page_tags pt JOIN tags t ON t.id = pt.tag_id
                      WHERE pt.page_id = p.id) AS tags"""


class StoreLockedError(RuntimeError):
    """数据库已加密，需要正确密码才能打开。"""


def database_is_encrypted(path: Path | str) -> bool:
    target = Path(path)
    if not target.exists() or target.stat().st_size == 0:
        return False
    try:
        return target.read_bytes()[:16] != b"SQLite format 3\x00"
    except OSError:
        return False


class Store:
    def __init__(
        self,
        db_path: Path | str = DB_PATH,
        backup_dir: Path | str = BACKUP_DIR,
        asset_dir: Path | str = ASSET_DIR,
        password: str | None = None,
    ) -> None:
        ensure_dirs()
        self.db_path = Path(db_path)
        self.backup_dir = Path(backup_dir)
        self.asset_dir = Path(asset_dir)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.backup_dir.mkdir(parents=True, exist_ok=True)
        self.asset_dir.mkdir(parents=True, exist_ok=True)
        encrypted = database_is_encrypted(self.db_path)
        self.password: str | None = None
        self._asset_key: bytes | None = None
        if encrypted and not password:
            raise StoreLockedError("数据库已加密，请输入访问密码")
        if encrypted and password:
            self.conn = self._sqlcipher_connection(self.db_path, password)
            self.password = str(password)
        else:
            self.conn = sqlite3.connect(self.db_path)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys = ON")
            self.conn.execute("PRAGMA journal_mode = WAL")
        try:
            self.conn.execute("PRAGMA cache_size = -20000")
            self.conn.execute("PRAGMA temp_store = MEMORY")
        except Exception:
            pass
        try:
            self.migrated_from = migrate(self.conn, self.db_path, self.backup_dir)
        except Exception:
            self.conn.close()
            raise
        self.schema_version = SCHEMA_VERSION
        self._fts_available = has_fts5(self.conn)
        self.conn.commit()
        self._apply_asset_key()
        self.ensure_templates()
        self.backup()
        self.sync_assets()

    # ------------------------------------------------------------------ 基础
    def close(self) -> None:
        try:
            self.conn.commit()
            self.conn.close()
        except Exception:
            pass
        self._asset_key = None
        asset_codec.set_key(None)
        asset_codec.cleanup_materialized()

    @staticmethod
    def _sqlcipher_connection(path: Path | str, password: str, verify: bool = True):
        from sqlcipher3 import dbapi2 as sqlcipher

        conn = sqlcipher.connect(str(path))
        escaped = str(password).replace("'", "''")
        conn.execute(f"PRAGMA key = '{escaped}'")
        conn.row_factory = sqlcipher.Row
        if verify:
            try:
                conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
            except Exception as error:
                conn.close()
                raise StoreLockedError("访问密码错误") from error
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA journal_mode = WAL")
        try:
            conn.execute("PRAGMA cache_size = -20000")
            conn.execute("PRAGMA temp_store = MEMORY")
        except Exception:
            pass
        return conn

    def _new_backup_connection(self, path: Path):
        if self.password:
            return self._sqlcipher_connection(path, self.password, verify=False)
        return sqlite3.connect(path)

    def _apply_asset_key(self) -> None:
        self._asset_key = None
        if self.password:
            row = self._one("SELECT value FROM schema_meta WHERE key = 'asset_salt'")
            if row and row.get("value"):
                try:
                    self._asset_key = asset_codec.derive_key(
                        self.password, base64.b64decode(row["value"])
                    )
                except Exception:
                    self._asset_key = None
        asset_codec.set_key(self._asset_key)

    def enable_encryption(self, password: str) -> None:
        if self.password:
            raise ValueError("数据库已经加密")
        if not str(password or "").strip():
            raise ValueError("访问密码不能为空")
        password = str(password)
        self.conn.commit()
        try:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except sqlite3.Error:
            pass
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        safety = self.backup_dir / f"notes-pre-encryption-{stamp}.db"
        destination = sqlite3.connect(safety)
        try:
            self.conn.backup(destination)
        finally:
            destination.close()

        temporary = self.db_path.with_name(self.db_path.name + ".enc-tmp")
        temporary.unlink(missing_ok=True)
        from sqlcipher3 import dbapi2 as sqlcipher

        source = sqlcipher.connect(str(self.db_path))
        try:
            source.execute(
                "ATTACH DATABASE ? AS encrypted KEY ?",
                (str(temporary), password),
            )
            source.execute("SELECT sqlcipher_export('encrypted')")
            source.commit()
            source.execute("DETACH DATABASE encrypted")
        finally:
            source.close()
        self.conn.close()
        for suffix in ("", "-wal", "-shm"):
            self.db_path.with_name(self.db_path.name + suffix).unlink(missing_ok=True)
        temporary.replace(self.db_path)
        self.password = password
        self.conn = self._sqlcipher_connection(self.db_path, password)
        salt = asset_codec.new_salt()
        self._exec(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES('asset_salt', ?)",
            (base64.b64encode(salt).decode("ascii"),),
        )
        self._asset_key = asset_codec.derive_key(password, salt)
        asset_codec.set_key(self._asset_key)
        for path in sorted(self.asset_dir.glob("*")):
            if path.is_file() and not path.name.endswith(".tmp"):
                data = path.read_bytes()
                if not data.startswith(asset_codec.MAGIC):
                    asset_codec.write_bytes(path, data)
        recovery_dir = DATA_DIR / "recovery"
        if recovery_dir.exists():
            for path in recovery_dir.glob("page-*.json"):
                if path.is_file():
                    data = path.read_bytes()
                    if not data.startswith(asset_codec.MAGIC):
                        asset_codec.write_bytes(path, data)

    def disable_encryption(self) -> None:
        if not self.password:
            raise ValueError("数据库没有加密")
        self.conn.commit()
        try:
            self.conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        except Exception:
            pass
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        safety = self.backup_dir / f"notes-pre-decryption-{stamp}.db"
        destination = self._new_backup_connection(safety)
        try:
            self.conn.backup(destination)
        finally:
            destination.close()
        temporary = self.db_path.with_name(self.db_path.name + ".dec-tmp")
        temporary.unlink(missing_ok=True)
        self.conn.execute(
            "ATTACH DATABASE ? AS plaintext KEY ''",
            (str(temporary),),
        )
        self.conn.execute("SELECT sqlcipher_export('plaintext')")
        self.conn.commit()
        self.conn.execute("DETACH DATABASE plaintext")
        self.conn.close()
        for suffix in ("", "-wal", "-shm"):
            self.db_path.with_name(self.db_path.name + suffix).unlink(missing_ok=True)
        temporary.replace(self.db_path)
        self.conn = sqlite3.connect(self.db_path)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.execute("PRAGMA journal_mode = WAL")
        self.password = None
        self._exec("DELETE FROM schema_meta WHERE key = 'asset_salt'")
        for path in sorted(self.asset_dir.glob("*")):
            if path.is_file() and not path.name.endswith(".tmp"):
                asset_codec.decrypt_file_in_place(path)
        recovery_dir = DATA_DIR / "recovery"
        if recovery_dir.exists():
            for path in recovery_dir.glob("page-*.json"):
                if path.is_file():
                    asset_codec.decrypt_file_in_place(path)
        self._asset_key = None
        asset_codec.set_key(None)

    def _all(self, sql: str, args: Iterable = ()) -> list[dict]:
        return [dict(row) for row in self.conn.execute(sql, tuple(args)).fetchall()]

    def _one(self, sql: str, args: Iterable = ()) -> dict | None:
        row = self.conn.execute(sql, tuple(args)).fetchone()
        return dict(row) if row else None

    def _exec(self, sql: str, args: Iterable = ()) -> sqlite3.Cursor:
        cur = self.conn.execute(sql, tuple(args))
        self.conn.commit()
        return cur

    def backup(self) -> None:
        """每天首次启动时自动备份一次，保留最近 7 份。"""
        try:
            stamp = datetime.now().strftime("%Y%m%d")
            target = self.backup_dir / f"notes-{stamp}.db"
            if target.exists():
                return
            tmp = target.with_suffix(".tmp")
            dest = self._new_backup_connection(tmp)
            try:
                self.conn.backup(dest)
            finally:
                dest.close()
            tmp.replace(target)
            backups = sorted(
                path for path in self.backup_dir.glob("notes-*.db")
                if not path.name.startswith("notes-pre-migration-")
            )
            for old in backups[:-7]:
                old.unlink(missing_ok=True)
        except Exception:
            pass

    # -------------------------------------------------------------- 笔记本
    def list_notebooks(self) -> list[dict]:
        return self._all(
            """SELECT n.*, (SELECT COUNT(*) FROM sections s WHERE s.notebook_id = n.id) AS section_count
               FROM notebooks n ORDER BY n.sort ASC, n.id ASC"""
        )

    def get_notebook(self, notebook_id: int) -> dict | None:
        return self._one("SELECT * FROM notebooks WHERE id = ?", (notebook_id,))

    def create_notebook(self, name: str) -> int:
        sort = self._one("SELECT COALESCE(MAX(sort), -1) + 1 AS n FROM notebooks")["n"]
        cur = self._exec(
            "INSERT INTO notebooks(name, sort, created_at) VALUES(?, ?, ?)",
            (name.strip() or "未命名笔记本", sort, now_str()),
        )
        return int(cur.lastrowid)

    def rename_notebook(self, notebook_id: int, name: str) -> None:
        self._exec("UPDATE notebooks SET name = ? WHERE id = ?", (name.strip() or "未命名笔记本", notebook_id))

    def delete_notebook(self, notebook_id: int) -> None:
        self._exec("DELETE FROM notebooks WHERE id = ?", (notebook_id,))

    def notebook_page_count(self, notebook_id: int) -> int:
        row = self._one(
            """SELECT COUNT(*) AS c FROM pages p JOIN sections s ON s.id = p.section_id
               WHERE s.notebook_id = ?""",
            (notebook_id,),
        )
        return int(row["c"]) if row else 0

    def reorder_notebooks(self, ordered_ids: list[int]) -> None:
        for index, notebook_id in enumerate(ordered_ids):
            self.conn.execute("UPDATE notebooks SET sort = ? WHERE id = ?", (index, notebook_id))
        self.conn.commit()

    # ---------------------------------------------------------------- 分区
    def list_sections(self, notebook_id: int) -> list[dict]:
        return self._all(
            """SELECT s.*, (SELECT COUNT(*) FROM pages p
                            WHERE p.section_id = s.id AND p.deleted = 0) AS page_count
               FROM sections s WHERE s.notebook_id = ? ORDER BY s.sort ASC, s.id ASC""",
            (notebook_id,),
        )

    def get_section(self, section_id: int) -> dict | None:
        return self._one("SELECT * FROM sections WHERE id = ?", (section_id,))

    def create_section(self, notebook_id: int, name: str, color: str | None = None) -> int:
        if color is None:
            used = {s["color"] for s in self.list_sections(notebook_id)}
            color = next((c for c in SECTION_COLORS if c not in used), SECTION_COLORS[0])
        sort = self._one(
            "SELECT COALESCE(MAX(sort), -1) + 1 AS n FROM sections WHERE notebook_id = ?", (notebook_id,)
        )["n"]
        cur = self._exec(
            "INSERT INTO sections(notebook_id, name, color, sort, created_at) VALUES(?, ?, ?, ?, ?)",
            (notebook_id, name.strip() or "未命名分区", color, sort, now_str()),
        )
        return int(cur.lastrowid)

    def update_section(self, section_id: int, name: str | None = None, color: str | None = None) -> None:
        if name is not None:
            self._exec("UPDATE sections SET name = ? WHERE id = ?", (name.strip() or "未命名分区", section_id))
        if color is not None:
            self._exec("UPDATE sections SET color = ? WHERE id = ?", (color, section_id))

    def delete_section(self, section_id: int) -> None:
        self._exec("DELETE FROM sections WHERE id = ?", (section_id,))

    def section_page_count(self, section_id: int) -> int:
        row = self._one("SELECT COUNT(*) AS c FROM pages WHERE section_id = ?", (section_id,))
        return int(row["c"]) if row else 0

    def reorder_sections(self, notebook_id: int, ordered_ids: list[int]) -> None:
        for index, section_id in enumerate(ordered_ids):
            self.conn.execute(
                "UPDATE sections SET sort = ? WHERE id = ? AND notebook_id = ?",
                (index, section_id, notebook_id),
            )
        self.conn.commit()

    # ---------------------------------------------------------------- 页面
    def list_pages(self, section_id: int) -> list[dict]:
        return self._all(
            f"""SELECT p.*, {_TAGS_SUBQUERY}
                FROM pages p WHERE p.section_id = ? AND p.deleted = 0
                ORDER BY p.pinned DESC, p.sort ASC, p.id ASC""",
            (section_id,),
        )

    def get_page(self, page_id: int) -> dict | None:
        return self._one(
            f"SELECT p.*, {_TAGS_SUBQUERY} FROM pages p WHERE p.id = ?",
            (page_id,),
        )

    def page_location(self, page_id: int) -> dict | None:
        return self._one(
            """SELECT p.id, p.section_id, s.notebook_id
               FROM pages p JOIN sections s ON s.id = p.section_id WHERE p.id = ?""",
            (page_id,),
        )

    def create_page(
        self,
        section_id: int,
        title: str = "",
        html: str = "",
        text: str = "",
        at_top: bool = True,
    ) -> int:
        if at_top:
            sort = self._one(
                "SELECT COALESCE(MIN(sort), 0) - 1 AS n FROM pages WHERE section_id = ?", (section_id,)
            )["n"]
        else:
            sort = self._one(
                "SELECT COALESCE(MAX(sort), -1) + 1 AS n FROM pages WHERE section_id = ?", (section_id,)
            )["n"]
        stamp = now_str()
        cur = self._exec(
            """INSERT INTO pages(section_id, title, html, text, sort, created_at, updated_at)
               VALUES(?, ?, ?, ?, ?, ?, ?)""",
            (section_id, title, html, text, sort, stamp, stamp),
        )
        return int(cur.lastrowid)

    def update_page(
        self,
        page_id: int,
        title: str | None = None,
        html: str | None = None,
        text: str | None = None,
        ink: str | None = None,
        objects: str | None = None,
        record_history: bool = True,
    ) -> None:
        fields, args = [], []
        if title is not None:
            fields.append("title = ?")
            args.append(title)
        if html is not None:
            fields.append("html = ?")
            args.append(html)
        if text is not None:
            fields.append("text = ?")
            args.append(text)
        if ink is not None:
            fields.append("ink = ?")
            args.append(ink)
        if objects is not None:
            fields.append("objects = ?")
            args.append(objects)
        if not fields:
            return
        if record_history and any(value is not None for value in (title, html, text, ink, objects)):
            self._record_revision(page_id)
        fields.append("updated_at = ?")
        args.append(now_str())
        args.append(page_id)
        self._exec(f"UPDATE pages SET {', '.join(fields)} WHERE id = ?", args)

    def _record_revision(self, page_id: int) -> None:
        page = self._one(
            """SELECT id, title, html, text, ink, objects FROM pages WHERE id = ?""",
            (page_id,),
        )
        if not page:
            return
        content = (
            page.get("title") or "",
            page.get("html") or "",
            page.get("text") or "",
            page.get("ink") or "{}",
            page.get("objects") or "{}",
        )
        latest = self._one(
            """SELECT id, title, html, text, ink, objects, created_at
               FROM page_revisions WHERE page_id = ? ORDER BY id DESC LIMIT 1""",
            (page_id,),
        )
        if latest and content == (
            latest["title"],
            latest["html"],
            latest["text"],
            latest["ink"],
            latest["objects"],
        ):
            return
        if latest:
            created = parse_dt(latest["created_at"])
            age = (datetime.now() - created).total_seconds() if created else 9999
            if age < 60:
                self.conn.execute(
                    """UPDATE page_revisions SET title = ?, html = ?, text = ?, ink = ?, objects = ?
                       WHERE id = ?""",
                    (*content, latest["id"]),
                )
                return
        self.conn.execute(
            """INSERT INTO page_revisions(page_id, title, html, text, ink, objects, created_at)
               VALUES(?, ?, ?, ?, ?, ?, ?)""",
            (page_id, *content, now_str()),
        )
        self.conn.execute(
            """DELETE FROM page_revisions WHERE page_id = ? AND id NOT IN (
                   SELECT id FROM page_revisions WHERE page_id = ? ORDER BY id DESC LIMIT 80
               )""",
            (page_id, page_id),
        )

    def list_revisions(self, page_id: int, limit: int = 80) -> list[dict]:
        return self._all(
            """SELECT * FROM page_revisions WHERE page_id = ?
               ORDER BY id DESC LIMIT ?""",
            (page_id, limit),
        )

    def get_revision(self, revision_id: int) -> dict | None:
        return self._one("SELECT * FROM page_revisions WHERE id = ?", (revision_id,))

    def restore_revision(self, revision_id: int) -> int | None:
        revision = self.get_revision(revision_id)
        if not revision:
            return None
        page_id = int(revision["page_id"])
        self.update_page(
            page_id,
            title=revision["title"],
            html=revision["html"],
            text=revision["text"],
            ink=revision["ink"],
            objects=revision["objects"],
        )
        return page_id

    def duplicate_page(self, page_id: int) -> int | None:
        page = self.get_page(page_id)
        if not page:
            return None
        title = page["title"] or "未命名页面"
        title = f"{title} 副本"
        sort = self._one(
            "SELECT COALESCE(MIN(sort), 0) - 1 AS n FROM pages WHERE section_id = ?", (page["section_id"],)
        )["n"]
        stamp = now_str()
        cur = self._exec(
            """INSERT INTO pages(section_id, title, html, text, ink, objects, sort, created_at, updated_at)
               VALUES(?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                page["section_id"],
                title,
                page["html"],
                page["text"],
                page.get("ink") or "{}",
                page.get("objects") or "{}",
                sort,
                stamp,
                stamp,
            ),
        )
        new_id = int(cur.lastrowid)
        tags = [row["name"] for row in self.tags_for_page(page_id)]
        if tags:
            self.set_page_tags(new_id, tags)
        self.sync_page_assets(new_id)
        return new_id

    def soft_delete_page(self, page_id: int) -> None:
        self._exec(
            "UPDATE pages SET deleted = 1, deleted_at = ?, pinned = 0 WHERE id = ?", (now_str(), page_id)
        )

    def restore_page(self, page_id: int) -> None:
        self._exec("UPDATE pages SET deleted = 0, deleted_at = NULL WHERE id = ?", (page_id,))

    def delete_page_forever(self, page_id: int) -> None:
        self._exec("DELETE FROM pages WHERE id = ?", (page_id,))

    def list_trash(self) -> list[dict]:
        return self._all(
            """SELECT p.*, s.name AS section_name, s.color AS section_color,
                      n.name AS notebook_name, n.id AS notebook_id
               FROM pages p JOIN sections s ON s.id = p.section_id
               JOIN notebooks n ON n.id = s.notebook_id
               WHERE p.deleted = 1 ORDER BY p.deleted_at DESC"""
        )

    def empty_trash(self) -> None:
        self._exec("DELETE FROM pages WHERE deleted = 1")

    def move_page(self, page_id: int, section_id: int) -> None:
        sort = self._one(
            "SELECT COALESCE(MIN(sort), 0) - 1 AS n FROM pages WHERE section_id = ?", (section_id,)
        )["n"]
        self._exec(
            "UPDATE pages SET section_id = ?, sort = ?, updated_at = ? WHERE id = ?",
            (section_id, sort, now_str(), page_id),
        )

    def move_pages(self, page_ids: Iterable[int], section_id: int) -> int:
        ids = [int(page_id) for page_id in page_ids]
        if not ids:
            return 0
        base = self._one(
            "SELECT COALESCE(MIN(sort), 0) - 1 AS n FROM pages WHERE section_id = ?", (section_id,)
        )["n"]
        stamp = now_str()
        for offset, page_id in enumerate(ids):
            self.conn.execute(
                "UPDATE pages SET section_id = ?, sort = ?, updated_at = ? WHERE id = ?",
                (section_id, int(base) - offset, stamp, page_id),
            )
        self.conn.commit()
        return len(ids)

    def set_pinned(self, page_id: int, pinned: bool) -> None:
        self._exec("UPDATE pages SET pinned = ? WHERE id = ?", (1 if pinned else 0, page_id))

    def reorder_pages(self, section_id: int, ordered_ids: list[int]) -> None:
        for index, page_id in enumerate(ordered_ids):
            self.conn.execute(
                "UPDATE pages SET sort = ? WHERE id = ? AND section_id = ?", (index, page_id, section_id)
            )
        self.conn.commit()

    def page_count(self) -> dict:
        row = self._one("SELECT COUNT(*) AS total, SUM(deleted) AS trashed FROM pages")
        return {"total": int(row["total"] or 0) if row else 0, "trashed": int(row["trashed"] or 0) if row else 0}

    # ---------------------------------------------------------------- 搜索
    def _fts_query(self, query: str) -> str:
        """把用户输入变成安全的 FTS5 短语/前缀查询。"""
        terms = [term for term in query.split() if term]
        if not terms:
            return ""
        quoted = ['"' + term.replace('"', '""') + '"*' for term in terms]
        return " AND ".join(quoted)

    def _search_filters(
        self,
        notebook_id: int | None,
        section_id: int | None,
        tag_id: int | None,
        days: int | None = None,
    ) -> tuple[str, list]:
        clauses: list[str] = ["p.deleted = 0"]
        args: list = []
        if notebook_id is not None:
            clauses.append("s.notebook_id = ?")
            args.append(notebook_id)
        if section_id is not None:
            clauses.append("p.section_id = ?")
            args.append(section_id)
        if tag_id is not None:
            clauses.append(
                "EXISTS (SELECT 1 FROM page_tags fpt WHERE fpt.page_id = p.id AND fpt.tag_id = ?)"
            )
            args.append(tag_id)
        if days is not None and int(days) > 0:
            cutoff = (datetime.now() - timedelta(days=int(days))).strftime("%Y-%m-%dT%H:%M:%S")
            clauses.append("p.updated_at >= ?")
            args.append(cutoff)
        return " AND ".join(clauses), args

    def _search_like(
        self,
        query: str,
        limit: int,
        notebook_id: int | None,
        section_id: int | None,
        tag_id: int | None,
        days: int | None = None,
    ) -> list[dict]:
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        like = f"%{escaped}%"
        where, args = self._search_filters(notebook_id, section_id, tag_id, days)
        return self._all(
            f"""SELECT p.id, p.title, p.text, p.updated_at, p.section_id, p.created_at, p.pinned,
                       s.name AS section_name, s.color AS section_color,
                       n.name AS notebook_name, n.id AS notebook_id,
                       {_TAGS_SUBQUERY}
                FROM pages p JOIN sections s ON s.id = p.section_id
                JOIN notebooks n ON n.id = s.notebook_id
                WHERE {where}
                  AND (p.title LIKE ? ESCAPE '\\' OR p.text LIKE ? ESCAPE '\\'
                       OR EXISTS (SELECT 1 FROM page_tags lpt JOIN tags lt ON lt.id = lpt.tag_id
                                  WHERE lpt.page_id = p.id AND lt.name LIKE ? ESCAPE '\\'))
                ORDER BY CASE WHEN p.title LIKE ? ESCAPE '\\' THEN 0 ELSE 1 END,
                         p.updated_at DESC
                LIMIT ?""",
            [*args, like, like, like, like, limit],
        )

    def search(
        self,
        query: str,
        limit: int = 80,
        notebook_id: int | None = None,
        section_id: int | None = None,
        tag_id: int | None = None,
        days: int | None = None,
    ) -> list[dict]:
        """标题、正文、标签的全文搜索。

        FTS5 提供快速召回；LIKE 兜底保证中文子串和没有 FTS5 的环境也能搜到。
        两路结果按“标题命中 > 标签命中 > 正文命中”合并。
        """
        query = (query or "").strip()
        if not query:
            if any(value is not None for value in (tag_id, notebook_id, section_id, days)):
                return self._search_like("", limit, notebook_id, section_id, tag_id, days)
            return []

        merged: dict[int, dict] = {}
        if self._fts_available:
            where, args = self._search_filters(notebook_id, section_id, tag_id, days)
            try:
                rows = self._all(
                    f"""SELECT p.id, p.title, p.text, p.updated_at, p.section_id, p.created_at, p.pinned,
                               s.name AS section_name, s.color AS section_color,
                               n.name AS notebook_name, n.id AS notebook_id,
                               {_TAGS_SUBQUERY}
                        FROM pages_fts
                        JOIN pages p ON p.id = pages_fts.rowid
                        JOIN sections s ON s.id = p.section_id
                        JOIN notebooks n ON n.id = s.notebook_id
                        WHERE pages_fts MATCH ? AND {where}
                        ORDER BY bm25(pages_fts), p.updated_at DESC
                        LIMIT ?""",
                    [self._fts_query(query), *args, limit],
                )
            except sqlite3.OperationalError:
                rows = []
            for row in rows:
                merged[int(row["id"])] = row

        for row in self._search_like(query, limit, notebook_id, section_id, tag_id, days):
            merged.setdefault(int(row["id"]), row)

        needle = query.casefold()

        def relevance(row: dict) -> int:
            title = (row.get("title") or "").casefold()
            tags = (row.get("tags") or "").casefold()
            if title == needle:
                return 0
            if title.startswith(needle):
                return 1
            if needle in title:
                return 2
            if needle in tags:
                return 3
            return 4

        results = list(merged.values())
        results.sort(key=lambda row: row.get("updated_at") or "", reverse=True)
        results.sort(key=relevance)
        return results[:limit]

    # ---------------------------------------------------------- 保存的搜索
    @staticmethod
    def _search_key(
        query: str,
        tag_id: int | None,
        notebook_id: int | None = None,
        section_id: int | None = None,
        days: int | None = None,
    ) -> tuple:
        return (
            (query or "").strip(),
            int(tag_id) if tag_id is not None else None,
            int(notebook_id) if notebook_id is not None else None,
            int(section_id) if section_id is not None else None,
            int(days) if days is not None else None,
        )

    def _find_search(
        self,
        query: str,
        tag_id: int | None,
        notebook_id: int | None = None,
        section_id: int | None = None,
        days: int | None = None,
    ) -> dict | None:
        key = self._search_key(query, tag_id, notebook_id, section_id, days)
        return self._one(
            """SELECT * FROM searches
               WHERE query = ? AND tag_id IS ? AND notebook_id IS ?
                 AND section_id IS ? AND days IS ?""",
            key,
        )

    _SEARCH_SELECT = """SELECT s.*, t.name AS tag_name,
                               n.name AS notebook_name, sec.name AS section_name
                        FROM searches s
                        LEFT JOIN tags t ON t.id = s.tag_id
                        LEFT JOIN notebooks n ON n.id = s.notebook_id
                        LEFT JOIN sections sec ON sec.id = s.section_id"""

    def get_search(self, search_id: int) -> dict | None:
        return self._one(
            self._SEARCH_SELECT + " WHERE s.id = ?",
            (search_id,),
        )

    def list_saved_searches(self) -> list[dict]:
        return self._all(
            self._SEARCH_SELECT + """
               WHERE s.name <> ''
               ORDER BY s.last_used_at DESC, s.id DESC"""
        )

    def list_recent_searches(self, limit: int = 12) -> list[dict]:
        return self._all(
            self._SEARCH_SELECT + """
               WHERE s.name = ''
               ORDER BY s.last_used_at DESC, s.id DESC LIMIT ?""",
            (limit,),
        )

    def touch_search(
        self,
        query: str,
        tag_id: int | None,
        notebook_id: int | None = None,
        section_id: int | None = None,
        days: int | None = None,
    ) -> None:
        query, tag_id, notebook_id, section_id, days = self._search_key(
            query, tag_id, notebook_id, section_id, days
        )
        if not query and all(value is None for value in (tag_id, notebook_id, section_id, days)):
            return
        stamp = now_str()
        row = self._find_search(query, tag_id, notebook_id, section_id, days)
        if row:
            self._exec("UPDATE searches SET last_used_at = ? WHERE id = ?", (stamp, row["id"]))
        else:
            self._exec(
                """INSERT INTO searches(name, query, tag_id, notebook_id, section_id, days,
                                         created_at, last_used_at)
                   VALUES('', ?, ?, ?, ?, ?, ?, ?)""",
                (query, tag_id, notebook_id, section_id, days, stamp, stamp),
            )
        self.conn.execute(
            """DELETE FROM searches WHERE name = '' AND id NOT IN (
                   SELECT id FROM searches WHERE name = ''
                   ORDER BY last_used_at DESC, id DESC LIMIT 20
               )"""
        )
        self.conn.commit()

    def save_search(
        self,
        name: str,
        query: str,
        tag_id: int | None,
        notebook_id: int | None = None,
        section_id: int | None = None,
        days: int | None = None,
    ) -> int:
        name = " ".join((name or "").split())[:60].strip()
        query, tag_id, notebook_id, section_id, days = self._search_key(
            query, tag_id, notebook_id, section_id, days
        )
        if not name:
            raise ValueError("搜索名称不能为空")
        if not query and all(value is None for value in (tag_id, notebook_id, section_id, days)):
            raise ValueError("当前没有搜索条件")
        stamp = now_str()
        exact = self._find_search(query, tag_id, notebook_id, section_id, days)
        by_name = self._one(
            "SELECT id FROM searches WHERE name = ? COLLATE NOCASE", (name,)
        )
        try:
            if by_name:
                search_id = int(by_name["id"])
                self.conn.execute(
                    """UPDATE searches SET name = ?, query = ?, tag_id = ?, notebook_id = ?,
                               section_id = ?, days = ?, last_used_at = ? WHERE id = ?""",
                    (name, query, tag_id, notebook_id, section_id, days, stamp, search_id),
                )
                if exact and int(exact["id"]) != search_id:
                    self.conn.execute("DELETE FROM searches WHERE id = ?", (exact["id"],))
            elif exact:
                search_id = int(exact["id"])
                self.conn.execute(
                    "UPDATE searches SET name = ?, last_used_at = ? WHERE id = ?",
                    (name, stamp, search_id),
                )
            else:
                cur = self.conn.execute(
                    """INSERT INTO searches(name, query, tag_id, notebook_id, section_id, days,
                                             created_at, last_used_at)
                       VALUES(?, ?, ?, ?, ?, ?, ?, ?)""",
                    (name, query, tag_id, notebook_id, section_id, days, stamp, stamp),
                )
                search_id = int(cur.lastrowid)
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise
        return search_id

    def delete_search(self, search_id: int) -> None:
        self._exec("DELETE FROM searches WHERE id = ?", (search_id,))

    # ---------------------------------------------------------------- 标签
    def list_tags(self) -> list[dict]:
        return self._all(
            """SELECT t.id, t.name, t.color, t.created_at,
                      COUNT(DISTINCT p.id) AS page_count
               FROM tags t
               LEFT JOIN page_tags pt ON pt.tag_id = t.id
               LEFT JOIN pages p ON p.id = pt.page_id AND p.deleted = 0
               GROUP BY t.id
               ORDER BY t.name COLLATE NOCASE ASC"""
        )

    def tags_for_page(self, page_id: int) -> list[dict]:
        return self._all(
            """SELECT t.id, t.name, t.color
               FROM tags t JOIN page_tags pt ON pt.tag_id = t.id
               WHERE pt.page_id = ? ORDER BY t.name COLLATE NOCASE ASC""",
            (page_id,),
        )

    def get_tag(self, tag_id: int) -> dict | None:
        return self._one("SELECT * FROM tags WHERE id = ?", (tag_id,))

    def _ensure_tag(self, name: str) -> int:
        row = self._one("SELECT id FROM tags WHERE name = ? COLLATE NOCASE", (name,))
        if row:
            return int(row["id"])
        color = TAG_COLORS[sum(ord(ch) for ch in name) % len(TAG_COLORS)]
        cur = self.conn.execute(
            "INSERT INTO tags(name, color, created_at) VALUES(?, ?, ?)",
            (name, color, now_str()),
        )
        return int(cur.lastrowid)

    def set_page_tags(self, page_id: int, names: Iterable[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for raw in names:
            name = " ".join(str(raw or "").replace(",", " ").split())[:40].strip()
            if not name:
                continue
            key = name.casefold()
            if key in seen:
                continue
            seen.add(key)
            cleaned.append(name)

        current = {row["name"].casefold() for row in self.tags_for_page(page_id)}
        if current == {name.casefold() for name in cleaned}:
            return cleaned

        try:
            self.conn.execute("DELETE FROM page_tags WHERE page_id = ?", (page_id,))
            for name in cleaned:
                tag_id = self._ensure_tag(name)
                self.conn.execute(
                    "INSERT OR IGNORE INTO page_tags(page_id, tag_id) VALUES(?, ?)",
                    (page_id, tag_id),
                )
            self.conn.commit()
        except Exception:
            self.conn.rollback()
            raise

        if self._fts_available:
            self.conn.execute(
                "UPDATE pages_fts SET tags = ? WHERE rowid = ?",
                (" ".join(cleaned), page_id),
            )
            self.conn.commit()
        return cleaned

    def rename_tag(self, tag_id: int, name: str) -> None:
        name = " ".join((name or "").replace(",", " ").split())[:40].strip()
        if not name:
            return
        try:
            self.conn.execute("UPDATE tags SET name = ? WHERE id = ?", (name, tag_id))
            self.conn.commit()
        except sqlite3.IntegrityError:
            self.conn.rollback()
            raise
        if self._fts_available:
            self.conn.execute(
                """UPDATE pages_fts SET tags = (
                       SELECT group_concat(t.name, ' ') FROM page_tags pt
                       JOIN tags t ON t.id = pt.tag_id WHERE pt.page_id = pages_fts.rowid
                   )
                   WHERE rowid IN (SELECT page_id FROM page_tags WHERE tag_id = ?)""",
                (tag_id,),
            )
            self.conn.commit()

    def delete_tag(self, tag_id: int) -> None:
        self._exec("DELETE FROM tags WHERE id = ?", (tag_id,))

    def list_pages_by_tag(self, tag_id: int) -> list[dict]:
        return self._all(
            f"""SELECT p.*, {_TAGS_SUBQUERY},
                       s.name AS section_name, s.color AS section_color,
                       n.name AS notebook_name, n.id AS notebook_id
                FROM pages p
                JOIN page_tags fpt ON fpt.page_id = p.id AND fpt.tag_id = ?
                JOIN sections s ON s.id = p.section_id
                JOIN notebooks n ON n.id = s.notebook_id
                WHERE p.deleted = 0
                ORDER BY p.updated_at DESC, p.id DESC""",
            (tag_id,),
        )

    # ---------------------------------------------------------------- 待办
    def list_todos(
        self,
        include_done: bool = False,
        notebook_id: int | None = None,
        section_id: int | None = None,
        limit: int = 800,
    ) -> list[dict]:
        clauses = ["p.deleted = 0"]
        args: list = []
        if notebook_id is not None:
            clauses.append("s.notebook_id = ?")
            args.append(notebook_id)
        if section_id is not None:
            clauses.append("p.section_id = ?")
            args.append(section_id)

        rows = self._all(
            f"""SELECT p.id, p.title, p.text, p.updated_at, p.section_id,
                       s.name AS section_name, s.color AS section_color,
                       n.name AS notebook_name, n.id AS notebook_id
                FROM pages p JOIN sections s ON s.id = p.section_id
                JOIN notebooks n ON n.id = s.notebook_id
                WHERE {' AND '.join(clauses)}
                ORDER BY p.updated_at DESC, p.id DESC""",
            args,
        )
        todos: list[dict] = []
        for page in rows:
            lines = (
                (page.get("text") or "")
                .replace("\u2028", "\n")
                .replace("\u2029", "\n")
                .split("\n")
            )
            for line_index, line in enumerate(lines):
                parsed = parse_todo_line(line.strip())
                if parsed is None:
                    continue
                shape, checked, content = parsed
                if checked and not include_done:
                    continue
                if not content.strip():
                    continue
                todos.append(
                    {
                        "page_id": int(page["id"]),
                        "title": page.get("title") or "",
                        "line_index": line_index,
                        "marker": shape.checked if checked else shape.empty,
                        "shape": shape.key,
                        "checked": checked,
                        "content": content.strip(),
                        "section_id": int(page["section_id"]),
                        "section_name": page.get("section_name") or "",
                        "section_color": page.get("section_color") or "",
                        "notebook_name": page.get("notebook_name") or "",
                        "notebook_id": int(page["notebook_id"]),
                        "updated_at": page.get("updated_at") or "",
                    }
                )
                if len(todos) >= limit:
                    return todos
        return todos

    # ---------------------------------------------------------------- 模板
    def ensure_templates(self) -> None:
        existing = {row["name"] for row in self._all("SELECT name FROM templates")}
        for index, template in enumerate(BUILTIN_TEMPLATES):
            if template["name"] in existing:
                self._exec(
                    """UPDATE templates SET category = ?
                       WHERE name = ? AND builtin = 1 AND (category = '' OR category = '未分类')""",
                    (template.get("category") or "未分类", template["name"]),
                )
                continue
            self._exec(
                """INSERT OR IGNORE INTO templates
                       (name, description, title, html, category, builtin, sort, created_at)
                   VALUES(?, ?, ?, ?, ?, 1, ?, ?)""",
                (
                    template["name"],
                    template["description"],
                    template["title"],
                    template["html"],
                    template.get("category") or "未分类",
                    index,
                    now_str(),
                ),
            )

    def list_templates(self) -> list[dict]:
        return self._all(
            """SELECT * FROM templates ORDER BY builtin DESC, sort ASC, id ASC"""
        )

    def get_template(self, template_id: int) -> dict | None:
        return self._one("SELECT * FROM templates WHERE id = ?", (template_id,))

    def create_template(
        self,
        name: str,
        description: str,
        html: str,
        title: str = "",
        ink: str = "{}",
        objects: str = "{}",
        category: str = "未分类",
    ) -> int:
        name = " ".join((name or "").split())[:60].strip()
        if not name:
            raise ValueError("模板名称不能为空")
        sort = self._one("SELECT COALESCE(MAX(sort), -1) + 1 AS n FROM templates")["n"]
        cur = self._exec(
            """INSERT INTO templates(name, description, title, html, ink, objects, category, builtin, sort, created_at)
               VALUES(?, ?, ?, ?, ?, ?, ?, 0, ?, ?)""",
            (
                name,
                (description or "").strip()[:200],
                (title or name).strip(),
                html or "",
                ink or "{}",
                objects or "{}",
                " ".join((category or "").split())[:30].strip() or "未分类",
                sort,
                now_str(),
            ),
        )
        return int(cur.lastrowid)

    def delete_template(self, template_id: int) -> None:
        self._exec("DELETE FROM templates WHERE id = ? AND builtin = 0", (template_id,))

    def update_template(self, template_id: int, **changes) -> None:
        template = self.get_template(template_id)
        if not template:
            return
        if int(template.get("builtin") or 0):
            raise ValueError("内置模板不能修改")
        fields: list[str] = []
        args: list = []
        if "name" in changes and changes["name"] is not None:
            name = " ".join(str(changes["name"]).split())[:60].strip()
            if not name:
                raise ValueError("模板名称不能为空")
            duplicate = self._one(
                "SELECT id FROM templates WHERE name = ? COLLATE NOCASE AND id <> ?",
                (name, template_id),
            )
            if duplicate:
                raise ValueError("已经有同名模板")
            fields.append("name = ?")
            args.append(name)
        if "description" in changes and changes["description"] is not None:
            fields.append("description = ?")
            args.append(str(changes["description"]).strip()[:200])
        if "title" in changes and changes["title"] is not None:
            fields.append("title = ?")
            args.append(str(changes["title"]).strip() or template.get("name") or "模板")
        if "html" in changes and changes["html"] is not None:
            fields.append("html = ?")
            args.append(str(changes["html"]))
        if "ink" in changes and changes["ink"] is not None:
            fields.append("ink = ?")
            args.append(str(changes["ink"]))
        if "objects" in changes and changes["objects"] is not None:
            fields.append("objects = ?")
            args.append(str(changes["objects"]))
        if "category" in changes and changes["category"] is not None:
            category = " ".join(str(changes["category"]).split())[:30].strip() or "未分类"
            fields.append("category = ?")
            args.append(category)
        if not fields:
            return
        args.append(template_id)
        self._exec(f"UPDATE templates SET {', '.join(fields)} WHERE id = ?", args)

    def create_page_from_template(self, section_id: int, template_id: int) -> int | None:
        template = self.get_template(template_id)
        if not template:
            return None
        today = datetime.now().strftime("%Y-%m-%d")
        title = (template.get("title") or template.get("name") or "").replace("{date}", today)
        html = (template.get("html") or "").replace("{date}", today)
        page_id = self.create_page(section_id, title, html, html_to_text(html), at_top=True)
        ink = (template.get("ink") or "{}").replace("{date}", today)
        objects = (template.get("objects") or "{}").replace("{date}", today)
        if ink != "{}" or objects != "{}":
            self.update_page(page_id, ink=ink, objects=objects, record_history=False)
        return page_id

    # ---------------------------------------------------------------- 资源
    @staticmethod
    def _asset_refs(html: str, objects_raw) -> set[tuple[str, str]]:
        refs = {(Path(name).name, "image") for name in _ASSET_RE.findall(html or "")}
        objects, _ = normalize_objects(decode_json(objects_raw, []))
        for item in objects["items"]:
            if str(item.get("type") or "") == "file":
                asset = str(item.get("asset") or "")
                if asset:
                    refs.add((Path(asset).name, "file"))
            else:
                refs.add((Path(str(item["name"])).name, "image"))
        return {(name, kind) for name, kind in refs if name}

    def register_asset(
        self,
        name: str,
        page_id: int | None = None,
        kind: str = "image",
    ) -> int | None:
        name = Path(str(name)).name
        if not name:
            return None
        path = self.asset_dir / name
        if not path.exists() or not path.is_file():
            return None
        row = self._one("SELECT id FROM assets WHERE name = ?", (name,))
        if row:
            asset_id = int(row["id"])
        else:
            data = asset_codec.read_bytes(path)
            width, height = asset_codec.image_dimensions(data)
            cur = self._exec(
                """INSERT INTO assets(name, sha256, size, width, height, mime, created_at)
                   VALUES(?, ?, ?, ?, ?, ?, ?)""",
                (
                    name,
                    hashlib.sha256(data).hexdigest(),
                    len(data),
                    width,
                    height,
                    guess_mime(path),
                    now_str(),
                ),
            )
            asset_id = int(cur.lastrowid)
        if page_id is not None:
            self._exec(
                "INSERT OR IGNORE INTO page_assets(page_id, asset_id, kind) VALUES(?, ?, ?)",
                (page_id, asset_id, kind),
            )
        return asset_id

    def sync_page_assets(self, page_id: int) -> None:
        page = self._one("SELECT id, html, objects FROM pages WHERE id = ?", (page_id,))
        if not page:
            return
        refs = self._asset_refs(page.get("html") or "", page.get("objects"))
        self.conn.execute("DELETE FROM page_assets WHERE page_id = ?", (page_id,))
        for name, kind in refs:
            self.register_asset(name, page_id, kind)
        self.conn.commit()

    def sync_assets(self) -> None:
        for page in self._all("SELECT id, html, objects FROM pages WHERE deleted = 0"):
            self.sync_page_assets(int(page["id"]))

    def list_assets(self) -> list[dict]:
        return self._all("SELECT * FROM assets ORDER BY id DESC")

    def orphan_assets(self) -> list[dict]:
        return self._all(
            """SELECT a.* FROM assets a
               WHERE NOT EXISTS (SELECT 1 FROM page_assets pa WHERE pa.asset_id = a.id)
            ORDER BY a.id DESC"""
        )

    # ---------------------------------------------------------- 备份与维护
    def export_backup(self, target: Path | str, app_version: str = "") -> Path:
        target = Path(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="pynote-backup-") as tmp:
            temp_db = Path(tmp) / "notes.db"
            destination = self._new_backup_connection(temp_db)
            try:
                self.conn.backup(destination)
            finally:
                destination.close()
            manifest = {
                "app": "PyNote",
                "app_version": app_version,
                "schema_version": SCHEMA_VERSION,
                "created_at": now_str(),
                "encrypted": bool(self.password),
            }
            temp_zip = target.with_suffix(target.suffix + ".tmp")
            with zipfile.ZipFile(temp_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
                archive.write(temp_db, "notes.db")
                archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False, indent=2))
                for path in sorted(self.asset_dir.rglob("*")):
                    if path.is_file():
                        archive.write(path, f"assets/{path.relative_to(self.asset_dir).as_posix()}")
            temp_zip.replace(target)
        return target

    @staticmethod
    def backup_manifest(source: Path | str) -> dict:
        with zipfile.ZipFile(source, "r") as archive:
            if "manifest.json" not in archive.namelist():
                return {}
            try:
                data = json.loads(archive.read("manifest.json").decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                return {}
            return data if isinstance(data, dict) else {}

    def restore_backup(self, source: Path | str, password: str | None = None) -> None:
        source = Path(source)
        with zipfile.ZipFile(source, "r") as archive:
            names = set(archive.namelist())
            if "notes.db" not in names:
                raise ValueError("备份包里没有 notes.db")
            for name in names:
                if name.startswith("/") or ".." in Path(name).parts:
                    raise ValueError("备份包包含不安全的路径")
            manifest = {}
            if "manifest.json" in names:
                try:
                    manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
                except (ValueError, UnicodeDecodeError):
                    manifest = {}
            encrypted_backup = bool(isinstance(manifest, dict) and manifest.get("encrypted"))
            restore_password = None
            if encrypted_backup:
                restore_password = password or self.password
                if not restore_password:
                    raise StoreLockedError("备份已加密，需要输入备份密码")
            with tempfile.TemporaryDirectory(prefix="pynote-restore-") as tmp:
                restored_db = Path(tmp) / "notes.db"
                restored_db.write_bytes(archive.read("notes.db"))
                if encrypted_backup:
                    check = self._sqlcipher_connection(restored_db, str(restore_password))
                else:
                    check = sqlite3.connect(restored_db)
                    check.row_factory = sqlite3.Row
                try:
                    integrity = [row[0] for row in check.execute("PRAGMA integrity_check")]
                    if integrity != ["ok"]:
                        raise ValueError("备份数据库完整性检查失败")
                    version_row = check.execute(
                        "SELECT value FROM schema_meta WHERE key = 'schema_version'"
                    ).fetchone()
                    version = int(version_row[0]) if version_row else 0
                    if version > SCHEMA_VERSION:
                        raise ValueError("备份来自更新版本的 PyNote，当前程序无法恢复")
                finally:
                    check.close()

                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                safety = self.backup_dir / f"notes-before-restore-{stamp}.db"
                self.conn.commit()
                destination = self._new_backup_connection(safety)
                try:
                    self.conn.backup(destination)
                finally:
                    destination.close()
                self.conn.close()

                for suffix in ("", "-wal", "-shm"):
                    self.db_path.with_name(self.db_path.name + suffix).unlink(missing_ok=True)
                self.db_path.parent.mkdir(parents=True, exist_ok=True)
                self.db_path.write_bytes(restored_db.read_bytes())

                if self.asset_dir.exists():
                    for child in self.asset_dir.rglob("*"):
                        if child.is_file():
                            child.unlink(missing_ok=True)
                self.asset_dir.mkdir(parents=True, exist_ok=True)
                for name in names:
                    if not name.startswith("assets/") or name.endswith("/"):
                        continue
                    relative = name[len("assets/"):]
                    destination_path = self.asset_dir / relative
                    destination_path.parent.mkdir(parents=True, exist_ok=True)
                    destination_path.write_bytes(archive.read(name))

        self.password = str(restore_password) if encrypted_backup else None
        if self.password:
            self.conn = self._sqlcipher_connection(self.db_path, self.password)
        else:
            self.conn = sqlite3.connect(self.db_path)
            self.conn.row_factory = sqlite3.Row
            self.conn.execute("PRAGMA foreign_keys = ON")
            self.conn.execute("PRAGMA journal_mode = WAL")
        try:
            self.conn.execute("PRAGMA cache_size = -20000")
            self.conn.execute("PRAGMA temp_store = MEMORY")
        except Exception:
            pass
        self.migrated_from = migrate(self.conn, self.db_path, self.backup_dir)
        self.schema_version = SCHEMA_VERSION
        self._fts_available = has_fts5(self.conn)
        self.conn.commit()
        self._apply_asset_key()
        self.ensure_templates()
        self.sync_assets()

    def integrity_report(self) -> dict:
        self.sync_assets()
        integrity = [row[0] for row in self.conn.execute("PRAGMA integrity_check")]
        foreign = [dict(row) for row in self.conn.execute("PRAGMA foreign_key_check")]
        tracked = {row["name"] for row in self._all("SELECT name FROM assets")}
        files = {
            path.name for path in self.asset_dir.glob("*") if path.is_file()
        }
        orphans = self.orphan_assets()
        missing_files = [
            {"name": row["name"], "size": row["size"]}
            for row in self._all("SELECT name, size FROM assets")
            if not (self.asset_dir / row["name"]).is_file()
        ]
        untracked = sorted(files - tracked)
        return {
            "integrity": integrity,
            "foreign_keys": foreign,
            "assets": len(tracked),
            "orphan_assets": orphans,
            "untracked_files": untracked,
            "missing_files": missing_files,
            "ok": integrity == ["ok"] and not foreign,
            "checked_at": now_str(),
        }

    def cleanup_orphan_assets(self) -> tuple[int, int]:
        self.sync_assets()
        tracked = {row["name"] for row in self._all("SELECT name FROM assets")}
        orphans = self.orphan_assets()
        removed = 0
        freed = 0
        for asset in orphans:
            path = self.asset_dir / asset["name"]
            try:
                if path.exists():
                    freed += path.stat().st_size
                    path.unlink()
                removed += 1
            except OSError:
                continue
        self.conn.execute("DELETE FROM assets WHERE id NOT IN (SELECT asset_id FROM page_assets)")
        self.conn.commit()
        for path in self.asset_dir.glob("*"):
            if path.is_file() and path.name not in tracked:
                try:
                    freed += path.stat().st_size
                    path.unlink()
                    removed += 1
                except OSError:
                    pass
        return removed, freed

    # ------------------------------------------------------------ 首次示例
    def ensure_seed(self) -> None:
        if self.list_notebooks():
            return
        book_id = self.create_notebook("我的笔记本")

        quick = self.create_section(book_id, "快速笔记", "#7719aa")
        study = self.create_section(book_id, "学习", "#0f7b6c")
        life = self.create_section(book_id, "生活", "#d9730d")

        welcome_html = """
<p style="color:#8c857d; font-size:10.5pt;">一个为你自己写的 OneNote 风格笔记本，数据全部保存在本地。</p>
<h2 style="font-size:15pt;">像 OneNote 一样组织笔记</h2>
<ul>
<li><b>笔记本</b>存放不同主题，例如「工作」「学习」「生活」。</li>
<li><b>分区</b>是笔记本里的彩色标签，用来给页面分类。</li>
<li><b>页面</b>就是现在看到的这张纸，随时输入，自动保存。</li>
</ul>
<blockquote><p><b>小提示</b>：左侧点 <b>+</b> 可以新建笔记本或分区；在页面上点击 ☐ 就能打勾。</p></blockquote>
<h2 style="font-size:15pt;">常用快捷键</h2>
<ul>
<li><span style="color:#9b5fc0;"><b>Ctrl + N</b></span>　新建页面</li>
<li><span style="color:#9b5fc0;"><b>Ctrl + Shift + N</b></span>　新建分区</li>
<li><span style="color:#9b5fc0;"><b>Ctrl + E</b></span>　搜索全部笔记</li>
<li><span style="color:#9b5fc0;"><b>Ctrl + B / I / U</b></span>　加粗 / 斜体 / 下划线</li>
<li><span style="color:#9b5fc0;"><b>Ctrl + Shift + T</b></span>　插入待办</li>
</ul>
<h2 style="font-size:15pt;">今天要做的事</h2>
<p style="font-size:11pt;">☐ 创建自己的第一个分区<br>☐ 写下一条随手记<br>☑ 打开 PyNote</p>
<p style="color:#8c857d; font-size:9.5pt;">提示：工具栏待办图标旁的小箭头可以切换圆形、三角、菱形、星形；Ctrl + Shift + D 可以在页面上直接手绘。</p>
<p style="color:#8c857d; font-size:9.5pt;">PyNote · 简单、本地、属于你自己。</p>
""".strip()

        shortcuts_html = """
<p style="color:#8c857d;">把鼠标放到工具栏按钮上也能看到快捷键。</p>
<h2 style="font-size:15pt;">文件与页面</h2>
<ul>
<li><b>Ctrl + N</b>　新建页面</li>
<li><b>Ctrl + Shift + N</b>　新建分区</li>
<li><b>Ctrl + Alt + N</b>　新建笔记本</li>
<li><b>F2</b>　重命名当前页面</li>
<li><b>Ctrl + S</b>　立即保存</li>
<li><b>Ctrl + E</b>　搜索全部笔记</li>
</ul>
<h2 style="font-size:15pt;">编辑</h2>
<ul>
<li><b>Ctrl + B / I / U</b>　加粗 / 斜体 / 下划线</li>
<li><b>Ctrl + Shift + H</b>　高亮</li>
<li><b>Ctrl + Shift + T</b>　待办清单</li>
<li><b>Ctrl + Shift + D</b>　切换当前页绘图层</li>
<li><b>Alt + Shift + D</b>　插入当前日期</li>
</ul>
""".strip()

        reading_html = """
<p style="color:#7a7a7a; font-size:10.5pt;">《深度工作》· 读书摘记</p>
<h2 style="font-size:15pt;">核心观点</h2>
<p>深度工作是指在无干扰的状态下专注进行职业活动，使个人的认知能力达到极限。这种努力能够创造新价值，提升技能，而且难以复制。</p>
<blockquote style="color:#5b5b5b;">高质量工作产出 = 时间 × 专注度</blockquote>
<h2 style="font-size:15pt;">可执行的行动</h2>
<ul>
<li>每天留出 90 分钟不被打断的深度工作时间。</li>
<li>把手机放到另一个房间。</li>
<li>结束时记录今天完成了什么。</li>
</ul>
<p style="color:#8c857d; font-size:9.5pt;">双击分区名或页面可以重命名。</p>
""".strip()

        todo_html = """
<p style="color:#8c857d;">点一下方框就能打勾，Ctrl + Shift + T 可以继续添加。</p>
<p style="font-size:11.5pt;">☑ 整理本周笔记<br>☐ 买咖啡豆<br>☐ 预约体检<br>☐ 给妈妈打电话</p>
<h2 style="font-size:15pt;">本周想做的事</h2>
<ul>
<li>读完一本书</li>
<li>跑步 3 次</li>
<li>整理照片</li>
</ul>
""".strip()

        for html, title in (
            (welcome_html, "欢迎使用 PyNote"),
            (shortcuts_html, "快捷键速查"),
        ):
            self.create_page(quick, title, html, html_to_text(html), at_top=False)

        self.create_page(study, "读书笔记 · 示例", reading_html, html_to_text(reading_html), at_top=False)
        self.create_page(life, "待办清单", todo_html, html_to_text(todo_html), at_top=False)
