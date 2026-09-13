"""Modeless per-job yt-dlp output popup."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)


class JobOutputDialog(QDialog):
    def __init__(self, parent, entry_id, title, lines=(), font_mono=None):
        super().__init__(parent)
        self.entry_id = entry_id
        self.setWindowTitle(f"yt-dlp Output \u2014 {title}")
        self.setModal(False)
        self.resize(720, 420)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, False)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        header = QHBoxLayout()
        label = QLabel(title, self)
        label.setProperty("title", True)
        header.addWidget(label)
        header.addStretch(1)
        self.follow_box = QCheckBox("Follow output", self)
        self.follow_box.setChecked(True)
        header.addWidget(self.follow_box)
        layout.addLayout(header)

        self.view = QPlainTextEdit(self)
        self.view.setReadOnly(True)
        self.view.setMaximumBlockCount(20000)
        if font_mono:
            self.view.setFont(QFont(font_mono, 9))
        layout.addWidget(self.view, 1)

        buttons = QHBoxLayout()
        self.copy_button = QPushButton("Copy", self)
        self.copy_button.clicked.connect(self._copy)
        self.save_button = QPushButton("Save\u2026", self)
        self.save_button.clicked.connect(self._save)
        self.clear_button = QPushButton("Clear", self)
        self.clear_button.clicked.connect(self._clear)
        close_button = QPushButton("Close", self)
        close_button.clicked.connect(self.close)
        buttons.addWidget(self.copy_button)
        buttons.addWidget(self.save_button)
        buttons.addWidget(self.clear_button)
        buttons.addStretch(1)
        buttons.addWidget(close_button)
        layout.addLayout(buttons)

        if lines:
            self.view.setPlainText("\n".join(lines))
            self._scroll_to_end()

    def append_line(self, text):
        self.view.appendPlainText(text)
        if self.follow_box.isChecked():
            self._scroll_to_end()

    def _scroll_to_end(self):
        bar = self.view.verticalScrollBar()
        bar.setValue(bar.maximum())

    def _copy(self):
        from PySide6.QtWidgets import QApplication

        QApplication.clipboard().setText(self.view.toPlainText())

    def _save(self):
        path, _filter = QFileDialog.getSaveFileName(
            self, "Save yt-dlp output", "yt-dlp-output.txt",
            "Text files (*.txt);;All files (*.*)")
        if path:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(self.view.toPlainText())

    def _clear(self):
        self.view.clear()
