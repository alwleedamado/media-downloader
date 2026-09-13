"""Centered empty-state overlay."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget


class EmptyState(QWidget):
    actionRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.addStretch(1)
        self.label = QLabel("", self)
        self.label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.label.setProperty("dim", True)
        layout.addWidget(self.label)
        layout.addStretch(1)
        self.label.linkActivated.connect(lambda _link: self.actionRequested.emit())

    def set_message(self, text, action_text=None):
        if action_text:
            self.label.setText(
                f'{text}  <a href="action" style="color: inherit;">'
                f'{action_text}</a>')
        else:
            self.label.setText(text)
