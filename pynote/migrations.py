"""数据库结构版本与迁移。

数据库只通过 ``SCHEMA_VERSION`` 向前升级；每次升级前会把旧库备份到
``BACKUP_DIR``，避免迁移失败时丢掉用户数据。
"""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Callable

SCHEMA_VERSION = 11


@dataclass(frozen=True)
class Migration:
    version: int
    name: str
    apply: Callable[[sqlite3.Connection], None]


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type IN ('table', 'view') AND name = ?",
        (name,),
    ).fetchone()
    return row is not None


def _columns(conn: sqlite3.Connection, table: str) -> set[str]:
    try:
        return {str(row[1]) for row in conn.execute(f'PRAGMA table_info("{table}")')}
    except sqlite3.Error:
        return set()


def current_version(conn: sqlite3.Connection) -> int:
    if not _has_table(conn, "schema_meta"):
        return 0
    row = conn.execute("SELECT value FROM schema_meta WHERE key = 'schema_version'").fetchone()
    if not row:
        return 0
    try:
        return int(row[0])
    except (TypeError, ValueError):
        return 0


def _backup_before_migration(conn: sqlite3.Connection, db_path: Path, backup_dir: Path, from_version: int) -> Path | None:
    """用 SQLite 在线备份 API 复制一份迁移前快照。"""
    if not db_path.exists() or db_path.stat().st_size == 0:
        return None
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    target = backup_dir / f"notes-pre-migration-v{from_version}-{stamp}.db"
    counter = 1
    while target.exists():
        target = backup_dir / f"notes-pre-migration-v{from_version}-{stamp}-{counter}.db"
        counter += 1
    conn.commit()
    dest = sqlite3.connect(target)
    try:
        conn.backup(dest)
    finally:
        dest.close()

    old = sorted(backup_dir.glob("notes-pre-migration-*.db"))
    for path in old[:-10]:
        try:
            path.unlink()
        except OSError:
            pass
    return target


