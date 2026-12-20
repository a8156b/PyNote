from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PySide6.QtGui import QTextDocument
from PySide6.QtWidgets import QApplication

from pynote.outline import extract_headings_from_html
from pynote.store import Store
from pynote.todo_service import find_todo_position, toggle_todo_in_page


class TodoOutlineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-todo-outline-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        self.book = self.store.create_notebook("工作")
        self.section = self.store.create_section(self.book, "计划")
        self.other_section = self.store.create_section(self.book, "其他")

    def tearDown(self) -> None:
        self.store.close()

    def test_extract_three_heading_levels(self) -> None:
        html = (
            '<p style="font-size:20pt; font-weight:700;">一级</p>'
            '<p style="font-size:15.5pt; font-weight:700;">二级</p>'
            '<p style="font-size:13pt; font-weight:700;">三级</p>'
            '<p>正文</p>'
        )
        headings = extract_headings_from_html(html)
        self.assertEqual([h["level"] for h in headings], [1, 2, 3])
        self.assertEqual([h["text"] for h in headings], ["一级", "二级", "三级"])

    def test_toggle_todo_across_line_separators_and_legacy_marker(self) -> None:
        html = "<p>☐ 第一项<br>◯ 第二项</p><p>☐ 第三项</p>"
        page = {"html": html, "text": "☐ 第一项\n◯ 第二项\n☐ 第三项"}
        updated = toggle_todo_in_page(page, 1, "第二项")
        self.assertIsNotNone(updated)
        self.assertIn("⬤ 第二项", updated[1])
        self.assertNotIn("◯ 第二项", updated[1])
        self.assertIn("☐ 第一项", updated[1])

    def test_find_todo_position_for_br_lines(self) -> None:
        document = QTextDocument()
        document.setHtml("<p>☐ 第一项<br>☐ 第二项</p>")
        position = find_todo_position(document, 1, "第二项")
        self.assertIsNotNone(position)
        self.assertEqual(document.characterAt(position), "☐")

    def test_store_collects_incomplete_todos_with_filters(self) -> None:
        page = self.store.create_page(
            self.section,
            "待办页",
            "<p>☐ 未完成<br>☑ 已完成<br>◯ 圆形</p>",
            "☐ 未完成\n☑ 已完成\n◯ 圆形",
        )
        self.store.create_page(self.other_section, "另一页", "<p>△ 三角</p>", "△ 三角")
        todos = self.store.list_todos()
        self.assertEqual({todo["content"] for todo in todos}, {"未完成", "圆形", "三角"})
        section_todos = self.store.list_todos(section_id=self.section)
        self.assertEqual({todo["content"] for todo in section_todos}, {"未完成", "圆形"})
        all_todos = self.store.list_todos(include_done=True)
        self.assertIn("已完成", {todo["content"] for todo in all_todos})
        self.assertTrue(any(todo["page_id"] == page for todo in all_todos))

    def test_batch_move_and_soft_delete(self) -> None:
        first = self.store.create_page(self.section, "一")
        second = self.store.create_page(self.section, "二")
        moved = self.store.move_pages([first, second], self.other_section)
        self.assertEqual(moved, 2)
        ids = {page["id"] for page in self.store.list_pages(self.other_section)}
        self.assertTrue({first, second}.issubset(ids))
        self.store.soft_delete_page(first)
        self.store.soft_delete_page(second)
        remaining = {page["id"] for page in self.store.list_pages(self.other_section)}
        self.assertFalse({first, second} & remaining)


if __name__ == "__main__":
    unittest.main()
