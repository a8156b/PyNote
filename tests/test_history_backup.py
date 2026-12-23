from __future__ import annotations

import base64
import json
import tempfile
import unittest
from pathlib import Path

from PySide6.QtWidgets import QApplication

from pynote.recovery import RecoveryJournal
from pynote import asset_codec
from pynote.store import Store, StoreLockedError, database_is_encrypted

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class HistoryBackupTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="pynote-history-"))
        self.store = Store(self.root / "notes.db", self.root / "backups", self.root / "assets")
        book = self.store.create_notebook("工作")
        section = self.store.create_section(book, "分区")
        self.page_id = self.store.create_page(section, "页面", "<p>v1</p>", "v1")
        self.asset_dir = self.root / "assets"

    def tearDown(self) -> None:
        self.store.close()

    def test_revisions_restore_previous_content(self) -> None:
        self.store.update_page(self.page_id, html="<p>v2</p>", text="v2")
        self.store.update_page(self.page_id, html="<p>v3</p>", text="v3")
        revisions = self.store.list_revisions(self.page_id)
        self.assertTrue(revisions)
        self.assertEqual(revisions[0]["text"], "v2")
        self.store.restore_revision(int(revisions[0]["id"]))
        page = self.store.get_page(self.page_id)
        self.assertEqual(page["text"], "v2")
        self.assertEqual(page["html"], "<p>v2</p>")

    def test_backup_export_and_restore(self) -> None:
        self.store.set_page_tags(self.page_id, ["重要"])
        target = self.root / "backup.zip"
        self.store.export_backup(target, "1.6.0")
        self.assertTrue(target.exists())
        self.store.update_page(self.page_id, html="<p>changed</p>", text="changed")
        self.store.soft_delete_page(self.page_id)
        self.store.restore_backup(target)
        self.assertIsNotNone(self.store.get_page(self.page_id))
        self.assertEqual(self.store.get_page(self.page_id)["text"], "v1")
        self.assertEqual(self.store.get_page(self.page_id)["deleted"], 0)
        self.assertTrue(list((self.root / "backups").glob("notes-before-restore-*.db")))

    def test_integrity_and_orphan_cleanup(self) -> None:
        used = "used.png"
        orphan = "orphan.png"
        (self.asset_dir / used).write_bytes(PNG_1X1)
        (self.asset_dir / orphan).write_bytes(PNG_1X1)
        self.store.update_page(
            self.page_id,
            objects=json.dumps(
                {
                    "v": 2,
                    "width": 600,
                    "items": [
                        {"id": "i1", "name": used, "x": 10, "y": 10, "w": 50, "h": 50}
                    ],
                }
            ),
        )
        self.store.register_asset(used, self.page_id)
        self.store.register_asset(orphan)
        report = self.store.integrity_report()
        self.assertTrue(report["ok"])
        self.assertIn(orphan, {item["name"] for item in report["orphan_assets"]})
        removed, _freed = self.store.cleanup_orphan_assets()
        self.assertGreaterEqual(removed, 1)
        self.assertTrue((self.asset_dir / used).exists())
        self.assertFalse((self.asset_dir / orphan).exists())

    def test_recovery_journal_round_trip(self) -> None:
        journal = RecoveryJournal(self.root / "recovery")
        journal.write(self.page_id, {"title": "恢复标题", "html": "<p>x</p>", "text": "x"})
        pending = journal.pending()
        self.assertEqual(len(pending), 1)
        self.assertEqual(pending[0]["title"], "恢复标题")
        journal.clear(self.page_id)
        self.assertEqual(journal.pending(), [])

    def test_encryption_round_trip_and_encrypted_backup(self) -> None:
        (self.asset_dir / "secret.png").write_bytes(PNG_1X1)
        self.store.register_asset("secret.png", self.page_id)
        self.store.enable_encryption("pass1234")
        self.assertTrue(database_is_encrypted(self.root / "notes.db"))
        self.assertTrue((self.asset_dir / "secret.png").read_bytes().startswith(b"PyNoteEnc1"))
        self.assertFalse(asset_codec.load_image("secret.png", self.asset_dir).isNull())
        journal = RecoveryJournal(self.root / "recovery")
        journal.write(self.page_id, {"title": "加密日志"})
        self.assertTrue((self.root / "recovery" / f"page-{self.page_id}.json").read_bytes().startswith(b"PyNoteEnc1"))
        self.assertEqual(journal.pending()[0]["title"], "加密日志")
        backup = self.root / "encrypted-backup.zip"
        self.store.export_backup(backup, "1.6.0")
        self.assertTrue(self.store.backup_manifest(backup)["encrypted"])
        self.store.close()
        with self.assertRaises(StoreLockedError):
            Store(self.root / "notes.db", self.root / "backups", self.asset_dir)
        with self.assertRaises(StoreLockedError):
            Store(self.root / "notes.db", self.root / "backups", self.asset_dir, password="wrong")
        reopened = Store(
            self.root / "notes.db", self.root / "backups", self.asset_dir, password="pass1234"
        )
        self.assertEqual(reopened.get_page(self.page_id)["text"], "v1")
        self.assertFalse(asset_codec.load_image("secret.png", self.asset_dir).isNull())
        reopened.disable_encryption()
        self.assertFalse(database_is_encrypted(self.root / "notes.db"))
        self.assertTrue((self.asset_dir / "secret.png").read_bytes().startswith(b"\x89PNG"))
        reopened.close()


if __name__ == "__main__":
    unittest.main()
