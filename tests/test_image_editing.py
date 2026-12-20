from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import QApplication, QDialog

from pynote.config import ASSET_DIR
from pynote.main_window import MainWindow
from pynote.store import Store


class _FakeCropDialog:
    value_result = (1, 0, 2, 1)

    def __init__(self, *args, **kwargs) -> None:
        pass

    def exec(self):
        return QDialog.Accepted

    def value(self):
        return type(self).value_result


class ImageEditingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-image-edit-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        self.store.ensure_seed()
        self.window = MainWindow(self.store)
        self.window.show()
        self.overlay = self.window.editor.ink_overlay
        ASSET_DIR.mkdir(parents=True, exist_ok=True)
        self.image_name = "image-edit-test.png"
        image = QImage(4, 2, QImage.Format_RGB32)
        image.fill(QColor("#c0392b"))
        image.setPixelColor(0, 0, QColor("#1d4ed8"))
        image.save(str(ASSET_DIR / self.image_name), "PNG")
        self.overlay.add_image(self.image_name, 100, 50, 10, 10)

    def tearDown(self) -> None:
        self.window.close()
        self.store.close()

    def test_rotate_swaps_size_and_undo_restores(self) -> None:
        item = self.overlay.image_items[0]
        before_name = item.data["name"]
        self.overlay.rotate_image_item(item, 90)
        self.assertNotEqual(item.data["name"], before_name)
        self.assertEqual((item.data["w"], item.data["h"]), (50.0, 100.0))
        self.assertEqual((item.image.width(), item.image.height()), (2, 4))
        self.overlay.undo()
        self.assertEqual(item.data["name"], before_name)
        self.assertEqual((item.data["w"], item.data["h"]), (100.0, 50.0))

    def test_flip_changes_pixels(self) -> None:
        item = self.overlay.image_items[0]
        self.assertEqual(item.image.pixelColor(0, 0).name(), "#1d4ed8")
        self.overlay.flip_image_item(item, True)
        self.assertEqual(item.image.pixelColor(item.image.width() - 1, 0).name(), "#1d4ed8")

    def test_crop_scales_geometry(self) -> None:
        item = self.overlay.image_items[0]
        with patch("pynote.canvas.CropDialog", _FakeCropDialog):
            self.overlay.crop_image_item(item)
        self.assertEqual((item.image.width(), item.image.height()), (2, 1))
        self.assertAlmostEqual(item.data["w"], 50.0)
        self.assertAlmostEqual(item.data["h"], 25.0)

    def test_lock_and_z_order_and_align(self) -> None:
        first_item = self.overlay.image_items[0]
        first = first_item.data
        self.overlay.set_object_lock(first_item, "lock_position", True)
        self.assertTrue(first["lock_position"])
        self.overlay.add_image(self.image_name, 100, 50, 20, 20)
        second_item = self.overlay.image_items[1]
        self.overlay.bring_object_to_front(first_item)
        self.assertIs(self.overlay.objects[-1], first_item.data)
        self.overlay.undo()
        self.assertIs(self.overlay.objects[0], first_item.data)
        self.overlay.align_object(second_item, "right")
        viewport = self.overlay.editor.viewport()
        self.assertAlmostEqual(second_item.data["x"], max(0.0, viewport.width() - 100.0))


if __name__ == "__main__":
    unittest.main()
