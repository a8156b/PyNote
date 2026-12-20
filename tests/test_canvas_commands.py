from __future__ import annotations

import base64
import tempfile
import unittest
from pathlib import Path

from PySide6.QtCore import QPointF
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication

from pynote.canvas_commands import StrokeAdded, geometry_of
from pynote.config import ASSET_DIR
from pynote.drawing import Stroke
from pynote.main_window import MainWindow
from pynote.store import Store

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class CanvasCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-canvas-command-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        self.store.ensure_seed()
        self.window = MainWindow(self.store)
        self.window.show()
        self.overlay = self.window.editor.ink_overlay
        ASSET_DIR.mkdir(parents=True, exist_ok=True)
        self.asset_name = "history-test.png"
        (ASSET_DIR / self.asset_name).write_bytes(PNG_1X1)

    def tearDown(self) -> None:
        self.window.close()
        self.store.close()

    def test_image_add_remove_geometry_undo_redo(self) -> None:
        self.assertFalse(self.overlay.can_undo())
        self.overlay.add_image(self.asset_name, 50, 50, 10, 10)
        self.assertEqual(len(self.overlay.objects), 1)
        self.assertTrue(self.overlay.can_undo())
        self.assertTrue(self.window.editor.ink_undo_btn.isEnabled())
        self.assertFalse(self.window.editor.ink_redo_btn.isEnabled())
        self.overlay.undo()
        self.assertEqual(len(self.overlay.objects), 0)
        self.assertTrue(self.window.editor.ink_redo_btn.isEnabled())
        self.overlay.redo()
        self.assertEqual(len(self.overlay.objects), 1)

        data = self.overlay.objects[0]
        before = geometry_of(data)
        data["x"] = 60.0
        data["w"] = 80.0
        self.overlay.record_object_geometry(data, before, geometry_of(data))
        self.overlay.undo()
        self.assertEqual(geometry_of(data), before)
        self.overlay.redo()
        self.assertEqual(geometry_of(data), (60.0, 10.0, 80.0, 50.0))

        item = self.overlay.image_items[0]
        self.overlay.remove_image_item(item)
        self.assertEqual(len(self.overlay.objects), 0)
        self.overlay.undo()
        self.assertEqual(len(self.overlay.objects), 1)
        self.assertEqual(len(self.overlay.image_items), 1)

    def test_stroke_and_clear_undo_redo(self) -> None:
        stroke = Stroke([QPointF(1, 1), QPointF(5, 5)], QColor("#7719aa"), 2.0)
        self.overlay.strokes.append(stroke)
        self.overlay._record(StrokeAdded(stroke))
        self.overlay.undo()
        self.assertEqual(self.overlay.strokes, [])
        self.overlay.redo()
        self.assertEqual(len(self.overlay.strokes), 1)

        self.overlay.clear_ink()
        self.assertEqual(self.overlay.strokes, [])
        self.overlay.undo()
        self.assertEqual(len(self.overlay.strokes), 1)
        self.overlay.redo()
        self.assertEqual(self.overlay.strokes, [])


if __name__ == "__main__":
    unittest.main()