# ---------------------------------------------------------------- 迁移步骤
def _m001_base(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS notebooks (
               id         INTEGER PRIMARY KEY AUTOINCREMENT,
               name       TEXT NOT NULL,
               sort       INTEGER NOT NULL DEFAULT 0,
               created_at TEXT NOT NULL
           )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS sections (
               id          INTEGER PRIMARY KEY AUTOINCREMENT,
               notebook_id INTEGER NOT NULL REFERENCES notebooks(id) ON DELETE CASCADE,
               name        TEXT NOT NULL,
               color       TEXT NOT NULL DEFAULT '#7719aa',
               sort        INTEGER NOT NULL DEFAULT 0,
               created_at  TEXT NOT NULL
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_sections_notebook ON sections(notebook_id)")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS pages (
               id         INTEGER PRIMARY KEY AUTOINCREMENT,
               section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
               title      TEXT NOT NULL DEFAULT '',
               html       TEXT NOT NULL DEFAULT '',
               text       TEXT NOT NULL DEFAULT '',
               pinned     INTEGER NOT NULL DEFAULT 0,
               deleted    INTEGER NOT NULL DEFAULT 0,
               deleted_at TEXT,
               sort       INTEGER NOT NULL DEFAULT 0,
               created_at TEXT NOT NULL,
               updated_at TEXT NOT NULL
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pages_section ON pages(section_id, deleted, sort)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pages_updated ON pages(updated_at)")


def _m002_canvas_columns(conn: sqlite3.Connection) -> None:
    columns = _columns(conn, "pages")
    if "ink" not in columns:
        conn.execute("ALTER TABLE pages ADD COLUMN ink TEXT NOT NULL DEFAULT '{}'")
    if "objects" not in columns:
        conn.execute("ALTER TABLE pages ADD COLUMN objects TEXT NOT NULL DEFAULT '{}'")


def _m003_tags(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS tags (
               id         INTEGER PRIMARY KEY AUTOINCREMENT,
               name       TEXT NOT NULL COLLATE NOCASE UNIQUE,
               color      TEXT NOT NULL DEFAULT '#7719aa',
               created_at TEXT NOT NULL
           )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS page_tags (
               page_id INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
               tag_id  INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
               PRIMARY KEY (page_id, tag_id)
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_page_tags_tag ON page_tags(tag_id, page_id)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_tags_name ON tags(name)")


def _fts_tags_sql(page_expr: str) -> str:
    return (
        "COALESCE((SELECT group_concat(t.name, ' ') FROM page_tags pt "
        f"JOIN tags t ON t.id = pt.tag_id WHERE pt.page_id = {page_expr}), '')"
    )


def _m004_full_text(conn: sqlite3.Connection) -> None:
    """建立 FTS5 索引与同步触发器。

    个别 SQLite 构建没有 FTS5；这种情况下保留 LIKE 搜索兜底，不阻断其他迁移。
    """
    try:
        conn.execute(
            "CREATE VIRTUAL TABLE IF NOT EXISTS pages_fts USING fts5(title, text, tags, tokenize='unicode61')"
        )
    except sqlite3.OperationalError as error:
        if "fts5" not in str(error).lower():
            raise
        return

    triggers = (
        """CREATE TRIGGER IF NOT EXISTS pages_fts_ai AFTER INSERT ON pages BEGIN
               INSERT INTO pages_fts(rowid, title, text, tags)
               VALUES (new.id, new.title, new.text, '');
           END""",
        """CREATE TRIGGER IF NOT EXISTS pages_fts_ad AFTER DELETE ON pages BEGIN
               DELETE FROM pages_fts WHERE rowid = old.id;
           END""",
        f"""CREATE TRIGGER IF NOT EXISTS pages_fts_au AFTER UPDATE OF title, text ON pages BEGIN
               UPDATE pages_fts
               SET title = new.title, text = new.text, tags = {_fts_tags_sql('new.id')}
               WHERE rowid = new.id;
           END""",
        f"""CREATE TRIGGER IF NOT EXISTS page_tags_fts_ai AFTER INSERT ON page_tags BEGIN
               UPDATE pages_fts SET tags = {_fts_tags_sql('new.page_id')} WHERE rowid = new.page_id;
           END""",
        f"""CREATE TRIGGER IF NOT EXISTS page_tags_fts_ad AFTER DELETE ON page_tags BEGIN
               UPDATE pages_fts SET tags = {_fts_tags_sql('old.page_id')} WHERE rowid = old.page_id;
           END""",
        f"""CREATE TRIGGER IF NOT EXISTS tags_fts_au AFTER UPDATE OF name ON tags BEGIN
               UPDATE pages_fts SET tags = {_fts_tags_sql('pt.page_id')}
               FROM page_tags pt WHERE pt.tag_id = new.id AND pages_fts.rowid = pt.page_id;
           END""",
    )
    for trigger in triggers:
        try:
            conn.execute(trigger)
        except sqlite3.OperationalError:
            # tags_fts_au 使用了 UPDATE ... FROM，旧 SQLite 可能不支持；
            # 其余触发器仍可用，标签重命名时会在 Store 层重建索引。
            if "tags_fts_au" not in trigger:
                raise

    conn.execute("DELETE FROM pages_fts")
    conn.execute(
        f"""INSERT INTO pages_fts(rowid, title, text, tags)
            SELECT p.id, p.title, p.text, {_fts_tags_sql('p.id')} FROM pages p"""
    )


def _m005_assets(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS assets (
               id         INTEGER PRIMARY KEY AUTOINCREMENT,
               name       TEXT NOT NULL UNIQUE,
               sha256     TEXT NOT NULL DEFAULT '',
               size       INTEGER NOT NULL DEFAULT 0,
               width      INTEGER,
               height     INTEGER,
               mime       TEXT,
               created_at TEXT NOT NULL
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_assets_hash ON assets(sha256)")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS page_assets (
               page_id  INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
               asset_id INTEGER NOT NULL REFERENCES assets(id) ON DELETE CASCADE,
               kind     TEXT NOT NULL DEFAULT 'image',
               PRIMARY KEY (page_id, asset_id, kind)
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_page_assets_asset ON page_assets(asset_id)")


def _m006_templates(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS templates (
               id          INTEGER PRIMARY KEY AUTOINCREMENT,
               name        TEXT NOT NULL COLLATE NOCASE UNIQUE,
               description TEXT NOT NULL DEFAULT '',
               title       TEXT NOT NULL DEFAULT '',
               html        TEXT NOT NULL DEFAULT '',
               builtin     INTEGER NOT NULL DEFAULT 0,
               sort        INTEGER NOT NULL DEFAULT 0,
               created_at  TEXT NOT NULL
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_templates_sort ON templates(sort, id)")


def _m007_repair_fts_tag_trigger(conn: sqlite3.Connection) -> None:
    """修复 1.3 开发期标签重命名触发器的作用域问题，并重建一次索引。"""
    if not _has_table(conn, "pages_fts"):
        return
    conn.execute("DROP TRIGGER IF EXISTS tags_fts_au")
    conn.execute(
        """CREATE TRIGGER IF NOT EXISTS tags_fts_au AFTER UPDATE OF name ON tags BEGIN
               UPDATE pages_fts
               SET tags = COALESCE((
                       SELECT group_concat(t.name, ' ') FROM page_tags x
                       JOIN tags t ON t.id = x.tag_id WHERE x.page_id = pages_fts.rowid
                   ), '')
               WHERE rowid IN (SELECT page_id FROM page_tags WHERE tag_id = new.id);
           END"""
    )
    conn.execute("DELETE FROM pages_fts")
    conn.execute(
        f"""INSERT INTO pages_fts(rowid, title, text, tags)
            SELECT p.id, p.title, p.text, {_fts_tags_sql('p.id')} FROM pages p"""
    )


def _m008_saved_searches(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS searches (
               id           INTEGER PRIMARY KEY AUTOINCREMENT,
               name         TEXT NOT NULL DEFAULT '' COLLATE NOCASE,
               query        TEXT NOT NULL DEFAULT '',
               tag_id       INTEGER REFERENCES tags(id) ON DELETE SET NULL,
               created_at   TEXT NOT NULL,
               last_used_at TEXT NOT NULL
           )"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS idx_searches_last_used ON searches(last_used_at)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_searches_name ON searches(name)")


def _m009_page_history(conn: sqlite3.Connection) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS page_revisions (
               id         INTEGER PRIMARY KEY AUTOINCREMENT,
               page_id    INTEGER NOT NULL REFERENCES pages(id) ON DELETE CASCADE,
               title      TEXT NOT NULL DEFAULT '',
               html       TEXT NOT NULL DEFAULT '',
               text       TEXT NOT NULL DEFAULT '',
               ink        TEXT NOT NULL DEFAULT '{}',
               objects    TEXT NOT NULL DEFAULT '{}',
               created_at TEXT NOT NULL
           )"""
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_page_revisions_page ON page_revisions(page_id, id)"
    )


def _m010_templates_canvas_and_search_filters(conn: sqlite3.Connection) -> None:
    template_columns = _columns(conn, "templates")
    if "ink" not in template_columns:
        conn.execute("ALTER TABLE templates ADD COLUMN ink TEXT NOT NULL DEFAULT '{}'")
    if "objects" not in template_columns:
        conn.execute("ALTER TABLE templates ADD COLUMN objects TEXT NOT NULL DEFAULT '{}'")
    search_columns = _columns(conn, "searches")
    if "notebook_id" not in search_columns:
        conn.execute("ALTER TABLE searches ADD COLUMN notebook_id INTEGER")
    if "section_id" not in search_columns:
        conn.execute("ALTER TABLE searches ADD COLUMN section_id INTEGER")
    if "days" not in search_columns:
        conn.execute("ALTER TABLE searches ADD COLUMN days INTEGER")
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_pages_active_updated ON pages(deleted, updated_at DESC)"
    )
    conn.execute(
        "CREATE INDEX IF NOT EXISTS idx_pages_active_section ON pages(deleted, section_id, updated_at DESC)"
    )


def _m011_template_categories(conn: sqlite3.Connection) -> None:
    columns = _columns(conn, "templates")
    if "category" not in columns:
        conn.execute("ALTER TABLE templates ADD COLUMN category TEXT NOT NULL DEFAULT '未分类'")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_templates_category ON templates(category, sort, id)")


MIGRATIONS = (
    Migration(1, "基础表", _m001_base),
    Migration(2, "画布字段", _m002_canvas_columns),
    Migration(3, "标签", _m003_tags),
    Migration(4, "全文搜索", _m004_full_text),
    Migration(5, "资源表", _m005_assets),
    Migration(6, "页面模板", _m006_templates),
    Migration(7, "修复标签全文索引", _m007_repair_fts_tag_trigger),
    Migration(8, "保存搜索与最近搜索", _m008_saved_searches),
    Migration(9, "页面历史版本", _m009_page_history),
    Migration(10, "模板画布与搜索筛选", _m010_templates_canvas_and_search_filters),
    Migration(11, "模板分类", _m011_template_categories),
)


def migrate(conn: sqlite3.Connection, db_path: Path | str, backup_dir: Path | str) -> int:
    """把数据库升级到最新版本，返回升级前的版本。"""
    db_path = Path(db_path)
    backup_dir = Path(backup_dir)
    version = current_version(conn)
    if version > SCHEMA_VERSION:
        raise RuntimeError(
            f"这个数据库来自更新版本的 PyNote（版本 {version}），当前程序只支持到 {SCHEMA_VERSION}。"
        )
    if version == SCHEMA_VERSION:
        return version

    had_data = _has_table(conn, "pages")
    if had_data:
        _backup_before_migration(conn, db_path, backup_dir, version)

    try:
        conn.execute("BEGIN IMMEDIATE")
        conn.execute(
            """CREATE TABLE IF NOT EXISTS schema_meta (
                   key   TEXT PRIMARY KEY,
                   value TEXT NOT NULL
               )"""
        )
        for migration in MIGRATIONS:
            if migration.version > version:
                migration.apply(conn)
        conn.execute(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES('schema_version', ?)",
            (str(SCHEMA_VERSION),),
        )
        conn.execute(
            "INSERT OR REPLACE INTO schema_meta(key, value) VALUES('migrated_at', ?)",
            (datetime.now().strftime("%Y-%m-%dT%H:%M:%S"),),
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    return version


def has_fts5(conn: sqlite3.Connection) -> bool:
    return _has_table(conn, "pages_fts")


def table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return _has_table(conn, name)
