from __future__ import annotations

import base64
import json
import tempfile
import unittest
from pathlib import Path

from pynote.store import Store

PNG_1X1 = base64.b64decode(
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
)


class TemplateAssetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="pynote-template-"))
        self.assets = self.root / "assets"
        self.assets.mkdir()
        self.store = Store(self.root / "notes.db", self.root / "backups", self.assets)
        notebook = self.store.create_notebook("笔记本")
        self.section = self.store.create_section(notebook, "分区")

    def tearDown(self) -> None:
        self.store.close()

    def test_builtin_templates_are_seeded(self) -> None:
        names = [template["name"] for template in self.store.list_templates()]
        for name in ("会议记录", "周报", "读书笔记", "待办清单", "日记"):
            self.assertIn(name, names)

    def test_create_page_from_template_replaces_date(self) -> None:
        template = next(t for t in self.store.list_templates() if t["name"] == "会议记录")
        page_id = self.store.create_page_from_template(self.section, template["id"])
        self.assertIsNotNone(page_id)
        page = self.store.get_page(page_id)
        self.assertIn("会议记录", page["title"])
        self.assertNotIn("{date}", page["html"])
        self.assertIn("会议信息", page["html"])

    def test_custom_template_and_duplicate_name(self) -> None:
        template_id = self.store.create_template("我的模板", "说明", "<p>内容</p>")
        self.assertEqual(self.store.get_template(template_id)["name"], "我的模板")
        with self.assertRaises(Exception):
            self.store.create_template("我的模板", "重复", "<p>x</p>")

    def test_asset_registry_reads_dimensions_and_references(self) -> None:
        name = "one.png"
        (self.assets / name).write_bytes(PNG_1X1)
        objects = json.dumps([{"id": "a", "name": name, "x": 1, "y": 2, "w": 10, "h": 10}])
        page_id = self.store.create_page(self.section, "图片页", "", "", at_top=False)
        self.store.update_page(page_id, objects=objects)
        self.store.sync_page_assets(page_id)
        asset = next(asset for asset in self.store.list_assets() if asset["name"] == name)
        self.assertEqual((asset["width"], asset["height"]), (1, 1))
        self.assertEqual(asset["size"], len(PNG_1X1))
        self.assertEqual(self.store.list_assets()[0]["sha256"], asset["sha256"])
        self.assertEqual(self.store.orphan_assets(), [])

    def test_inline_asset_in_html_is_registered(self) -> None:
        name = "inline.png"
        (self.assets / name).write_bytes(PNG_1X1)
        page_id = self.store.create_page(
            self.section, "内联图", f'<p><img src="asset:{name}"></p>', ""
        )
        self.store.sync_page_assets(page_id)
        self.assertEqual(self.store.list_assets()[0]["name"], name)


if __name__ == "__main__":
    unittest.main()
