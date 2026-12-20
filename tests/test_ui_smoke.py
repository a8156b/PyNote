from __future__ import annotations

import json
import re
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QModelIndex, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import QApplication, QDialog, QFileDialog

from pynote.main_window import MainWindow
from pynote.search_dialog import SearchDialog
from pynote.store import Store
from pynote.todo_dashboard import TodoDashboardDialog


class _FakeDialog:
    result = []
    target = None

    def __init__(self, *args, **kwargs) -> None:
        pass

    def exec(self):
        return QDialog.Accepted

    def value(self):
        return type(self).result


class _FakeMoveDialog(_FakeDialog):
    def value(self):
        return type(self).target


class UiSmokeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="pynote-ui-"))
        self.store = Store(root / "notes.db", root / "backups", root / "assets")
        self.store.ensure_seed()
        self.window = MainWindow(self.store)
        self.window.show()

    def tearDown(self) -> None:
        self.window.close()
        self.store.close()

    def test_window_opens_with_seed_page(self) -> None:
        self.assertIsNotNone(self.window.active_page_id)
        self.assertGreater(len(self.window.page_pane.pages), 0)

    def test_command_registry_drives_global_shortcuts(self) -> None:
        self.assertEqual(self.window.commands.shortcut("search.open"), "Ctrl+E")
        self.assertEqual(self.window.commands.shortcut("outline.toggle"), "Ctrl+Shift+O")
        self.assertEqual(self.window.commands.shortcut("page.print"), "Ctrl+P")
        self.assertTrue(self.window.commands.get("page.export").enabled())
        action = self.window.commands.action("page.new", self.window)
        self.assertEqual(action.text(), "新建页面")
        self.assertEqual(action.shortcut().toString(), "Ctrl+N")

    def test_editor_local_commands_and_mixins(self) -> None:
        editor = self.window.editor
        self.assertEqual(editor.local_commands.shortcut("format.bold"), "Ctrl+B")
        self.assertEqual(editor.local_commands.shortcut("format.painter"), "Ctrl+Shift+C")
        editor.local_commands.trigger("format.painter")
        self.assertTrue(editor._format_painter_active)
        editor._disarm_format_painter()
        editor.toggle_ink_mode()
        self.assertTrue(editor._ink_mode)
        editor.toggle_ink_mode()
        self.assertFalse(editor._ink_mode)

    def test_editor_formatting_and_insert_mixins(self) -> None:
        editor = self.window.editor
        cursor = editor.editor.textCursor()
        cursor.movePosition(QTextCursor.End)
        editor.editor.setTextCursor(cursor)
        editor.insert_date()
        self.assertRegex(editor.editor.toPlainText(), r"\d{4}年\d{2}月\d{2}日")
        editor._insert_todo()
        self.assertIn("☐", editor.editor.toPlainText())
        editor._apply_style("标题 3")
        editor._toggle_bullet()
        editor.shortcut_bold()
        editor.clear_format()

    def test_editor_page_payload_feeds_renderer(self) -> None:
        payload = self.window.editor.page_payload()
        self.assertIsNotNone(payload)
        self.assertEqual(payload["id"], self.window.active_page_id)
        self.assertIn("title", payload)
        self.assertIn("html", payload)
        self.assertIn("ink", payload)

    def test_tag_view_and_return_to_section(self) -> None:
        page_id = self.window.active_page_id
        self.store.set_page_tags(page_id, ["测试标签"])
        tag = next(tag for tag in self.store.list_tags() if tag["name"] == "测试标签")
        self.window.show_tag_view(tag["id"])
        self.assertEqual(self.window.tag_filter_id, tag["id"])
        self.assertEqual(self.window.page_pane.title_label.text(), "# 测试标签")
        self.assertIn(page_id, [page["id"] for page in self.window.page_pane.pages])
        self.window.refresh()
        self.assertIsNone(self.window.tag_filter_id)
        self.assertNotEqual(self.window.page_pane.title_label.text(), "# 测试标签")

    def test_legacy_canvas_is_rewritten_as_v2(self) -> None:
        page_id = self.window.active_page_id
        self.store.update_page(
            page_id,
            ink=json.dumps([{"points": [[1, 2], [3, 4]], "color": "#000", "width": 2}]),
            objects=json.dumps([{"name": "none.png", "x": 1, "y": 1, "w": 10, "h": 10}]),
        )
        self.window._load_page(page_id)
        ink, objects = self.window.editor.canvas_state()
        self.assertEqual(json.loads(ink)["v"], 2)
        self.assertEqual(json.loads(objects)["v"], 2)

    def test_template_creation_through_store(self) -> None:
        template = next(t for t in self.store.list_templates() if t["name"] == "周报")
        page_id = self.store.create_page_from_template(self.window.active_section_id, template["id"])
        self.window.refresh(page_id=page_id)
        self.assertEqual(self.window.active_page_id, page_id)
        self.assertIn("周报", self.window.editor.title_edit.text())

    def test_notebook_drag_reorder_updates_store(self) -> None:
        first = self.window.active_notebook_id
        second = self.store.create_notebook("第二个笔记本")
        self.window.refresh(notebook_id=first)
        self.assertGreaterEqual(self.window.sidebar.notebook_list.count(), 2)
        self.window.sidebar.notebook_list.model().moveRow(QModelIndex(), 0, QModelIndex(), 2)
        self.app.processEvents()
        self.assertEqual(self.store.list_notebooks()[0]["id"], second)

    def test_page_multi_selection(self) -> None:
        items = [self.window.page_pane.list.item(i) for i in range(2)]
        self.assertTrue(all(items))
        self.window.page_pane.list.clearSelection()
        for item in items:
            item.setSelected(True)
        self.app.processEvents()
        ids = self.window.page_pane.selected_page_ids()
        self.assertEqual(len(ids), 2)
        self.assertIn("已选 2", self.window.page_pane.count_label.text())

    def test_outline_panel_jumps_to_heading(self) -> None:
        self.window.toggle_outline()
        self.app.processEvents()
        self.assertTrue(self.window.outline_dock.isVisible())
        self.assertTrue(self.window.editor.btn_outline.isChecked())
        headings = self.window.editor.headings()
        self.assertTrue(headings)
        position = headings[0]["position"]
        self.window.outline_panel.headingActivated.emit(position)
        self.assertEqual(self.window.editor.editor.textCursor().position(), position)
        self.window.toggle_outline()
        self.assertFalse(self.window.outline_dock.isVisible())

    def test_todo_dashboard_marks_todo_done(self) -> None:
        before = len(self.store.list_todos())
        dialog = TodoDashboardDialog(
            self.window,
            self.store,
            self.window.icons,
            self.window.theme,
            self.window.active_notebook_id,
            "我的笔记本",
            self.window.active_section_id,
            "快速笔记",
        )
        dialog.show()
        self.app.processEvents()
        top = dialog.tree.topLevelItem(0)
        self.assertIsNotNone(top)
        child = top.child(0)
        page_id = child.data(0, Qt.UserRole)["page_id"]
        child.setCheckState(0, Qt.Checked)
        self.app.processEvents()
        self.app.processEvents()
        self.assertTrue(dialog.did_change)
        self.assertEqual(len(self.store.list_todos()), before - 1)
        self.assertIn("☑", self.store.get_page(page_id)["text"])
        dialog.close()

    def test_batch_add_and_remove_tags(self) -> None:
        ids = [page["id"] for page in self.window.page_pane.pages[:2]]
        _FakeDialog.result = ["批量标签"]
        with patch("pynote.main_window.TagDialog", _FakeDialog):
            self.window.batch_add_tags(ids)
        for page_id in ids:
            self.assertIn("批量标签", [tag["name"] for tag in self.store.tags_for_page(page_id)])
        _FakeDialog.result = ["批量标签"]
        with patch("pynote.main_window.TagDialog", _FakeDialog):
            self.window.batch_remove_tags(ids)
        for page_id in ids:
            self.assertNotIn("批量标签", [tag["name"] for tag in self.store.tags_for_page(page_id)])

    def test_batch_move_and_delete_pages(self) -> None:
        ids = [page["id"] for page in self.window.page_pane.pages[:2]]
        target = self.store.create_section(self.window.active_notebook_id, "批量目标")
        _FakeMoveDialog.target = target
        with patch("pynote.main_window.MovePageDialog", _FakeMoveDialog):
            self.window.batch_move_pages(ids)
        moved_ids = {page["id"] for page in self.store.list_pages(target)}
        self.assertTrue(set(ids).issubset(moved_ids))

        _FakeMoveDialog.target = None
        with patch("pynote.main_window.confirm", return_value=True):
            self.window.batch_delete_pages(ids)
        remaining_ids = {page["id"] for page in self.store.list_pages(target)}
        self.assertFalse(set(ids) & remaining_ids)
        trash_ids = {page["id"] for page in self.store.list_trash()}
        self.assertTrue(set(ids).issubset(trash_ids))

    def test_batch_export_html(self) -> None:
        ids = [page["id"] for page in self.window.page_pane.pages[:2]]
        directory = Path(tempfile.mkdtemp(prefix="pynote-export-"))
        with patch.object(QFileDialog, "getExistingDirectory", return_value=str(directory)):
            self.window.batch_export_pages(ids, "html")
        self.assertEqual(len(list(directory.glob("*.html"))), 2)

    def test_search_dialog_saves_current_search(self) -> None:
        dialog = SearchDialog(
            self.window, self.store, self.window.icons, self.window.theme
        )
        dialog.search_edit.setText("PyNote")
        with patch("pynote.search_dialog.QInputDialog.getText", return_value=("测试搜索", True)):
            dialog._save_current_search()
        saved = self.store.list_saved_searches()
        self.assertEqual(len(saved), 1)
        self.assertEqual(saved[0]["name"], "测试搜索")
        self.assertEqual(saved[0]["query"], "PyNote")
        self.assertTrue(dialog.preset_combo.currentData()["saved"])
        dialog.close()


if __name__ == "__main__":
    unittest.main()
