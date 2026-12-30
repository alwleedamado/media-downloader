"""Themed confirmation dialog."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)


class ConfirmDialog(QDialog):
    def __init__(self, parent, title, message, confirm_text="Remove",
                 cancel_text="Cancel", danger=True):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.approved = False

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(14)
        label = QLabel(message, self)
        label.setWordWrap(True)
        layout.addWidget(label)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        if cancel_text:
            cancel = QPushButton(cancel_text, self)
            cancel.clicked.connect(self.reject)
            buttons.addWidget(cancel)
        confirm = QPushButton(confirm_text, self)
        if danger:
            confirm.setObjectName("danger-button")
        confirm.setDefault(True)
        confirm.clicked.connect(self._approve)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)
        self.setFixedSize(self.sizeHint())

    def _approve(self):
        self.approved = True
        self.accept()
