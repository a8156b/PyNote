from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pynote.store import Store


class TagSearchTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-search-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        book = self.store.create_notebook("工作")
        self.section = self.store.create_section(book, "项目")
        self.alpha = self.store.create_page(
            self.section, "Alpha 计划", "<p>正文 apple 中文关键词</p>", "正文 apple 中文关键词"
        )
        self.beta = self.store.create_page(
            self.section, "Beta 记录", "<p>banana 内容</p>", "banana 内容"
        )

    def tearDown(self) -> None:
        self.store.close()

    def test_tags_are_case_insensitive_and_deduplicated(self) -> None:
        names = self.store.set_page_tags(self.alpha, ["Work", "work", " 工作 ", ""])
        self.assertEqual(names, ["Work", "工作"])
        self.assertEqual(len(self.store.tags_for_page(self.alpha)), 2)
        self.assertEqual(self.store.list_tags()[0]["page_count"], 1)
        page = self.store.get_page(self.alpha)
        self.assertIn("Work", page["tags"])
        self.assertIn("工作", page["tags"])

    def test_search_title_body_and_tags(self) -> None:
        self.store.set_page_tags(self.alpha, ["Work"])
        self.assertEqual([row["id"] for row in self.store.search("Alpha")], [self.alpha])
        self.assertEqual([row["id"] for row in self.store.search("apple")], [self.alpha])
        self.assertEqual([row["id"] for row in self.store.search("中文关键词")], [self.alpha])
        self.assertEqual([row["id"] for row in self.store.search("Work")], [self.alpha])

    def test_search_updates_after_page_edit(self) -> None:
        self.store.update_page(self.alpha, text="葡萄 grape", html="<p>葡萄 grape</p>")
        self.assertEqual([row["id"] for row in self.store.search("grape")], [self.alpha])
        self.assertEqual(self.store.search("apple"), [])

    def test_tag_filter_and_rename(self) -> None:
        self.store.set_page_tags(self.alpha, ["Work"])
        self.store.set_page_tags(self.beta, ["Life"])
        tag = next(tag for tag in self.store.list_tags() if tag["name"] == "Work")
        self.assertEqual([row["id"] for row in self.store.search("", tag_id=tag["id"])], [self.alpha])
        self.assertEqual([row["id"] for row in self.store.list_pages_by_tag(tag["id"])], [self.alpha])
        self.store.rename_tag(tag["id"], "Office")
        self.assertEqual([row["id"] for row in self.store.search("Office")], [self.alpha])
        self.assertEqual(self.store.search("Work"), [])
        self.assertEqual([row["id"] for row in self.store.search("Life")], [self.beta])

    def test_delete_tag_removes_filter(self) -> None:
        self.store.set_page_tags(self.beta, ["Life"])
        tag = next(tag for tag in self.store.list_tags() if tag["name"] == "Life")
        self.store.delete_tag(tag["id"])
        self.assertEqual(self.store.list_tags(), [])
        self.assertEqual(self.store.list_pages_by_tag(tag["id"]), [])

    def test_like_search_fallback_without_fts(self) -> None:
        self.store._fts_available = False
        self.assertEqual([row["id"] for row in self.store.search("apple")], [self.alpha])
        self.assertEqual([row["id"] for row in self.store.search("中文关键词")], [self.alpha])

    def test_reorder_notebooks_and_sections(self) -> None:
        second_book = self.store.create_notebook("生活")
        second_section = self.store.create_section(second_book, "第二分区")
        self.store.reorder_notebooks([second_book, self.store.list_notebooks()[0]["id"]])
        self.assertEqual(self.store.list_notebooks()[0]["id"], second_book)
        self.store.reorder_sections(second_book, [second_section])
        self.assertEqual(self.store.list_sections(second_book)[0]["id"], second_section)


if __name__ == "__main__":
    unittest.main()
