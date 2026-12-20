from __future__ import annotations

import unittest

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtWidgets import QApplication

from pynote.drawing import Stroke, paint_stroke


class StrokeStyleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def test_style_round_trip(self) -> None:
        stroke = Stroke(
            [QPointF(1, 2), QPointF(30, 40)],
            QColor("#7719aa"),
            3,
            shape="rect",
            fill="#fff2a8",
            dash=True,
            opacity=0.45,
            arrow="both",
        )
        restored = Stroke.from_dict(stroke.to_dict())
        self.assertIsNotNone(restored)
        self.assertEqual(restored.fill, "#fff2a8")
        self.assertTrue(restored.dash)
        self.assertAlmostEqual(restored.opacity, 0.45)
        self.assertEqual(restored.arrow, "both")

    def test_styled_shape_paints(self) -> None:
        image = QImage(100, 100, QImage.Format_ARGB32_Premultiplied)
        image.fill(Qt.transparent)
        painter = QPainter(image)
        paint_stroke(
            painter,
            Stroke(
                [QPointF(10, 10), QPointF(80, 80)],
                QColor("#c0392b"),
                4,
                shape="rect",
                fill="#cfe3ff",
                dash=True,
                opacity=0.45,
            ),
        )
        paint_stroke(
            painter,
            Stroke(
                [QPointF(10, 90), QPointF(90, 90)],
                QColor("#1d4ed8"),
                3,
                shape="arrow",
                arrow="both",
            ),
        )
        painter.end()
        self.assertEqual(image.pixelColor(50, 50).alpha() > 0, True)


if __name__ == "__main__":
    unittest.main()
