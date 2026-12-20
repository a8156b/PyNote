from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDropEvent
from PySide6.QtWidgets import QApplication, QDialog

from pynote.canvas import FloatingFileItem
from pynote.config import ASSET_DIR
from pynote.dialogs import AttachmentDialog
from pynote.main_window import MainWindow
from pynote.renderer import PageRenderer
from pynote.store import Store


class _FakeAttachmentDialog:
    copy = True

    def __init__(self, *args, **kwargs) -> None:
        pass

    def exec(self):
        return QDialog.Accepted

    def copy_to_library(self):
        return type(self).copy


class AttachmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-attachment-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        self.store.ensure_seed()
        self.window = MainWindow(self.store)
        self.window.show()
        self.overlay = self.window.editor.ink_overlay

    def tearDown(self) -> None:
        self.window.close()
        self.store.close()

    def test_file_card_supports_undo_redo(self) -> None:
        source = Path(tempfile.mkdtemp()) / "report.txt"
        source.write_text("attachment", encoding="utf-8")
        self.overlay.add_file("report.txt", path=str(source), size=10, x=10, y=20)
        self.assertEqual(len(self.overlay.objects), 1)
        self.assertIsInstance(self.overlay.image_items[0], FloatingFileItem)
        self.assertEqual(self.overlay.objects[0]["type"], "file")
        self.overlay.undo()
        self.assertEqual(self.overlay.objects, [])
        self.overlay.redo()
        self.assertEqual(len(self.overlay.objects), 1)
        self.assertIsInstance(self.overlay.image_items[0], FloatingFileItem)

    def test_renderer_draws_file_card(self) -> None:
        page = {
            "title": "附件页",
            "html": "<p>正文</p>",
            "created_at": "2025-01-01T00:00:00",
            "objects": json.dumps(
                {
                    "v": 2,
                    "width": 600,
                    "items": [
                        {
                            "id": "f1",
                            "type": "file",
                            "name": "report.pdf",
                            "path": str(Path(tempfile.mkdtemp()) / "report.pdf"),
                            "x": 20,
                            "y": 20,
                            "w": 280,
                            "h": 76,
                        }
                    ],
                }
            ),
        }
        renderer = PageRenderer(page)
        self.assertTrue(renderer.has_canvas)
        self.assertFalse(renderer.render_image(scale=1).isNull())

    def test_copied_attachment_registers_file_asset(self) -> None:
        source = Path(tempfile.mkdtemp()) / "notes.pdf"
        source.write_bytes(b"%PDF-1.4 test attachment")
        stored = "test-attachment.pdf"
        self.store.asset_dir.mkdir(parents=True, exist_ok=True)
        (self.store.asset_dir / stored).write_bytes(source.read_bytes())
        page_id = self.window.active_page_id
        objects = json.dumps(
            {
                "v": 2,
                "width": 600,
                "items": [
                    {
                        "id": "f1",
                        "type": "file",
                        "name": "notes.pdf",
                        "asset": stored,
                        "path": "",
                        "size": source.stat().st_size,
                        "x": 20,
                        "y": 20,
                        "w": 280,
                        "h": 76,
                    }
                ],
            }
        )
        self.store.update_page(page_id, objects=objects)
        self.store.sync_page_assets(page_id)
        assets = [asset for asset in self.store.list_assets() if asset["name"] == stored]
        self.assertEqual(len(assets), 1)
        kind = self.store.conn.execute(
            "SELECT kind FROM page_assets WHERE page_id = ? AND asset_id = ?",
            (page_id, assets[0]["id"]),
        ).fetchone()
        self.assertEqual(kind[0], "file")

    def test_editor_inserts_copied_attachment(self) -> None:
        source = Path(tempfile.mkdtemp()) / "hello.txt"
        source.write_text("hello attachment", encoding="utf-8")
        _FakeAttachmentDialog.copy = True
        with patch("pynote.editor_insert.AttachmentDialog", _FakeAttachmentDialog):
            self.window.editor._insert_attachments([str(source)])
        self.assertEqual(len(self.overlay.objects), 1)
        data = self.overlay.objects[0]
        self.assertTrue(data["asset"])
        self.assertTrue((ASSET_DIR / data["asset"]).exists())
        self.assertTrue(self.window.editor.local_commands.get("insert.attachment"))

    def test_attachment_dialog_default_is_copy(self) -> None:
        dialog = AttachmentDialog(None, [str(Path(tempfile.mkdtemp()) / "a.pdf")])
        self.assertTrue(dialog.copy_to_library())

    def test_editor_inserts_linked_attachment(self) -> None:
        source = Path(tempfile.mkdtemp()) / "linked.txt"
        source.write_text("linked attachment", encoding="utf-8")
        _FakeAttachmentDialog.copy = False
        with patch("pynote.editor_insert.AttachmentDialog", _FakeAttachmentDialog):
            self.window.editor._insert_attachments([str(source)])
        data = self.overlay.objects[0]
        self.assertEqual(data["asset"], "")
        self.assertEqual(Path(data["path"]), source.resolve())

    def test_drop_non_image_file_inserts_attachment(self) -> None:
        source = Path(tempfile.mkdtemp()) / "dropped.txt"
        source.write_text("dropped attachment", encoding="utf-8")
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(source))])
        event = QDropEvent(
            QPointF(40, 40),
            Qt.CopyAction,
            mime,
            Qt.LeftButton,
            Qt.NoModifier,
        )
        _FakeAttachmentDialog.copy = True
        with patch("pynote.editor_insert.AttachmentDialog", _FakeAttachmentDialog):
            self.window.editor.editor.dropEvent(event)
        self.assertEqual(len(self.overlay.objects), 1)
        self.assertEqual(self.overlay.objects[0]["name"], "dropped.txt")


if __name__ == "__main__":
    unittest.main()
