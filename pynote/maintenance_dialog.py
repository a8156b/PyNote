"""数据维护：完整性检查和孤立资源清理。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from .store import Store
from .utils import full_time


class MaintenanceDialog(QDialog):
    def __init__(self, parent: QWidget | None, store: Store) -> None:
        super().__init__(parent)
        self.store = store
        self.setWindowTitle("数据维护")
        self.setModal(True)
        self.resize(620, 460)
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 16)
        layout.setSpacing(10)
        title = QLabel("数据维护", self)
        title.setObjectName("DialogTitle")
        layout.addWidget(title)
        hint = QLabel(
            "检查数据库、外键、资源引用和文件缺失。清理孤立资源只会删除没有页面引用的附件/图片。",
            self,
        )
        hint.setObjectName("DialogHint")
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.report = QTextBrowser(self)
        self.report.setObjectName("TemplatePreview")
        layout.addWidget(self.report, 1)
        buttons = QHBoxLayout()
        self.check_button = QPushButton("重新检查", self)
        self.clean_button = QPushButton("清理孤立资源", self)
        close_button = QPushButton("关闭", self)
        buttons.addWidget(self.check_button)
        buttons.addWidget(self.clean_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)
        self.check_button.clicked.connect(self._refresh)
        self.clean_button.clicked.connect(self._clean)
        close_button.clicked.connect(self.accept)
        self._refresh()

    def _refresh(self) -> None:
        report = self.store.integrity_report()
        lines = [
            f"<b>数据库完整性：</b>{'正常' if report['integrity'] == ['ok'] else '异常'}",
            f"<b>外键检查：</b>{'正常' if not report['foreign_keys'] else len(report['foreign_keys'])} 个问题",
            f"<b>已登记资源：</b>{report['assets']} 个",
            f"<b>孤立资源：</b>{len(report['orphan_assets'])} 个",
            f"<b>未登记文件：</b>{len(report['untracked_files'])} 个",
            f"<b>缺失文件：</b>{len(report['missing_files'])} 个",
            f"<b>检查时间：</b>{full_time(report.get('checked_at')) if report.get('checked_at') else ''}",
        ]
        if report["orphan_assets"]:
            lines.append(
                "<p style='color:#8c857d;'>孤立资源示例："
                + ", ".join(asset["name"] for asset in report["orphan_assets"][:8])
                + "</p>"
            )
        if report["missing_files"]:
            lines.append(
                "<p style='color:#c0392b;'>缺失文件："
                + ", ".join(item["name"] for item in report["missing_files"][:8])
                + "</p>"
            )
        self.report.setHtml("<br>".join(lines))
        self.clean_button.setEnabled(bool(report["orphan_assets"] or report["untracked_files"]))

    def _clean(self) -> None:
        if QMessageBox.question(
            self,
            "清理孤立资源",
            "确定删除没有被任何页面引用的图片/附件文件吗？",
            QMessageBox.Yes | QMessageBox.No,
            QMessageBox.No,
        ) != QMessageBox.Yes:
            return
        removed, freed = self.store.cleanup_orphan_assets()
        self._refresh()
        self.report.append(
            f"<p><b>已清理：</b>{removed} 个资源，释放 {freed / 1024 / 1024:.2f} MB</p>"
        )
