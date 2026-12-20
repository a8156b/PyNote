from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pynote.store import Store


class SavedSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-saved-search-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        book = self.store.create_notebook("工作")
        self.section = self.store.create_section(book, "计划")
        page = self.store.create_page(self.section, "页面", "<p>内容</p>", "内容")
        self.store.set_page_tags(page, ["重要"])
        self.tag_id = self.store.list_tags()[0]["id"]

    def tearDown(self) -> None:
        self.store.close()

    def test_save_then_reuse_and_rename(self) -> None:
        search_id = self.store.save_search("重要搜索", "计划", self.tag_id)
        saved = self.store.list_saved_searches()
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["name"], "重要搜索")
        self.assertEqual(saved[0]["tag_name"], "重要")

        self.store.touch_search("计划", self.tag_id)
        self.assertEqual(self.store.list_recent_searches(), [])
        self.store.save_search("重要搜索", "新关键词", self.tag_id)
        saved = self.store.list_saved_searches()
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["id"], search_id)
        self.assertEqual(saved[0]["query"], "新关键词")

    def test_recent_searches_are_available_and_deduplicated(self) -> None:
        self.store.touch_search("alpha", None)
        self.store.touch_search("alpha", None)
        self.store.touch_search("", self.tag_id)
        recent = self.store.list_recent_searches()
        self.assertEqual(len(recent), 2)
        self.assertEqual({row["query"] for row in recent}, {"alpha", ""})
        self.store.touch_search("", self.tag_id)
        self.assertEqual(len(self.store.list_recent_searches()), 2)

    def test_recent_becomes_saved(self) -> None:
        self.store.touch_search("alpha", None)
        search_id = self.store.save_search("A 搜索", "alpha", None)
        self.assertEqual(self.store.list_recent_searches(), [])
        self.assertEqual(self.store.list_saved_searches()[0]["id"], search_id)

    def test_tag_deletion_keeps_saved_search(self) -> None:
        search_id = self.store.save_search("带标签", "计划", self.tag_id)
        self.store.delete_tag(self.tag_id)
        saved = self.store.get_search(search_id)
        self.assertIsNotNone(saved)
        self.assertIsNone(saved["tag_id"])
        self.assertEqual(saved["query"], "计划")

    def test_save_requires_name_and_condition(self) -> None:
        with self.assertRaises(ValueError):
            self.store.save_search("", "计划", None)
        with self.assertRaises(ValueError):
            self.store.save_search("空搜索", "", None)


if __name__ == "__main__":
    unittest.main()
