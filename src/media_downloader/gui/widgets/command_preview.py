"""Effective yt-dlp command preview with copy support."""

import subprocess

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QApplication,
    QHBoxLayout,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
    QWidget,
)


class CommandPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        row = QHBoxLayout()
        row.addStretch(1)
        self.copy_button = QPushButton("Copy", self)
        self.copy_button.clicked.connect(self._copy)
        row.addWidget(self.copy_button)
        layout.addLayout(row)
        self.view = QPlainTextEdit(self)
        self.view.setReadOnly(True)
        self.view.setMaximumHeight(88)
        self.view.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
        layout.addWidget(self.view)

    def set_command(self, cmd):
        if not cmd:
            self.view.setPlainText("")
            return
        try:
            text = subprocess.list2cmdline(cmd)
        except (TypeError, ValueError):
            text = " ".join(str(part) for part in cmd)
        self.view.setPlainText(text)

    def _copy(self):
        QApplication.clipboard().setText(self.view.toPlainText())
