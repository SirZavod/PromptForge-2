"""Shared read-only report dialog for the Library export/import flow —
same shape as the original's `_show_preview_dialog` (title + read-only
scrollable text + Close), reused here rather than building two near-
identical dialogs for "exported to ..." confirmation and "N imported /
M skipped" results, per the migration plan.

`LibraryExportImportDialog.show_report(parent, title, content)` is the
intended entry point.
"""
from PyQt6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)


class LibraryExportImportDialog(QDialog):
    def __init__(self, title: str, content: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(480, 360)
        self.setSizeGripEnabled(True)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        # Session 87 (F6): this report dialog used to show a bare,
        # default-styled `QLabel` title and a `ghost` Close that read as
        # plain text, so it looked like a debug dump rather than one of
        # the app's dialogs. Use the shared card heading and a normal
        # bordered button (the default action), matching the rest of the
        # app; the size grip helps with long import reports.
        heading = QLabel(title)
        heading.setObjectName("CardHeading")
        layout.addWidget(heading)

        txt = QPlainTextEdit()
        txt.setReadOnly(True)
        txt.setPlainText(content)
        layout.addWidget(txt, 1)

        button_row = QHBoxLayout()
        button_row.addStretch(1)
        btn_close = QPushButton("Close")
        btn_close.setDefault(True)
        btn_close.clicked.connect(self.accept)
        button_row.addWidget(btn_close)
        layout.addLayout(button_row)

    @staticmethod
    def show_report(parent, title, content):
        dlg = LibraryExportImportDialog(title, content, parent=parent)
        dlg.exec()
