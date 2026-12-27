"""主窗口：三栏布局、菜单、快捷键与全部业务逻辑。"""
from __future__ import annotations

import copy
import os
import uuid
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import (
    QColor,
    QDesktopServices,
    QFont,
    QIcon,
    QImage,
    QPalette,
    QTextCursor,
    QTextDocument,
)
from PySide6.QtWidgets import (
    QApplication,
    QDialog,
    QDockWidget,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QLineEdit,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressDialog,
    QSizePolicy,
    QSplitter,
    QStatusBar,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from .canvas_data import decode_json, encode_ink, encode_objects, normalize_ink, normalize_objects
from . import asset_codec
from .config import APP_NAME, APP_VERSION, DATA_DIR, DATA_DIR_FALLBACK, DATA_DIR_SOURCE, ICON_PATH
from .commands import Command, CommandRegistry
from .dialogs import (
    MovePageDialog,
    PrintOptionsDialog,
    TagDialog,
    TemplateDialog,
    ask_text,
    confirm,
    show_message,
)
from .document_import import import_document
from .editor import NoteEditor
from .exporter import export_page
from .icons import Icons
from .history_dialog import HistoryDialog
from .maintenance_dialog import MaintenanceDialog
from .pagelist import PagePane
from .outline import OutlinePanel
from .printing import show_print_preview
from .recovery import RecoveryJournal
from .renderer import page_body_html
from .search_dialog import SearchDialog
from .settings import AppSettings
from .sidebar import Sidebar
from .store import Store, StoreLockedError
from .theme import DARK_THEME, LIGHT_THEME, Theme, ensure_arrow_assets
from .todo_dashboard import TodoDashboardDialog
from .trash_dialog import TrashDialog
from .utils import escape_html, parse_dt, safe_filename, text_to_html, word_count


class SearchField(QLineEdit):
    clicked = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setReadOnly(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.ClickFocus)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        self.clicked.emit()
        super().mousePressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self, store: Store) -> None:
        super().__init__()
        self.store = store
        self.settings = AppSettings(DATA_DIR / "settings.ini")
        saved_theme = self.settings.value("theme", "light")
        self.theme: Theme = DARK_THEME if saved_theme == "dark" else LIGHT_THEME
        self.icons = Icons(self.theme.c["text"], self.theme.c["accent"])
        ensure_arrow_assets()
        self.active_notebook_id: int | None = None
        self.active_section_id: int | None = None
        self.active_page_id: int | None = None
        self.tag_filter_id: int | None = None
        self._last_page_by_section: dict[int, int] = {}
        self._dirty = False
        self._words = 0
        self._trash_changed = False
        self._first_shown = False

        self.save_timer = QTimer(self)
        self.save_timer.setSingleShot(True)
        self.save_timer.setInterval(800)
        self.save_timer.timeout.connect(self._flush_save)
        self._outline_timer = QTimer(self)
        self._outline_timer.setSingleShot(True)
        self._outline_timer.setInterval(260)
        self._outline_timer.timeout.connect(self._refresh_outline)
        self.recovery = RecoveryJournal(DATA_DIR / "recovery")
        self._journal_timer = QTimer(self)
        self._journal_timer.setSingleShot(True)
        self._journal_timer.setInterval(250)
        self._journal_timer.timeout.connect(self._write_recovery_journal)

        self.setWindowTitle(APP_NAME)
        self._update_window_icon()
        self.setMinimumSize(1100, 700)
        screen = QApplication.primaryScreen()
        width, height = 1420, 900
        if screen is not None:
            available = screen.availableGeometry()
            width = max(1100, min(width, available.width() - 60))
            height = max(700, min(height, available.height() - 90))
        self.resize(width, height)
        self._build_ui()
        self._wire()
        self.editor.set_todo_shape(str(self.settings.value("todo_shape", "square")))
        self.editor.todoShapeChanged.connect(lambda key: self.settings.setValue("todo_shape", key))
        self._build_commands()
        self._apply_theme()
        self._restore_state()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("Root")
        central.setAttribute(Qt.WA_StyledBackground, True)
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        self.topbar = QFrame(central)
        self.topbar.setObjectName("TopBar")
        self.topbar.setFixedHeight(52)
        top = QHBoxLayout(self.topbar)
        top.setContentsMargins(14, 0, 12, 0)
        top.setSpacing(8)

        self.logo_label = QLabel(self.topbar)
        self.logo_label.setPixmap(self.icons.app_logo(26, self.theme.c["accent"]))
        self.logo_label.setFixedSize(26, 26)
        top.addWidget(self.logo_label)

        self.app_label = QLabel(APP_NAME, self.topbar)
        self.app_label.setObjectName("AppName")
        top.addWidget(self.app_label)
        top.addSpacing(10)

        self.crumb_book = QLabel("", self.topbar)
        self.crumb_book.setObjectName("Breadcrumb")
        self.crumb_sep = QLabel("›", self.topbar)
        self.crumb_sep.setObjectName("CrumbSep")
        self.crumb_section = QLabel("", self.topbar)
        self.crumb_section.setObjectName("Breadcrumb")
        top.addWidget(self.crumb_book)
        top.addWidget(self.crumb_sep)
        top.addWidget(self.crumb_section)
        top.addStretch(1)

        self.search_field = SearchField(self.topbar)
        self.search_field.setObjectName("SearchPill")
        self.search_field.setPlaceholderText("搜索全部笔记  Ctrl+E")
        self.search_field.setFixedSize(258, 32)
        self._search_action = self.search_field.addAction(
            self.icons.icon("search", 15, self.theme.c["dim"]), QLineEdit.LeadingPosition
        )
        top.addWidget(self.search_field)

        self.theme_button = QToolButton(self.topbar)
        self.theme_button.setFixedSize(32, 32)
        self.theme_button.setIconSize(QSize(17, 17))
        self.theme_button.setCursor(Qt.PointingHandCursor)
        self.theme_button.setToolTip("切换深色 / 浅色")
        top.addWidget(self.theme_button)

        self.more_button = QToolButton(self.topbar)
        self.more_button.setFixedSize(32, 32)
        self.more_button.setIconSize(QSize(18, 18))
        self.more_button.setCursor(Qt.PointingHandCursor)
        self.more_button.setToolTip("更多")
        self.more_button.clicked.connect(self._show_more_menu)
        top.addWidget(self.more_button)
        root.addWidget(self.topbar)

        self.splitter = QSplitter(Qt.Horizontal, central)
        self.splitter.setHandleWidth(1)
        self.splitter.setChildrenCollapsible(False)

        self.sidebar = Sidebar(self.theme, self.icons, self.splitter)
        self.page_pane = PagePane(self.theme, self.icons, self.splitter)
        self.editor = NoteEditor(self.theme, self.icons, self.splitter)
        self.splitter.addWidget(self.sidebar)
        self.splitter.addWidget(self.page_pane)
        self.splitter.addWidget(self.editor)
        self.splitter.setStretchFactor(0, 0)
        self.splitter.setStretchFactor(1, 0)
        self.splitter.setStretchFactor(2, 1)
        self.splitter.setSizes([218, 262, 940])
        root.addWidget(self.splitter, 1)
        self.setCentralWidget(central)

        status = QStatusBar(self)
        status.setSizeGripEnabled(False)
        self.status_left = QLabel("", status)
        self.status_right = QLabel("Ctrl+E 搜索  ·  Ctrl+N 新建页面", status)
        status.addWidget(self.status_left, 1)
        status.addPermanentWidget(self.status_right)
        self.setStatusBar(status)

        self.outline_panel = OutlinePanel(self.theme, self.icons, self)
        self.outline_panel.setMinimumWidth(190)
        self.outline_dock = QDockWidget("页面大纲", self)
        self.outline_dock.setObjectName("OutlineDock")
        self.outline_dock.setWidget(self.outline_panel)
        self.outline_dock.setFeatures(QDockWidget.DockWidgetClosable)
        self.outline_dock.setAllowedAreas(Qt.RightDockWidgetArea | Qt.LeftDockWidgetArea)
        self.outline_dock.setTitleBarWidget(QWidget(self))
        self.outline_dock.hide()
        self.addDockWidget(Qt.RightDockWidgetArea, self.outline_dock)
        self.outline_panel.closeRequested.connect(self.outline_dock.hide)
        self.outline_panel.headingActivated.connect(self.editor.goto_position)
        self.outline_dock.visibilityChanged.connect(self.editor.set_outline_active)

    def _wire(self) -> None:
        self.sidebar.notebookSelected.connect(self._on_notebook_clicked)
        self.sidebar.sectionSelected.connect(self._on_section_clicked)
        self.sidebar.newNotebookRequested.connect(self.new_notebook)
        self.sidebar.newSectionRequested.connect(self.new_section)
        self.sidebar.newPageInSectionRequested.connect(self._new_page_in_section)
        self.sidebar.renameNotebookRequested.connect(self.rename_notebook)
        self.sidebar.deleteNotebookRequested.connect(self.delete_notebook)
        self.sidebar.renameSectionRequested.connect(self.rename_section)
        self.sidebar.deleteSectionRequested.connect(self.delete_section)
        self.sidebar.sectionColorRequested.connect(self.set_section_color)
        self.sidebar.notebooksReordered.connect(self._on_notebooks_reordered)
        self.sidebar.sectionsReordered.connect(self._on_sections_reordered)
        self.sidebar.tagSelected.connect(self.show_tag_view)
        self.sidebar.tagCleared.connect(self.clear_tag_view)
        self.sidebar.tagRenameRequested.connect(self.rename_tag)
        self.sidebar.tagDeleteRequested.connect(self.delete_tag)

        self.page_pane.pageSelected.connect(self._on_page_clicked)
        self.page_pane.newPageRequested.connect(self.new_page)
        self.page_pane.renamePageRequested.connect(self.rename_page)
        self.page_pane.duplicatePageRequested.connect(self.duplicate_page)
        self.page_pane.deletePageRequested.connect(self.delete_page)
        self.page_pane.togglePinRequested.connect(self.toggle_pin)
        self.page_pane.movePageRequested.connect(self.move_page)
        self.page_pane.exportPageRequested.connect(self.export_page_by_id)
        self.page_pane.pagesReordered.connect(self._on_pages_reordered)
        self.page_pane.templateRequested.connect(self.new_page_from_template)
        self.page_pane.batchMoveRequested.connect(self.batch_move_pages)
        self.page_pane.batchAddTagsRequested.connect(self.batch_add_tags)
        self.page_pane.batchRemoveTagsRequested.connect(self.batch_remove_tags)
        self.page_pane.batchDeleteRequested.connect(self.batch_delete_pages)
        self.page_pane.batchExportRequested.connect(self.batch_export_pages)
        self.page_pane.sectionRenameRequested.connect(self.rename_section)
        self.page_pane.sectionDeleteRequested.connect(self.delete_section)
        self.page_pane.sectionColorRequested.connect(
            lambda color: self.set_section_color(self.active_section_id, color)
        )

        self.editor.changed.connect(self._on_editor_changed)
        self.editor.titleChanged.connect(self._on_title_changed)
        self.editor.statsChanged.connect(self._on_stats)
        self.editor.newPageRequested.connect(self.new_page)
        self.editor.tagsRequested.connect(self.edit_tags)
        self.editor.outlineRequested.connect(self.toggle_outline)

        self.search_field.clicked.connect(self.open_search)
        self.theme_button.clicked.connect(self.toggle_theme)

    def _build_commands(self) -> None:
        self.commands = CommandRegistry(self.icons, self)
        has_page = lambda: self.active_page_id is not None  # noqa: E731
        entries = [
            Command("notebook.new", "新建笔记本", self.new_notebook, "Ctrl+Alt+N", "plus"),
            Command("section.new", "新建分区", self.new_section, "Ctrl+Shift+N", "plus"),
            Command("page.new", "新建页面", self.new_page, "Ctrl+N", "page"),
            Command("template.new", "从模板新建页面…", self.new_page_from_template, "Ctrl+Shift+M", "calendar"),
            Command("template.save", "保存当前页为模板…", self.save_current_page_as_template, enabled_when=has_page),
            Command("template.manage", "模板管理…", self.open_template_manager),
            Command("file.save", "立即保存", self._manual_save, "Ctrl+S", "check"),
            Command("search.open", "搜索全部笔记…", self.open_search, "Ctrl+E", "search"),
            Command("todo.dashboard", "全局待办…", self.open_todos, "Ctrl+Shift+L", "checklist"),
            Command("page.tags", "编辑当前页面标签…", self.edit_tags, icon="tag", enabled_when=has_page),
            Command("outline.toggle", "页面大纲", self.toggle_outline, "Ctrl+Shift+O", "outline"),
            Command("page.rename", "重命名当前页面", self.rename_page_current, "F2", "page", has_page),
            Command("page.export", "导出当前页面…", self._export_current_page, icon="export", enabled_when=has_page),
            Command(
                "page.print",
                "打印预览当前页面…",
                self.print_current_page,
                "Ctrl+P",
                "print",
                has_page,
            ),
            Command("page.split", "在光标处拆分页面", self.split_current_page, enabled_when=has_page),
            Command("page.merge", "与下一页合并", self.merge_next_page, enabled_when=has_page),
            Command("page.history", "页面历史…", self.open_history, icon="calendar", enabled_when=has_page),
            Command("ink.toggle", "开启 / 关闭绘图层", self.editor.toggle_ink_mode, "Ctrl+Shift+D", "pen", has_page),
            Command("trash.open", "回收站…", self.open_trash, icon="trash"),
            Command("file.import", "导入文件…", self.import_file, icon="import"),
            Command("file.import_many", "批量导入文件…", self.batch_import_files, icon="import"),
            Command("file.ocr", "OCR 识别图片/PDF…", self.ocr_recognize_file, icon="search"),
            Command("file.export_section", "导出当前分区…", self.export_current_section, icon="export"),
            Command("file.export_notebook", "导出当前笔记本…", self.export_current_notebook, icon="export"),
            Command("file.share", "导出只读 HTML 分享包…", self.export_share_package, icon="export"),
            Command("data.folder", "打开数据文件夹", self.open_data_folder, icon="folder"),
            Command("data.backup", "备份全部数据…", self.backup_all_data, icon="export"),
            Command("data.restore", "从备份恢复…", self.restore_all_data, icon="import"),
            Command("data.maintenance", "数据维护…", self.open_maintenance, icon="settings"),
            Command(
                "data.set_password",
                "设置访问密码…",
                self.set_access_password,
                enabled_when=lambda: not self.store.password,
            ),
            Command(
                "data.remove_password",
                "移除访问密码…",
                self.remove_access_password,
                enabled_when=lambda: bool(self.store.password),
            ),
            Command("app.about", "关于 PyNote", self.show_about, icon="info"),
            Command("app.command_palette", "命令面板…", self.open_command_palette, "Ctrl+Shift+P", "search"),
            Command("app.quit", "退出", self.close),
            Command("editor.link", "插入链接", self.editor.insert_link, "Ctrl+K", "link", has_page),
            Command("todo.insert", "插入待办", self.editor.insert_checklist, "Ctrl+Shift+T", "checklist", has_page),
            Command("highlight.default", "使用上次颜色高亮", self.editor.highlight_default, "Ctrl+Shift+H", "", has_page),
            Command("date.insert", "插入当前日期", self.editor.insert_date, "Alt+Shift+D", "calendar", has_page),
        ]
        for command in entries:
            self.commands.register(command)
        self.commands.install_shortcuts(self)

    # ------------------------------------------------------------------ 主题
    def _apply_theme(self) -> None:
        QApplication.instance().setStyleSheet(self.theme.qss())
        self.icons.update_colors(self.theme.c["text"], self.theme.c["accent"])
        self.logo_label.setPixmap(self.icons.app_logo(26, self.theme.c["accent"]))
        self.theme_button.setIcon(
            self.icons.icon("sun" if self.theme.is_dark else "moon", 17)
        )
        self.more_button.setIcon(self.icons.icon("more", 18))
        self._search_action.setIcon(self.icons.icon("search", 15, self.theme.c["dim"]))
        search_palette = self.search_field.palette()
        search_palette.setColor(QPalette.Text, QColor(self.theme.c["text"]))
        search_palette.setColor(QPalette.PlaceholderText, QColor(self.theme.c["dim"]))
        self.search_field.setPalette(search_palette)
        self.sidebar.set_theme(self.theme)
        self.page_pane.set_theme(self.theme)
        self.editor.set_theme(self.theme)
        self.outline_panel.set_theme(self.theme)
        self._update_window_icon()

    def _update_window_icon(self) -> None:
        if ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(ICON_PATH)))
        else:
            self.setWindowIcon(QIcon(self.icons.app_logo(64, self.theme.c["accent"])))

    def toggle_theme(self) -> None:
        self._flush_save()
        self.theme = LIGHT_THEME if self.theme.is_dark else DARK_THEME
        self.settings.setValue("theme", self.theme.name)
        self._apply_theme()
        if self.active_page_id:
            page = self.store.get_page(self.active_page_id)
            if page:
                self.editor.load_page(page)

    # ------------------------------------------------------------------ 刷新
    def refresh(self, notebook_id: int | None = None, section_id: int | None = None, page_id: int | None = None) -> None:
        self.tag_filter_id = None
        self._flush_save()
        books = self.store.list_notebooks()
        book_ids = {book["id"] for book in books}
        if notebook_id is None:
            notebook_id = self.active_notebook_id if self.active_notebook_id in book_ids else None
        if notebook_id not in book_ids:
            notebook_id = books[0]["id"] if books else None

        sections = self.store.list_sections(notebook_id) if notebook_id is not None else []
        section_ids = {section["id"] for section in sections}
        if section_id is None:
            section_id = self.active_section_id if self.active_section_id in section_ids else None
        if section_id not in section_ids:
            section_id = sections[0]["id"] if sections else None

        self.active_notebook_id = notebook_id
        self.active_section_id = section_id
        self.sidebar.set_data(books, sections, notebook_id, section_id)
        self.sidebar.set_tags(self.store.list_tags())

        section = self.store.get_section(section_id) if section_id is not None else None
        pages = self.store.list_pages(section_id) if section_id is not None else []
        page_ids = {page["id"] for page in pages}
        if page_id is None:
            page_id = self.active_page_id if self.active_page_id in page_ids else None
        if page_id is None and section_id is not None:
            remembered = self._last_page_by_section.get(section_id)
            if remembered in page_ids:
                page_id = remembered
        if page_id is None and pages:
            page_id = pages[0]["id"]
        if page_id not in page_ids:
            page_id = None

        self.page_pane.set_section(section, pages, page_id)
        if page_id is None:
            self.active_page_id = None
            self._dirty = False
            self._words = 0
            self.editor.clear_page()
            if self.outline_dock.isVisible():
                self._refresh_outline()
            self._set_crumbs(section)
            self._update_status()
        else:
            if page_id != self.active_page_id or self.editor.current_page is None:
                self._load_page(page_id, select=False, flush=False)
            else:
                self.page_pane.select_page(page_id)
                self._set_crumbs(section)
                self._update_status()

    def _load_page(self, page_id: int, select: bool = True, flush: bool = True) -> None:
        if flush:
            self._flush_save()
        page = self.store.get_page(page_id)
        if not page or page.get("deleted"):
            self.refresh()
            return
        location = self.store.page_location(page_id)
        if location:
            self.active_notebook_id = int(location["notebook_id"])
            self.active_section_id = int(location["section_id"])
        self.active_page_id = page_id
        self._dirty = False
        self.editor.load_page(page)
        if self.outline_dock.isVisible():
            self._refresh_outline()
        self._words = word_count(page.get("text") or "")
        if select:
            self.page_pane.select_page(page_id)
        self._last_page_by_section[int(page["section_id"])] = page_id
        self.settings.setValue("last_page", page_id)
        self._set_crumbs(self.store.get_section(int(page["section_id"])))
        if self.tag_filter_id is not None:
            self.sidebar.set_active_tag(self.tag_filter_id)
        self._update_status()

    def _flush_save(self) -> None:
        self.save_timer.stop()
        if (
            not self._dirty
            or self.active_page_id is None
            or self.editor.current_page is None
        ):
            return
        page = self.store.get_page(self.active_page_id)
        if not page or page.get("deleted"):
            self._dirty = False
            return
        title, html, text = self.editor.snapshot()
        ink, objects = self.editor.canvas_state()
        self.store.update_page(self.active_page_id, title, html, text, ink, objects)
        self.store.sync_page_assets(self.active_page_id)
        self.recovery.clear(self.active_page_id)
        updated = self.store.get_page(self.active_page_id)
        if updated:
            self.page_pane.update_page(updated)
        self._dirty = False
        self.editor.set_save_state(f"已保存 {datetime.now():%H:%M}")
        self.editor.current_page = updated

    def _manual_save(self) -> None:
        self._dirty = True
        self._flush_save()
        self.statusBar().showMessage("已保存", 2000)

    def _on_editor_changed(self) -> None:
        self._dirty = True
        self.editor.set_save_state("正在编辑…")
        self.save_timer.start()
        if self.editor.current_page is not None:
            self._journal_timer.start()
        if self.outline_dock.isVisible():
            self._outline_timer.start()

    def _write_recovery_journal(self) -> None:
        if self.active_page_id is None or self.editor.current_page is None:
            return
        title, html, text = self.editor.snapshot()
        ink, objects = self.editor.canvas_state()
        try:
            self.recovery.write(
                self.active_page_id,
                {
                    "title": title,
                    "html": html,
                    "text": text,
                    "ink": ink,
                    "objects": objects,
                },
            )
        except Exception:
            pass

    def check_recovery(self) -> None:
        pending = self.recovery.pending()
        valid = []
        for entry in pending:
            page_id = int(entry.get("page_id", 0))
            page = self.store.get_page(page_id)
            if not page or page.get("deleted"):
                self.recovery.clear(page_id)
                continue
            saved_at = entry.get("saved_time")
            page_updated = parse_dt(page.get("updated_at"))
            if saved_at is not None and page_updated is not None and saved_at <= page_updated:
                self.recovery.clear(page_id)
                continue
            if (
                entry.get("title") == page.get("title")
                and entry.get("html") == page.get("html")
                and entry.get("text") == page.get("text")
                and entry.get("ink") == page.get("ink")
                and entry.get("objects") == page.get("objects")
            ):
                self.recovery.clear(page_id)
                continue
            valid.append(entry)
        if not valid:
            return
        if QMessageBox.question(
            self,
            "恢复未保存的编辑",
            f"检测到上次异常退出时还有 {len(valid)} 个页面未保存，是否恢复？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.Yes,
        ) != QMessageBox.Yes:
            self.recovery.clear_all()
            return
        restored = 0
        for entry in valid:
            page_id = int(entry["page_id"])
            self.store.update_page(
                page_id,
                title=str(entry.get("title") or ""),
                html=str(entry.get("html") or ""),
                text=str(entry.get("text") or ""),
                ink=str(entry.get("ink") or "{}"),
                objects=str(entry.get("objects") or "{}"),
            )
            self.recovery.clear(page_id)
            restored += 1
        self.refresh(page_id=self.active_page_id)
        self.statusBar().showMessage(f"已恢复 {restored} 个页面的未保存编辑", 5000)

    def _on_title_changed(self, text: str) -> None:
        if self.active_page_id and self.editor.current_page:
            updated = dict(self.editor.current_page)
            updated["title"] = text
            self.page_pane.update_page(updated)
        page = self.store.get_page(self.active_page_id) if self.active_page_id else None
        section = self.store.get_section(self.active_section_id) if self.active_section_id else None
        title = text or "无标题页面"
        if section:
            self.setWindowTitle(f"{title} · {section['name']} - {APP_NAME}")
        else:
            self.setWindowTitle(APP_NAME)

    def _on_stats(self, count: int) -> None:
        self._words = count
        self._update_status()

    def _update_status(self) -> None:
        if self.active_section_id is None:
            if self.active_notebook_id is None:
                self.status_left.setText("还没有笔记本，点击左上角「+」开始")
            else:
                self.status_left.setText("这个笔记本还没有分区，点击左侧「分区 +」新建")
            if hasattr(self, "commands"):
                self.commands.refresh()
            return
        page_count = len(self.page_pane.pages)
        if self.active_page_id is None:
            self.status_left.setText(f"{page_count} 个页面")
        else:
            self.status_left.setText(f"{page_count} 个页面  ·  {self._words} 字")
        if hasattr(self, "commands"):
            self.commands.refresh()

    def _set_crumbs(self, section: dict | None) -> None:
        book = self.store.get_notebook(self.active_notebook_id) if self.active_notebook_id else None
        if book:
            self.crumb_book.setText(book["name"])
        else:
            self.crumb_book.setText("还没有笔记本")
        self.crumb_sep.setVisible(bool(book and section))
        self.crumb_section.setVisible(bool(section))
        self.crumb_section.setText(section["name"] if section else "")
        page = self.store.get_page(self.active_page_id) if self.active_page_id else None
        if page and section:
            self.setWindowTitle(f"{page.get('title') or '无标题页面'} · {section['name']} - {APP_NAME}")
        elif section:
            self.setWindowTitle(f"{section['name']} - {APP_NAME}")
        else:
            self.setWindowTitle(APP_NAME)

    # ------------------------------------------------------------------ 选择
    def _on_notebook_clicked(self, notebook_id: int) -> None:
        if notebook_id == self.active_notebook_id:
            return
        self.active_page_id = None
        self.refresh(notebook_id=notebook_id)

    def _on_section_clicked(self, section_id: int) -> None:
        if section_id == self.active_section_id:
            return
        self.active_page_id = None
        self.refresh(section_id=section_id)

    def _on_page_clicked(self, page_id: int) -> None:
        if page_id == self.active_page_id:
            return
        self._load_page(page_id, select=False)

    # ------------------------------------------------------------------ 新建
    def new_page(self) -> None:
        if self.active_section_id is None:
            if self.active_notebook_id is None:
                self.new_notebook()
            else:
                self.new_section()
            return
        self._flush_save()
        page_id = self.store.create_page(self.active_section_id)
        self.refresh(page_id=page_id)
        self.editor.focus_title()

    def new_page_from_template(self, section_id: int | None = None) -> None:
        target = section_id if section_id is not None else self.active_section_id
        if target is None:
            if self.active_notebook_id is None:
                self.new_notebook()
            else:
                self.new_section()
            return
        self._flush_save()
        templates = self.store.list_templates()
        if not templates:
            show_message(self, "没有模板", "当前没有可用模板。")
            return
        dialog = TemplateDialog(self, templates)
        if dialog.exec() != QDialog.Accepted:
            return
        template_id = dialog.value()
        if template_id is None:
            return
        page_id = self.store.create_page_from_template(target, template_id)
        if page_id is None:
            return
        self.refresh(page_id=page_id)
        self.editor.focus_body()
        self.statusBar().showMessage("已从模板创建页面", 3000)

    def save_current_page_as_template(self) -> None:
        if self.active_page_id is None:
            return
        self._flush_save()
        page = self.store.get_page(self.active_page_id)
        if not page:
            return
        default_name = page.get("title") or "我的模板"
        name = ask_text(
            self,
            "保存当前页为模板",
            "模板名称：",
            default_name[:60],
            "例如：项目周报",
            "下一步",
        )
        if name is None:
            return
        name = " ".join(name.split())[:60].strip()
        if not name:
            show_message(self, "无法保存", "模板名称不能为空。")
            return
        existing = {str(item.get("name") or "").casefold() for item in self.store.list_templates()}
        original_name = name
        counter = 2
        while name.casefold() in existing:
            name = f"{original_name} ({counter})"
            counter += 1
        self.store.create_template(
            name,
            f"来自页面「{page.get('title') or '无标题页面'}」",
            page.get("html") or "",
            page.get("title") or name,
            ink=page.get("ink") or "{}",
            objects=page.get("objects") or "{}",
        )
        self.statusBar().showMessage(f"已保存模板「{name}」", 4000)

    def open_template_manager(self) -> None:
        self._flush_save()
        current_page = self.store.get_page(self.active_page_id) if self.active_page_id else None
        from .template_manager import TemplateManagerDialog

        dialog = TemplateManagerDialog(self, self.store, current_page)
        dialog.exec()

    # ------------------------------------------------------------------ 标签
    def edit_tags(self) -> None:
        if self.active_page_id is None:
            return
        selected = [tag["name"] for tag in self.store.tags_for_page(self.active_page_id)]
        dialog = TagDialog(self, self.store.list_tags(), selected)
        if dialog.exec() != QDialog.Accepted:
            return
        names = self.store.set_page_tags(self.active_page_id, dialog.value())
        updated = self.store.get_page(self.active_page_id)
        if updated:
            self.page_pane.update_page(updated)
            self.editor.set_tags(names)
        self.sidebar.set_tags(self.store.list_tags(), self.tag_filter_id)
        if self.tag_filter_id is not None:
            self.show_tag_view(self.tag_filter_id, force=True)

    def show_tag_view(self, tag_id: int, force: bool = False) -> None:
        if not force and tag_id == self.tag_filter_id:
            return
        tags = self.store.list_tags()
        tag = next((item for item in tags if int(item["id"]) == tag_id), None)
        if tag is None:
            return
        self._flush_save()
        self.tag_filter_id = tag_id
        pages = self.store.list_pages_by_tag(tag_id)
        page_ids = {int(page["id"]) for page in pages}
        page_id = self.active_page_id if self.active_page_id in page_ids else None
        if page_id is None and pages:
            page_id = int(pages[0]["id"])
        if page_id is not None:
            location = self.store.page_location(page_id)
            if location:
                self.active_notebook_id = int(location["notebook_id"])
                self.active_section_id = int(location["section_id"])

        books = self.store.list_notebooks()
        sections = (
            self.store.list_sections(self.active_notebook_id)
            if self.active_notebook_id is not None
            else []
        )
        self.sidebar.set_data(books, sections, self.active_notebook_id, self.active_section_id)
        self.sidebar.set_tags(tags, tag_id)
        self.page_pane.set_tag_view(tag["name"], pages, page_id)
        if page_id is None:
            self.active_page_id = None
            self._dirty = False
            self.editor.clear_page()
            self._set_crumbs(self.store.get_section(self.active_section_id))
            self._update_status()
        else:
            self._load_page(page_id, select=False, flush=False)
        self.statusBar().showMessage(f"正在按标签「{tag['name']}」筛选", 3000)

    def clear_tag_view(self) -> None:
        if self.tag_filter_id is None:
            return
        self.refresh(page_id=self.active_page_id)

    def rename_tag(self, tag_id: int) -> None:
        tag = self.store.get_tag(tag_id)
        if not tag:
            return
        name = ask_text(self, "重命名标签", "标签名称", tag["name"])
        if not name or name == tag["name"]:
            return
        try:
            self.store.rename_tag(tag_id, name)
        except Exception:
            show_message(self, "无法重命名", "已经存在同名标签。")
            return
        if self.tag_filter_id == tag_id:
            self.show_tag_view(tag_id, force=True)
        else:
            self.sidebar.set_tags(self.store.list_tags(), self.tag_filter_id)
            if self.active_page_id:
                page = self.store.get_page(self.active_page_id)
                if page:
                    self.page_pane.update_page(page)
                    self.editor.set_tags((page.get("tags") or "").split(", ") if page.get("tags") else [])

    def delete_tag(self, tag_id: int) -> None:
        tag = self.store.get_tag(tag_id)
        if not tag:
            return
        if not confirm(self, "删除标签", f"确定删除标签「{tag['name']}」吗？", "只会移除标签，不会删除页面。", "删除"):
            return
        was_filter = self.tag_filter_id == tag_id
        self.store.delete_tag(tag_id)
        if was_filter:
            self.tag_filter_id = None
            self.refresh(page_id=self.active_page_id)
        else:
            self.sidebar.set_tags(self.store.list_tags(), self.tag_filter_id)
            if self.active_page_id:
                page = self.store.get_page(self.active_page_id)
                if page:
                    self.page_pane.update_page(page)
                    self.editor.set_tags((page.get("tags") or "").split(", ") if page.get("tags") else [])

    def _on_notebooks_reordered(self, order: list) -> None:
        self.store.reorder_notebooks([int(book_id) for book_id in order])
        self.statusBar().showMessage("已调整笔记本顺序", 2000)

    def _on_sections_reordered(self, order: list) -> None:
        if self.active_notebook_id is None:
            return
        self.store.reorder_sections(self.active_notebook_id, [int(section_id) for section_id in order])
        self.statusBar().showMessage("已调整分区顺序", 2000)

    def _new_page_in_section(self, section_id: int) -> None:
        self.refresh(section_id=section_id)
        self.new_page()

    def new_section(self) -> None:
        if self.active_notebook_id is None:
            self.new_notebook()
            return
        name = ask_text(self, "新建分区", "分区名称", "新分区", "例如：工作、读书、灵感")
        if not name:
            return
        section_id = self.store.create_section(self.active_notebook_id, name)
        page_id = self.store.create_page(section_id)
        self.refresh(section_id=section_id, page_id=page_id)
        self.editor.focus_title()

    def new_notebook(self) -> None:
        name = ask_text(self, "新建笔记本", "笔记本名称", "我的笔记本", "例如：工作、学习、生活")
        if not name:
            return
        notebook_id = self.store.create_notebook(name)
        section_id = self.store.create_section(notebook_id, "新分区")
        page_id = self.store.create_page(section_id)
        self.active_page_id = None
        self.refresh(notebook_id=notebook_id, section_id=section_id, page_id=page_id)
        self.editor.focus_title()

    # ------------------------------------------------------------------ 重命名
    def rename_page_current(self) -> None:
        if self.active_page_id is None:
            return
        self.editor.focus_title()
        self.statusBar().showMessage("直接输入新的页面标题即可", 3000)

    def rename_page(self, page_id: int) -> None:
        if page_id != self.active_page_id:
            self._load_page(page_id)
        self.rename_page_current()

    def rename_notebook(self, notebook_id: int) -> None:
        notebook = self.store.get_notebook(notebook_id)
        if not notebook:
            return
        name = ask_text(self, "重命名笔记本", "笔记本名称", notebook["name"])
        if not name or name == notebook["name"]:
            return
        self.store.rename_notebook(notebook_id, name)
        self.refresh()

    def rename_section(self, section_id: int) -> None:
        section = self.store.get_section(section_id)
        if not section:
            return
        name = ask_text(self, "重命名分区", "分区名称", section["name"])
        if not name or name == section["name"]:
            return
        self.store.update_section(section_id, name=name)
        self.refresh(section_id=section_id)

    def set_section_color(self, section_id: int, color: str) -> None:
        self.store.update_section(section_id, color=color)
        self.refresh(section_id=self.active_section_id, page_id=self.active_page_id)

    # ------------------------------------------------------------------ 删除
    def delete_page(self, page_id: int) -> None:
        page = self.store.get_page(page_id)
        if not page:
            return
        if page_id == self.active_page_id:
            self._flush_save()
        self.store.soft_delete_page(page_id)
        if page_id == self.active_page_id:
            self.active_page_id = None
            self._dirty = False
        self.refresh()
        self.statusBar().showMessage("页面已移入回收站，可在右上角 ⋯ 菜单中恢复", 5000)

    def delete_section(self, section_id: int | None = None) -> None:
        if section_id is None:
            section_id = self.active_section_id
        if section_id is None:
            return
        section = self.store.get_section(section_id)
        if not section:
            return
        count = self.store.section_page_count(section_id)
        detail = f"分区内的 {count} 个页面也会一并删除，且无法恢复。" if count else "此操作无法撤销。"
        if not confirm(self, "删除分区", f"确定要删除分区「{section['name']}」吗？", detail):
            return
        self.store.delete_section(section_id)
        if section_id == self.active_section_id:
            self.active_section_id = None
            self.active_page_id = None
            self._dirty = False
        self.refresh()
        self.statusBar().showMessage(f"已删除分区「{section['name']}」", 4000)

    def delete_notebook(self, notebook_id: int) -> None:
        notebook = self.store.get_notebook(notebook_id)
        if not notebook:
            return
        count = self.store.notebook_page_count(notebook_id)
        detail = f"笔记本内的 {count} 个页面也会一并删除，且无法恢复。" if count else "此操作无法撤销。"
        if not confirm(self, "删除笔记本", f"确定要删除笔记本「{notebook['name']}」吗？", detail):
            return
        self.store.delete_notebook(notebook_id)
        if notebook_id == self.active_notebook_id:
            self.active_notebook_id = None
            self.active_section_id = None
            self.active_page_id = None
            self._dirty = False
        self.refresh()
        self.statusBar().showMessage(f"已删除笔记本「{notebook['name']}」", 4000)

    # ------------------------------------------------------------------ 页面操作
    def duplicate_page(self, page_id: int) -> None:
        new_id = self.store.duplicate_page(page_id)
        if new_id:
            self.refresh(page_id=new_id)
            self.statusBar().showMessage("已复制页面", 3000)

    def toggle_pin(self, page_id: int) -> None:
        page = self.store.get_page(page_id)
        if not page:
            return
        self.store.set_pinned(page_id, not bool(page["pinned"]))
        self.refresh(page_id=page_id)
        self.statusBar().showMessage("已置顶" if not page["pinned"] else "已取消置顶", 3000)

    def move_page(self, page_id: int) -> None:
        page = self.store.get_page(page_id)
        if not page:
            return
        self._flush_save()
        books = self.store.list_notebooks()
        sections_by_book = {book["id"]: self.store.list_sections(book["id"]) for book in books}
        dialog = MovePageDialog(self, books, sections_by_book, int(page["section_id"]))
        if dialog.exec() != QDialog.Accepted:
            return
        target = dialog.value()
        if not target or target == page["section_id"]:
            return
        self.store.move_page(page_id, int(target))
        self.refresh(section_id=int(target), page_id=page_id)
        self.statusBar().showMessage("页面已移动", 3000)

    def _on_pages_reordered(self, order: list) -> None:
        if self.active_section_id is None:
            return
        self.store.reorder_pages(self.active_section_id, [int(page_id) for page_id in order])
        self._update_status()

    # ------------------------------------------------------------------ 批量操作
    def batch_move_pages(self, page_ids: list) -> None:
        ids = [int(page_id) for page_id in page_ids]
        if not ids:
            return
        if self.active_page_id in ids:
            self._flush_save()
        first = self.store.get_page(ids[0])
        if not first:
            return
        books = self.store.list_notebooks()
        sections_by_book = {book["id"]: self.store.list_sections(book["id"]) for book in books}
        dialog = MovePageDialog(self, books, sections_by_book, int(first["section_id"]))
        if dialog.exec() != QDialog.Accepted:
            return
        target = dialog.value()
        if not target:
            return
        self.store.move_pages(ids, int(target))
        if self.tag_filter_id is not None:
            self.show_tag_view(self.tag_filter_id, force=True)
        elif self.active_page_id in ids:
            self.refresh(section_id=int(target), page_id=self.active_page_id)
        else:
            self.refresh(page_id=self.active_page_id)
        self.statusBar().showMessage(f"已移动 {len(ids)} 个页面", 3000)

    def batch_add_tags(self, page_ids: list) -> None:
        self._batch_change_tags(page_ids, add=True)

    def batch_remove_tags(self, page_ids: list) -> None:
        self._batch_change_tags(page_ids, add=False)

    def _batch_change_tags(self, page_ids: list, add: bool) -> None:
        ids = [int(page_id) for page_id in page_ids]
        if not ids:
            return
        tags = self.store.list_tags()
        if not add and not tags:
            show_message(self, "没有标签", "当前还没有可移除的标签。")
            return
        dialog = TagDialog(
            self,
            tags,
            [],
            title="批量添加标签" if add else "批量移除标签",
            hint_text="勾选要添加的标签；也可以输入新标签。" if add else "勾选要从所选页面移除的标签。",
            show_new=add,
        )
        if dialog.exec() != QDialog.Accepted:
            return
        names = dialog.value()
        if not names:
            return
        changed = 0
        for page_id in ids:
            current = [tag["name"] for tag in self.store.tags_for_page(page_id)]
            if add:
                next_names = current + names
            else:
                removed = {name.casefold() for name in names}
                next_names = [name for name in current if name.casefold() not in removed]
            if next_names != current:
                self.store.set_page_tags(page_id, next_names)
                changed += 1
        if not changed:
            return
        if self.tag_filter_id is not None:
            self.show_tag_view(self.tag_filter_id, force=True)
        else:
            self.refresh(page_id=self.active_page_id)
        self.statusBar().showMessage(
            f"已为 {changed} 个页面{'添加' if add else '移除'}标签", 3000
        )

    def batch_delete_pages(self, page_ids: list) -> None:
        ids = [int(page_id) for page_id in page_ids]
        if not ids:
            return
        detail = "页面会进入回收站，可以恢复；恢复后原有标签仍会保留。"
        if not confirm(self, "批量删除页面", f"确定删除这 {len(ids)} 个页面吗？", detail, f"删除 {len(ids)} 页"):
            return
        if self.active_page_id in ids:
            self._flush_save()
        for page_id in ids:
            self.store.soft_delete_page(page_id)
        if self.active_page_id in ids:
            self.active_page_id = None
            self._dirty = False
        if self.tag_filter_id is not None:
            self.show_tag_view(self.tag_filter_id, force=True)
        else:
            self.refresh()
        self.statusBar().showMessage(f"已删除 {len(ids)} 个页面，可在回收站恢复", 5000)

    def _choose_export_format(self) -> str | None:
        label, accepted = QInputDialog.getItem(
            self,
            "选择导出格式",
            "导出格式：",
            ["HTML", "Markdown", "PDF", "Word DOCX"],
            0,
            False,
        )
        if not accepted:
            return None
        return {"HTML": "html", "Markdown": "md", "PDF": "pdf", "Word DOCX": "docx"}.get(label)

    def export_current_section(self) -> None:
        if self.active_section_id is None:
            return
        kind = self._choose_export_format()
        if kind is None:
            return
        ids = [page["id"] for page in self.store.list_pages(self.active_section_id)]
        self.batch_export_pages(ids, kind)

    def export_current_notebook(self) -> None:
        if self.active_notebook_id is None:
            return
        kind = self._choose_export_format()
        if kind is None:
            return
        ids: list[int] = []
        for section in self.store.list_sections(self.active_notebook_id):
            ids.extend(page["id"] for page in self.store.list_pages(section["id"]))
        self.batch_export_pages(ids, kind)

    def export_share_package(self) -> None:
        if self.active_notebook_id is None:
            return
        scopes = ["当前页面", "当前分区", "当前笔记本"]
        scope, accepted = QInputDialog.getItem(
            self, "只读 HTML 分享包", "导出范围：", scopes, 0, False
        )
        if not accepted:
            return
        pages: list[dict] = []
        if scope == "当前页面" and self.active_page_id is not None:
            self._flush_save()
            page = self.store.get_page(self.active_page_id)
            if page:
                pages = [page]
        elif scope == "当前分区" and self.active_section_id is not None:
            pages = self.store.list_pages(self.active_section_id)
        else:
            for section in self.store.list_sections(self.active_notebook_id):
                pages.extend(self.store.list_pages(section["id"]))
        if not pages:
            show_message(self, "无法导出", "当前范围没有页面。")
            return
        default = str(Path.home() / f"PyNote-{datetime.now():%Y%m%d}.zip")
        target, _ = QFileDialog.getSaveFileName(
            self, "保存只读 HTML 分享包", default, "Zip 分享包 (*.zip)"
        )
        if not target:
            return
        if not target.lower().endswith(".zip"):
            target += ".zip"
        try:
            from .share_export import export_share_zip

            count = export_share_zip(pages, target, f"PyNote 分享 · {scope}")
        except Exception as error:  # noqa: BLE001
            QMessageBox.critical(self, "导出失败", f"无法生成分享包：\n{error}")
            return
        self.statusBar().showMessage(f"已导出只读分享包：{count} 页", 5000)

    def batch_export_pages(self, page_ids: list, kind: str) -> None:
        ids = [int(page_id) for page_id in page_ids]
        if not ids:
            return
        if self.active_page_id in ids:
            self._flush_save()
        directory = QFileDialog.getExistingDirectory(self, "选择导出文件夹", str(Path.home()))
        if not directory:
            return
        suffix = {"html": ".html", "md": ".md", "pdf": ".pdf", "docx": ".docx"}.get(kind, ".html")
        progress = QProgressDialog("正在导出页面…", "取消", 0, len(ids), self)
        progress.setWindowTitle("批量导出")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        errors: list[str] = []
        exported = 0
        for index, page_id in enumerate(ids):
            if progress.wasCanceled():
                break
            progress.setValue(index)
            QApplication.processEvents()
            page = self.store.get_page(page_id)
            if not page:
                continue
            name = safe_filename(page.get("title") or "未命名页面")
            target = Path(directory) / f"{name}{suffix}"
            if target.exists():
                target = Path(directory) / f"{name}-{page_id}{suffix}"
            try:
                export_page(page, target, resource_mode=kind == "md")
                exported += 1
            except Exception as error:  # noqa: BLE001
                errors.append(f"{name}: {error}")
        progress.setValue(len(ids))
        progress.close()
        if errors:
            QMessageBox.warning(self, "部分页面导出失败", "\n".join(errors[:8]))
        self.statusBar().showMessage(f"已导出 {exported} 个页面", 5000)

    # ------------------------------------------------------------------ 导出/导入
    def export_page_by_id(self, page_id: int) -> None:
        if page_id == self.active_page_id:
            self._flush_save()
        page = self.store.get_page(page_id)
        if not page:
            return
        title = safe_filename(page.get("title") or "未命名页面")
        default = str(Path.home() / f"{title}.html")
        path, selected = QFileDialog.getSaveFileName(
            self,
            "导出页面",
            default,
            "网页 (*.html);;Markdown (*.md);;PDF (*.pdf);;Word DOCX (*.docx)",
        )
        if not path:
            return
        if not Path(path).suffix:
            if "Markdown" in selected:
                path += ".md"
            elif "PDF" in selected:
                path += ".pdf"
            elif "DOCX" in selected:
                path += ".docx"
            else:
                path += ".html"
        resource_mode = False
        if Path(path).suffix.lower() in (".md", ".markdown"):
            saved_mode = str(self.settings.value("markdown_resource_mode", "resource") or "resource")
            default_index = 0 if saved_mode != "inline" else 1
            choice, accepted = QInputDialog.getItem(
                self,
                "Markdown 导出方式",
                "图片处理方式：",
                ["资源目录模式（推荐，生成 _assets 文件夹）", "内嵌 data URI（单文件）"],
                default_index,
                False,
            )
            if not accepted:
                return
            resource_mode = choice.startswith("资源目录")
            self.settings.setValue("markdown_resource_mode", "resource" if resource_mode else "inline")
        try:
            kind = export_page(page, path, resource_mode=resource_mode)
            self.statusBar().showMessage(f"已导出 {kind}：{path}", 5000)
        except Exception as error:  # noqa: BLE001
            QMessageBox.critical(self, "导出失败", f"无法导出页面：\n{error}")

    def import_file(self) -> None:
        if self.active_section_id is None:
            self.new_section()
            if self.active_section_id is None:
                return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "导入文件",
            "",
            "可导入文件 (*.txt *.md *.markdown *.html *.htm *.docx *.pdf);;所有文件 (*.*)",
        )
        if not path:
            return
        try:
            imported = import_document(path)
        except Exception as error:  # noqa: BLE001
            QMessageBox.critical(self, "导入失败", f"无法读取文件：\n{error}")
            return
        page_id = self.store.create_page(
            self.active_section_id, imported.title, imported.html, imported.text
        )
        if imported.objects:
            self.store.update_page(
                page_id,
                objects=encode_objects(imported.canvas_width, imported.objects),
                record_history=False,
            )
        self.refresh(page_id=page_id)
        self.statusBar().showMessage(f"已导入「{imported.title}」", 4000)

    def batch_import_files(self) -> None:
        if self.active_section_id is None:
            self.new_section()
            if self.active_section_id is None:
                return
        self._flush_save()
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "批量导入文件",
            "",
            "可导入文件 (*.txt *.md *.markdown *.html *.htm *.docx *.pdf);;所有文件 (*.*)",
        )
        if not paths:
            return
        progress = QProgressDialog("正在导入文件…", "取消", 0, len(paths), self)
        progress.setWindowTitle("批量导入")
        progress.setWindowModality(Qt.WindowModal)
        progress.setMinimumDuration(0)
        errors: list[str] = []
        imported_count = 0
        last_page_id: int | None = None
        section_id = self.active_section_id
        for index, source in enumerate(paths):
            if progress.wasCanceled():
                break
            progress.setValue(index)
            QApplication.processEvents()
            try:
                imported = import_document(source)
                page_id = self.store.create_page(
                    section_id, imported.title, imported.html, imported.text
                )
                if imported.objects:
                    self.store.update_page(
                        page_id,
                        objects=encode_objects(imported.canvas_width, imported.objects),
                        record_history=False,
                    )
                last_page_id = page_id
                imported_count += 1
            except Exception as error:  # noqa: BLE001
                errors.append(f"{Path(source).name}: {error}")
        progress.setValue(len(paths))
        progress.close()
        if last_page_id is not None:
            self.refresh(page_id=last_page_id)
        if errors:
            QMessageBox.warning(self, "部分文件导入失败", "\n".join(errors[:10]))
        self.statusBar().showMessage(f"已批量导入 {imported_count} 个文件", 5000)

    def _ocr_options(self) -> dict | None:
        from . import ocr

        languages = ocr.available_languages()
        if not languages:
            raise ocr.OcrUnavailable("没有安装可用的 Windows OCR 语言包")
        from .ocr_dialog import OcrOptionsDialog

        try:
            rotation = int(self.settings.value("ocr_rotation", 0) or 0)
        except (TypeError, ValueError):
            rotation = 0
        dialog = OcrOptionsDialog(
            self,
            languages,
            str(self.settings.value("ocr_language", "") or ""),
            rotation,
            str(self.settings.value("ocr_layout", "paragraph") or "paragraph"),
        )
        if dialog.exec() != QDialog.Accepted:
            return None
        values = dialog.value()
        if not values["language"]:
            values["language"] = languages[0][0]
        self.settings.setValue("ocr_language", values["language"])
        self.settings.setValue("ocr_rotation", values["rotation"])
        self.settings.setValue("ocr_layout", values["layout"])
        return values

    def _ocr_create_pages(self, path: Path, section_id: int, entries: list[dict]) -> list[int]:
        from . import ocr

        is_pdf = path.suffix.lower() == ".pdf"
        pdf_asset = ""
        if is_pdf:
            pdf_asset = f"{uuid.uuid4().hex}.pdf"
            asset_codec.copy_file(path, pdf_asset)
        page_ids: list[int] = []
        for index, entry in enumerate(entries):
            image = entry.get("image")
            if not isinstance(image, QImage) or image.isNull():
                continue
            preview_name = f"{uuid.uuid4().hex}.png"
            if not asset_codec.save_image(preview_name, image):
                continue
            text = str(entry.get("review_text") or "").strip()
            width = 520
            height = max(1, round(width * image.height() / max(1, image.width())))
            html = ocr.text_to_page_html(
                text or "（未识别到文字）", str(entry.get("layout") or "paragraph")
            )
            html += f'<p><img src="asset:{preview_name}" width="{width}" height="{height}" /></p>'
            page_id = self.store.create_page(
                section_id,
                str(entry.get("title") or f"{path.stem} · OCR"),
                html,
                text or "（未识别到文字）",
            )
            if is_pdf and index == 0:
                file_item = {
                    "id": uuid.uuid4().hex,
                    "type": "file",
                    "name": path.name,
                    "asset": pdf_asset,
                    "path": "",
                    "size": path.stat().st_size,
                    "ext": "pdf",
                    "x": 20,
                    "y": 600,
                    "w": 310,
                    "h": 76,
                }
                self.store.update_page(
                    page_id,
                    objects=encode_objects(520, [file_item]),
                    record_history=False,
                )
            page_ids.append(page_id)
        return page_ids

    def _ocr_append_to_current(self, entries: list[dict]) -> bool:
        from . import ocr

        if self.active_page_id is None or self.editor.current_page is None:
            return False
        self._flush_save()
        cursor = self.editor.editor.textCursor()
        cursor.movePosition(QTextCursor.End)
        cursor.beginEditBlock()
        for index, entry in enumerate(entries):
            text = str(entry.get("review_text") or "").strip()
            if not text:
                continue
            if index and cursor.block().text().strip():
                cursor.insertHtml("<hr>")
                cursor.insertBlock()
            elif cursor.block().text().strip():
                cursor.insertBlock()
            cursor.insertHtml(ocr.text_to_page_html(text, str(entry.get("layout") or "paragraph")))
        cursor.endEditBlock()
        self.editor.editor.setTextCursor(cursor)
        self.editor.editor.setFocus()
        self._flush_save()
        return True

    def ocr_recognize_file(self) -> None:
        if self.active_section_id is None:
            self.new_section()
            if self.active_section_id is None:
                return
        path, _ = QFileDialog.getOpenFileName(
            self,
            "OCR 识别图片或 PDF",
            "",
            "图片与 PDF (*.png *.jpg *.jpeg *.bmp *.webp *.tif *.tiff *.pdf);;所有文件 (*.*)",
        )
        if not path:
            return
        source = Path(path)
        section_id = self.active_section_id
        from . import ocr

        try:
            options = self._ocr_options()
        except Exception as error:  # noqa: BLE001
            show_message(self, "OCR 不可用", str(error))
            return
        if options is None:
            return
        language = options["language"]
        rotation = int(options["rotation"])
        layout = options["layout"]
        QApplication.setOverrideCursor(Qt.WaitCursor)
        progress: QProgressDialog | None = None
        try:
            if source.suffix.lower() == ".pdf":
                progress = QProgressDialog("正在识别 PDF 文字…", "取消", 0, 0, self)
                progress.setWindowTitle("OCR 识别")
                progress.setWindowModality(Qt.WindowModal)
                progress.setMinimumDuration(0)
                progress.setValue(0)
                QApplication.processEvents()

                def update_progress(index: int, total: int) -> bool:
                    if progress is None:
                        return True
                    progress.setMaximum(total)
                    progress.setValue(index)
                    QApplication.processEvents()
                    return not progress.wasCanceled()

                pages = ocr.recognize_pdf(source, update_progress, language, rotation, layout)
                progress.close()
                progress = None
                entries = [
                    {
                        "title": f"{source.stem} · 第 {number} 页",
                        "text": text,
                        "image": image,
                        "layout": layout,
                    }
                    for number, image, text in pages
                ]
            else:
                image = QImage(str(source))
                if image.isNull():
                    raise ValueError("无法读取图片")
                text = ocr.recognize_qimage(image, language, rotation, layout)
                entries = [
                    {"title": f"{source.stem} · OCR", "text": text, "image": image, "layout": layout}
                ]
        except Exception as error:  # noqa: BLE001
            if progress is not None:
                progress.close()
            QApplication.restoreOverrideCursor()
            QApplication.processEvents()
            show_message(self, "OCR 失败", f"无法完成文字识别：\n{error}")
            return
        QApplication.restoreOverrideCursor()
        if not entries:
            show_message(self, "OCR 已取消", "没有可处理的识别结果。")
            return
        from .ocr_dialog import OcrReviewDialog

        review = OcrReviewDialog(self, entries, can_append=self.active_page_id is not None)
        if review.exec() != QDialog.Accepted:
            return
        reviewed = review.reviewed_entries()
        if review.action == "append":
            if self._ocr_append_to_current(reviewed):
                self.statusBar().showMessage("OCR 文字已追加到当前页面", 5000)
            return
        page_ids = self._ocr_create_pages(source, section_id, reviewed)
        if page_ids:
            self.refresh(page_id=page_ids[0])
            self.statusBar().showMessage(f"OCR 已生成 {len(page_ids)} 个页面", 5000)

    def open_data_folder(self) -> None:
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(DATA_DIR)))

    def backup_all_data(self) -> None:
        self._flush_save()
        default = Path.home() / f"PyNote-backup-{datetime.now():%Y%m%d-%H%M}.zip"
        path, _ = QFileDialog.getSaveFileName(
            self, "备份全部数据", str(default), "PyNote 备份 (*.zip)"
        )
        if not path:
            return
        if not path.lower().endswith(".zip"):
            path += ".zip"
        try:
            target = self.store.export_backup(path, APP_VERSION)
        except OSError as error:
            show_message(self, "备份失败", f"无法写入备份文件：\n{error}")
            return
        size = target.stat().st_size / 1024 / 1024
        show_message(
            self,
            "备份完成",
            f"已备份全部笔记和资源：\n{target}\n\n大小：{size:.2f} MB",
        )

    def restore_all_data(self) -> None:
        self._flush_save()
        path, _ = QFileDialog.getOpenFileName(
            self, "从备份恢复", str(Path.home()), "PyNote 备份 (*.zip)"
        )
        if not path:
            return
        backup_password = None
        try:
            manifest = self.store.backup_manifest(path)
        except Exception as error:  # noqa: BLE001
            show_message(self, "恢复失败", f"无法读取备份：\n{error}")
            return
        if manifest.get("encrypted") and not self.store.password:
            backup_password, accepted = QInputDialog.getText(
                self,
                "解锁备份",
                "这个备份已加密，请输入备份密码：",
                QLineEdit.Password,
            )
            if not accepted:
                return
        if not confirm(
            self,
            "恢复备份",
            "恢复会用备份内容替换当前全部笔记和资源，确定继续吗？",
            "恢复前会自动把当前数据库另存到 backups 目录。",
            "恢复",
        ):
            return
        self.save_timer.stop()
        self._journal_timer.stop()
        try:
            self.store.restore_backup(path, password=backup_password)
        except Exception as error:  # noqa: BLE001
            show_message(self, "恢复失败", f"无法恢复备份：\n{error}")
            return
        self.recovery.clear_all()
        self.active_notebook_id = None
        self.active_section_id = None
        self.active_page_id = None
        self._last_page_by_section.clear()
        self._dirty = False
        self.editor.clear_page()
        self.refresh()
        self.statusBar().showMessage("已从备份恢复数据", 5000)
        show_message(self, "恢复完成", "笔记和资源已从备份恢复。")

    def open_maintenance(self) -> None:
        self._flush_save()
        dialog = MaintenanceDialog(self, self.store)
        dialog.exec()
        if self.active_page_id is not None:
            page = self.store.get_page(self.active_page_id)
            if page:
                self.page_pane.update_page(page)
                self._load_page(self.active_page_id, select=False, flush=False)

    def set_access_password(self) -> None:
        if self.store.password:
            return
        password, accepted = QInputDialog.getText(
            self, "设置访问密码", "请输入访问密码（至少 4 位）：", QLineEdit.Password
        )
        if not accepted:
            return
        password = str(password or "")
        if len(password) < 4:
            show_message(self, "密码太短", "访问密码至少需要 4 个字符。")
            return
        repeated, accepted = QInputDialog.getText(
            self, "确认访问密码", "请再次输入密码：", QLineEdit.Password
        )
        if not accepted:
            return
        if repeated != password:
            show_message(self, "两次密码不一致", "请重新设置访问密码。")
            return
        if not confirm(
            self,
            "设置访问密码",
            "设置后，数据库和图片/附件资源都会加密保存。",
            "下次启动需要输入密码。密码无法找回，请务必自行备份并记住密码。",
            "设置密码",
        ):
            return
        self._flush_save()
        try:
            self.store.enable_encryption(password)
        except Exception as error:  # noqa: BLE001
            show_message(self, "加密失败", f"无法设置访问密码：\n{error}")
            return
        self.statusBar().showMessage("访问密码已设置，数据库与资源已加密", 5000)
        show_message(self, "设置成功", "数据已加密。下次启动 PyNote 时需要输入访问密码。")

    def remove_access_password(self) -> None:
        if not self.store.password:
            return
        if not confirm(
            self,
            "移除访问密码",
            "移除后，数据库和图片/附件资源将不再加密保存。",
            "下次启动不需要输入密码。请确认当前电脑是安全的。",
            "移除密码",
        ):
            return
        self._flush_save()
        try:
            self.store.disable_encryption()
        except Exception as error:  # noqa: BLE001
            show_message(self, "移除失败", f"无法移除访问密码：\n{error}")
            return
        self.statusBar().showMessage("访问密码已移除", 5000)

    # ------------------------------------------------------------------ 对话框
    def open_search(self) -> None:
        dialog = SearchDialog(self, self.store, self.icons, self.theme)
        dialog.pageActivated.connect(self._goto_page)
        dialog.exec()

    # ------------------------------------------------------------------ 大纲
    def toggle_outline(self) -> None:
        if self.outline_dock.isVisible():
            self.outline_dock.hide()
        else:
            self._refresh_outline()
            self.outline_dock.show()
            self.outline_dock.raise_()

    def _refresh_outline(self) -> None:
        if not hasattr(self, "outline_panel"):
            return
        self.outline_panel.set_headings(self.editor.headings())

    def _goto_page(self, page_id: int) -> None:
        location = self.store.page_location(page_id)
        if not location:
            return
        self.refresh(
            notebook_id=int(location["notebook_id"]),
            section_id=int(location["section_id"]),
            page_id=page_id,
        )
        self.editor.focus_body()

    def open_todos(self) -> None:
        self._flush_save()
        book = self.store.get_notebook(self.active_notebook_id) if self.active_notebook_id else None
        section = self.store.get_section(self.active_section_id) if self.active_section_id else None
        dialog = TodoDashboardDialog(
            self,
            self.store,
            self.icons,
            self.theme,
            self.active_notebook_id,
            book["name"] if book else "",
            self.active_section_id,
            section["name"] if section else "",
        )
        dialog.exec()
        target = dialog.goto_target
        if target is not None:
            self._goto_page(target[0])
            if target[1] >= 0:
                self.editor.goto_todo(target[1], target[2] if len(target) > 2 else "")
            else:
                self.editor.focus_body()
            return
        if dialog.did_change and self.active_page_id is not None:
            page = self.store.get_page(self.active_page_id)
            if page:
                self.page_pane.update_page(page)
                self._load_page(self.active_page_id, select=False, flush=False)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        if not self._first_shown:
            self._first_shown = True
            QTimer.singleShot(0, self._focus_on_start)
            if DATA_DIR_FALLBACK:
                self.statusBar().showMessage(f"默认数据目录不可写，笔记已保存到：{DATA_DIR}", 15000)

    def open_trash(self) -> None:
        dialog = TrashDialog(self, self.store, self.icons, self.theme)
        dialog.changed.connect(lambda: setattr(self, "_trash_changed", True))
        dialog.exec()
        if self._trash_changed:
            self._trash_changed = False
            self.refresh(page_id=self.active_page_id)

    def _show_more_menu(self) -> None:
        menu = QMenu(self)

        def add(command_id: str) -> None:
            action = self.commands.action(command_id, menu)
            if action is not None:
                menu.addAction(action)

        add("notebook.new")
        add("section.new")
        add("page.new")
        add("template.new")
        if self.active_page_id:
            add("template.save")
        add("template.manage")
        menu.addSeparator()
        add("search.open")
        add("todo.dashboard")
        add("page.tags")
        add("outline.toggle")
        add("trash.open")
        menu.addSeparator()
        add("file.import")
        add("file.import_many")
        add("file.ocr")
        if self.active_section_id is not None:
            add("file.export_section")
        if self.active_notebook_id is not None:
            add("file.export_notebook")
            add("file.share")
        if self.active_page_id:
            add("ink.toggle")
            add("page.export")
            add("page.print")
            add("page.split")
            add("page.merge")
            add("page.history")
        menu.addSeparator()
        add("data.folder")
        add("data.backup")
        add("data.restore")
        add("data.maintenance")
        add("data.set_password")
        add("data.remove_password")
        add("app.command_palette")
        add("app.about")
        menu.addSeparator()
        add("app.quit")
        menu.exec(self.more_button.mapToGlobal(self.more_button.rect().bottomLeft()))

    def _export_current_page(self) -> None:
        if self.active_page_id:
            self.export_page_by_id(self.active_page_id)

    def print_current_page(self) -> None:
        if self.active_page_id is None:
            return
        self._flush_save()
        page = self.editor.page_payload()
        if page is None:
            return
        options = PrintOptionsDialog(self)
        if options.exec() != QDialog.Accepted:
            return
        values = options.value()
        pages = [page]
        if values["scope"] == "section" and self.active_section_id is not None:
            pages = self.store.list_pages(self.active_section_id)
        show_print_preview(
            self,
            pages,
            margin_mm=values["margin_mm"],
            scale_percent=values["scale_percent"],
        )

    def split_current_page(self) -> None:
        if self.active_page_id is None:
            return
        self._flush_save()
        page = self.store.get_page(self.active_page_id)
        if not page:
            return
        position = self.editor.editor.textCursor().position()
        document = QTextDocument()
        document.setDefaultFont(self.editor._body_font())
        canvas_width = max(1, self.editor.editor.viewport().width())
        document.setTextWidth(canvas_width)
        document.setHtml(self.editor.editor.toHtml())
        if position <= 0 or position >= document.characterCount() - 1:
            show_message(self, "无法拆分", "请把光标放在页面中间需要拆分的位置。")
            return
        cutter = QTextCursor(document)
        cutter.setPosition(position)
        split_y = float(document.documentLayout().blockBoundingRect(cutter.block()).top())
        cutter.movePosition(QTextCursor.End, QTextCursor.KeepAnchor)
        fragment = cutter.selection()
        second = QTextDocument()
        second.setDefaultFont(self.editor._body_font())
        second_cursor = QTextCursor(second)
        second_cursor.insertFragment(fragment)
        second_text = second.toPlainText().strip()
        if not second_text:
            show_message(self, "无法拆分", "光标后面没有可拆出的内容。")
            return
        cutter.removeSelectedText()
        first_html = document.toHtml()
        first_text = document.toPlainText()
        title = (page.get("title") or "无标题页面") + " · 拆分"
        new_page_id = self.store.create_page(
            int(page["section_id"]),
            title,
            second.toHtml(),
            second_text,
            at_top=False,
        )
        self.store.update_page(
            self.active_page_id,
            html=first_html,
            text=first_text,
        )
        ink_data, _ = normalize_ink(decode_json(page.get("ink"), {}))
        objects_data, _ = normalize_objects(decode_json(page.get("objects"), {}))
        first_strokes: list[dict] = []
        second_strokes: list[dict] = []
        for stroke in ink_data.get("strokes", []):
            points = stroke.get("points", [])
            first_y = float(points[0][1]) if points and isinstance(points[0], list) and len(points[0]) >= 2 else 0.0
            if first_y >= split_y:
                shifted = copy.deepcopy(stroke)
                for point in shifted.get("points", []):
                    if isinstance(point, list) and len(point) >= 2:
                        point[1] = max(0.0, float(point[1]) - split_y)
                second_strokes.append(shifted)
            else:
                first_strokes.append(copy.deepcopy(stroke))
        first_objects: list[dict] = []
        second_objects: list[dict] = []
        for item in objects_data.get("items", []):
            center_y = float(item.get("y", 0)) + float(item.get("h", 0)) / 2
            if center_y >= split_y:
                shifted_item = copy.deepcopy(item)
                shifted_item["y"] = max(0.0, float(shifted_item.get("y", 0)) - split_y)
                second_objects.append(shifted_item)
            else:
                first_objects.append(copy.deepcopy(item))
        old_ink_height = max(float(ink_data.get("height", 0) or 0), split_y, 120.0)
        first_ink = encode_ink(canvas_width, max(split_y, 120.0), first_strokes)
        second_ink = encode_ink(canvas_width, max(old_ink_height - split_y, 120.0), second_strokes)
        first_objects_json = encode_objects(canvas_width, first_objects)
        second_objects_json = encode_objects(canvas_width, second_objects)
        self.store.update_page(
            self.active_page_id,
            ink=first_ink,
            objects=first_objects_json,
        )
        self.store.update_page(
            new_page_id,
            ink=second_ink,
            objects=second_objects_json,
            record_history=False,
        )
        self.save_timer.stop()
        self._dirty = False
        self.refresh(page_id=self.active_page_id)
        self.statusBar().showMessage(f"已拆分为新页面 #{new_page_id}", 4000)

    def merge_next_page(self) -> None:
        if self.active_page_id is None:
            return
        self._flush_save()
        page = self.store.get_page(self.active_page_id)
        if not page:
            return
        pages = self.store.list_pages(int(page["section_id"]))
        current_index = next(
            (index for index, item in enumerate(pages) if item["id"] == self.active_page_id),
            -1,
        )
        if current_index < 0 or current_index + 1 >= len(pages):
            show_message(self, "无法合并", "当前分区后面没有可以合并的页面。")
            return
        next_page = self.store.get_page(int(pages[current_index + 1]["id"]))
        if not next_page:
            return
        next_title = next_page.get("title") or "无标题页面"
        if not confirm(
            self,
            "合并页面",
            f"将下一页「{next_title}」合并到当前页？",
            "合并后下一页会进入回收站，可以手动恢复。",
            "合并",
        ):
            return
        document = QTextDocument()
        document.setDefaultFont(self.editor._body_font())
        canvas_width = max(1, self.editor.editor.viewport().width())
        document.setTextWidth(canvas_width)
        document.setHtml(page.get("html") or "")
        document.documentLayout().documentSize()
        offset = float(document.size().height()) + 42.0
        cursor = QTextCursor(document)
        cursor.movePosition(QTextCursor.End)
        if not document.isEmpty():
            cursor.insertHtml("<hr>")
        cursor.insertHtml(page_body_html(next_page))
        ink_current, _ = normalize_ink(decode_json(page.get("ink"), {}))
        ink_next, _ = normalize_ink(decode_json(next_page.get("ink"), {}))
        merged_strokes = [copy.deepcopy(stroke) for stroke in ink_current.get("strokes", [])]
        for stroke in ink_next.get("strokes", []):
            shifted = copy.deepcopy(stroke)
            for point in shifted.get("points", []):
                if isinstance(point, list) and len(point) >= 2:
                    point[1] = float(point[1]) + offset
            merged_strokes.append(shifted)
        objects_current, _ = normalize_objects(decode_json(page.get("objects"), {}))
        objects_next, _ = normalize_objects(decode_json(next_page.get("objects"), {}))
        merged_items = [copy.deepcopy(item) for item in objects_current.get("items", [])]
        for item in objects_next.get("items", []):
            shifted_item = copy.deepcopy(item)
            shifted_item["y"] = float(shifted_item.get("y", 0)) + offset
            merged_items.append(shifted_item)
        merged_ink = encode_ink(
            max(canvas_width, float(ink_current.get("width", 0) or 0), float(ink_next.get("width", 0) or 0)),
            max(float(ink_current.get("height", 0) or 0), offset + float(ink_next.get("height", 0) or 0)),
            merged_strokes,
        )
        merged_objects = encode_objects(canvas_width, merged_items)
        self.store.update_page(
            self.active_page_id,
            html=document.toHtml(),
            text=document.toPlainText(),
            ink=merged_ink,
            objects=merged_objects,
        )
        self.store.soft_delete_page(int(next_page["id"]))
        self.save_timer.stop()
        self._dirty = False
        self.refresh(page_id=self.active_page_id)
        self.statusBar().showMessage(f"已合并「{next_title}」", 4000)

    def open_history(self) -> None:
        if self.active_page_id is None:
            return
        self._flush_save()
        dialog = HistoryDialog(self, self.store, self.active_page_id)
        dialog.exec()
        if dialog.result() == QDialog.Accepted:
            self.refresh(page_id=self.active_page_id)
            self.statusBar().showMessage("已恢复页面历史版本", 4000)

    def show_about(self) -> None:
        QMessageBox.about(
            self,
            "关于 PyNote",
            f"""<p style="font-size:15px"><b>PyNote {APP_VERSION}</b></p>
            <p>一个本地优先、OneNote 风格的笔记本。<br>
            所有笔记保存在你自己的电脑上，不需要账号，也不联网。</p>
            <p style="color:#888">数据位置：{escape_html(str(DATA_DIR))}<br>
            来源：{escape_html(DATA_DIR_SOURCE)}</p>
            <p style="color:#888">用 Python + PySide6 写成。</p>""",
        )

    def open_command_palette(self) -> None:
        from .command_palette import CommandPalette

        dialog = CommandPalette(self, self.commands)
        dialog.exec()

    # ------------------------------------------------------------------ 状态
    def _restore_state(self) -> None:
        geometry = self.settings.value("geometry")
        if geometry:
            self.restoreGeometry(geometry)
        sizes = self.settings.value("splitter")
        if isinstance(sizes, str):
            sizes = [part for part in sizes.replace(",", " ").split() if part]
        if sizes:
            try:
                self.splitter.setSizes([int(value) for value in sizes])
            except (TypeError, ValueError):
                pass

        last_page = self.settings.value("last_page")
        if last_page:
            try:
                location = self.store.page_location(int(last_page))
            except (TypeError, ValueError):
                location = None
            if location:
                self.active_page_id = int(last_page)
                self.refresh(
                    notebook_id=int(location["notebook_id"]),
                    section_id=int(location["section_id"]),
                    page_id=int(last_page),
                )
                return
        self.refresh()

    def _focus_on_start(self) -> None:
        if self.active_page_id is not None:
            self.editor.focus_body()
        elif self.page_pane.list.count():
            self.page_pane.list.setFocus()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._journal_timer.stop()
        self._flush_save()
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("splitter", self.splitter.sizes())
        self.settings.setValue("theme", self.theme.name)
        self.settings.sync()
        self.store.close()
        super().closeEvent(event)
