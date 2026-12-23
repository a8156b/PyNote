from __future__ import annotations

import tempfile
import unittest
import uuid
from pathlib import Path

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent
from PySide6.QtWidgets import QApplication

from pynote import asset_codec
from pynote.config import ASSET_DIR
from pynote.drawing import Stroke
from pynote.main_window import MainWindow
from pynote.store import Store


class SelectionFeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-selection-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        self.store.ensure_seed()
        self.window = MainWindow(self.store)
        self.window.show()
        self.overlay = self.window.editor.ink_overlay
        self.overlay._active = True

    def tearDown(self) -> None:
        self.window.close()
        self.store.close()

    def _image(self) -> str:
        name = f"{uuid.uuid4().hex}.png"
        image = QImage(4, 2, QImage.Format_RGB32)
        image.fill(QColor("#c0392b"))
        asset_codec.save_image(name, image)
        return name

    def test_image_multi_select_batch_transform_and_delete(self) -> None:
        self.overlay.add_image(self._image(), 100, 50, 10, 10)
        self.overlay.add_image(self._image(), 100, 50, 180, 120)
        first, second = self.overlay.image_items
        self.overlay.select_object(first)
        self.overlay.select_object(second, additive=True)
        self.assertTrue(self.overlay.is_object_selected(first))
        self.assertTrue(self.overlay.is_object_selected(second))
        self.overlay.align_objects(first, "left")
        self.assertEqual(first.data["x"], 0.0)
        self.assertEqual(second.data["x"], 0.0)
        self.overlay.rotate_image_items(first, 90)
        self.assertEqual((first.data["w"], first.data["h"]), (50.0, 100.0))
        self.assertEqual((second.data["w"], second.data["h"]), (50.0, 100.0))
        self.overlay.delete_image_items(first)
        self.assertEqual(self.overlay.objects, [])
        self.overlay.undo()
        self.overlay.undo()
        self.assertEqual(len(self.overlay.objects), 2)

    def test_lasso_select_move_and_delete_strokes(self) -> None:
        self.overlay.strokes = [
            Stroke([QPointF(10, 10), QPointF(20, 20)], QColor("#c0392b"), 3),
            Stroke([QPointF(300, 300), QPointF(320, 320)], QColor("#1d4ed8"), 3),
        ]
        self.overlay._selecting = True
        self.overlay._lasso_points = [QPointF(0, 0), QPointF(40, 0), QPointF(40, 40), QPointF(0, 40)]
        self.overlay._finish_lasso()
        self.assertEqual(len(self.overlay._selected_strokes), 1)

        press = QMouseEvent(
            QEvent.MouseButtonPress, QPointF(15, 15), QPointF(15, 15),
            Qt.LeftButton, Qt.LeftButton, Qt.NoModifier,
        )
        move = QMouseEvent(
            QEvent.MouseMove, QPointF(25, 25), QPointF(25, 25),
            Qt.NoButton, Qt.LeftButton, Qt.NoModifier,
        )
        release = QMouseEvent(
            QEvent.MouseButtonRelease, QPointF(25, 25), QPointF(25, 25),
            Qt.LeftButton, Qt.NoButton, Qt.NoModifier,
        )
        self.overlay.mousePressEvent(press)
        self.overlay.mouseMoveEvent(move)
        self.overlay.mouseReleaseEvent(release)
        self.assertEqual(self.overlay.strokes[0].points[0], QPointF(20, 20))

        self.overlay.delete_selected_strokes()
        self.assertEqual(len(self.overlay.strokes), 1)
        self.overlay.undo()
        self.assertEqual(len(self.overlay.strokes), 2)


if __name__ == "__main__":
    unittest.main()
