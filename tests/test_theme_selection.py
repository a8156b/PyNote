from __future__ import annotations

import unittest

from pynote.theme import LIGHT_THEME


class SelectionThemeTests(unittest.TestCase):
    def test_list_selected_item_has_contrasting_colors(self) -> None:
        qss = LIGHT_THEME.qss()
        self.assertIn("QListWidget::item:selected", qss)
        self.assertIn("background: #f0e6f8", qss)
        self.assertIn("color: #7719aa", qss)
        self.assertIn("QListWidget#TemplateList::item:selected", qss)


if __name__ == "__main__":
    unittest.main()
