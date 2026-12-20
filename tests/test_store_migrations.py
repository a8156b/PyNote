from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from pynote.migrations import SCHEMA_VERSION
from pynote.store import Store

OLD_SCHEMA = """
CREATE TABLE notebooks(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    sort INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE sections(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    notebook_id INTEGER NOT NULL REFERENCES notebooks(id) ON DELETE CASCADE,
    name TEXT NOT NULL,
    color TEXT NOT NULL DEFAULT '#7719aa',
    sort INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL
);
CREATE TABLE pages(
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    section_id INTEGER NOT NULL REFERENCES sections(id) ON DELETE CASCADE,
    title TEXT NOT NULL DEFAULT '',
    html TEXT NOT NULL DEFAULT '',
    text TEXT NOT NULL DEFAULT '',
    pinned INTEGER NOT NULL DEFAULT 0,
    deleted INTEGER NOT NULL DEFAULT 0,
    deleted_at TEXT,
    sort INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
"""


class StoreMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="pynote-migration-"))
        self.db = self.root / "notes.db"
        self.backups = self.root / "backups"
        self.assets = self.root / "assets"

    def _make_old_db(self, canvas: bool) -> None:
        conn = sqlite3.connect(self.db)
        conn.executescript(OLD_SCHEMA)
        if canvas:
            conn.execute("ALTER TABLE pages ADD COLUMN ink TEXT NOT NULL DEFAULT '{}'")
            conn.execute("ALTER TABLE pages ADD COLUMN objects TEXT NOT NULL DEFAULT '{}'")
        conn.execute(
            "INSERT INTO notebooks(name, sort, created_at) VALUES('旧笔记本', 0, '2025-01-01T00:00:00')"
        )
        conn.execute(
            "INSERT INTO sections(notebook_id, name, sort, created_at) "
            "VALUES(1, '旧分区', 0, '2025-01-01T00:00:00')"
        )
        if canvas:
            conn.execute(
                """INSERT INTO pages(section_id, title, html, text, ink, objects, sort, created_at, updated_at)
                   VALUES(1, '旧页面', '<p>旧内容 hello</p>', '旧内容 hello', ?, ?, 0,
                          '2025-01-01T00:00:00', '2025-01-01T00:00:00')""",
                (
                    json.dumps([{"points": [[1, 2], [3, 4]], "color": "#000", "width": 2}]),
                    json.dumps([{"id": "x", "name": "missing.png", "x": 1, "y": 2, "w": 30, "h": 40}]),
                ),
            )
        else:
            conn.execute(
                """INSERT INTO pages(section_id, title, html, text, sort, created_at, updated_at)
                   VALUES(1, '旧页面', '<p>旧内容 hello</p>', '旧内容 hello', 0,
                          '2025-01-01T00:00:00', '2025-01-01T00:00:00')"""
            )
        conn.commit()
        conn.close()

    def test_fresh_database_gets_latest_schema(self) -> None:
        store = Store(self.db, self.backups, self.assets)
        self.assertEqual(store.schema_version, SCHEMA_VERSION)
        self.assertEqual(store.migrated_from, 0)
        tables = {
            row["name"]
            for row in store.conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
        }
        for name in ("schema_meta", "pages", "tags", "page_tags", "assets", "templates"):
            self.assertIn(name, tables)
        self.assertEqual(
            store.conn.execute("SELECT value FROM schema_meta WHERE key='schema_version'").fetchone()[0],
            str(SCHEMA_VERSION),
        )
        store.close()

    def test_unversioned_1_0_database_migrates_and_backs_up(self) -> None:
        self._make_old_db(canvas=False)
        store = Store(self.db, self.backups, self.assets)
        self.assertEqual(store.migrated_from, 0)
        columns = {row["name"] for row in store.conn.execute("PRAGMA table_info(pages)")}
        self.assertIn("ink", columns)
        self.assertIn("objects", columns)
        page = store.get_page(1)
        self.assertEqual(page["title"], "旧页面")
        self.assertIn("旧内容", page["text"])
        backups = list(self.backups.glob("notes-pre-migration-v0-*.db"))
        self.assertTrue(backups, "迁移前应生成备份")
        backup = sqlite3.connect(backups[0])
        self.assertEqual(backup.execute("SELECT title FROM pages").fetchone()[0], "旧页面")
        backup.close()
        self.assertEqual([row["title"] for row in store.search("旧内容")], ["旧页面"])
        store.close()

    def test_1_2_canvas_database_keeps_json(self) -> None:
        self._make_old_db(canvas=True)
        store = Store(self.db, self.backups, self.assets)
        page = store.get_page(1)
        self.assertTrue(page["ink"].startswith("["))
        self.assertTrue(page["objects"].startswith("["))
        self.assertEqual(store.set_page_tags(1, ["迁移"]), ["迁移"])
        self.assertEqual(store.list_tags()[0]["name"], "迁移")
        store.close()

    def test_reopen_is_idempotent(self) -> None:
        store = Store(self.db, self.backups, self.assets)
        store.close()
        before = len(list(self.backups.glob("notes-pre-migration-*.db")))
        store = Store(self.db, self.backups, self.assets)
        self.assertEqual(store.migrated_from, SCHEMA_VERSION)
        after = len(list(self.backups.glob("notes-pre-migration-*.db")))
        self.assertEqual(before, after)
        store.close()

    def test_future_schema_is_rejected(self) -> None:
        conn = sqlite3.connect(self.db)
        conn.execute("CREATE TABLE schema_meta(key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("INSERT INTO schema_meta VALUES('schema_version', '999')")
        conn.commit()
        conn.close()
        with self.assertRaises(RuntimeError):
            Store(self.db, self.backups, self.assets)

    def test_1_3_1_database_adds_saved_searches_table(self) -> None:
        store = Store(self.db, self.backups, self.assets)
        store.close()
        conn = sqlite3.connect(self.db)
        conn.execute("DROP TABLE searches")
        conn.execute("UPDATE schema_meta SET value = '7' WHERE key = 'schema_version'")
        conn.commit()
        conn.close()
        store = Store(self.db, self.backups, self.assets)
        self.assertEqual(store.migrated_from, 7)
        self.assertEqual(store.schema_version, SCHEMA_VERSION)
        self.assertIsNotNone(
            store.conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='searches'"
            ).fetchone()
        )
        self.assertTrue(list(self.backups.glob("notes-pre-migration-v7-*.db")))
        store.close()


if __name__ == "__main__":
    unittest.main()
