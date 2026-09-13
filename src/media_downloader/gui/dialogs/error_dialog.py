"""Error detail dialog with retry."""

from PySide6.QtWidgets import (
    QDialog,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QVBoxLayout,
)


class ErrorDialog(QDialog):
    def __init__(self, parent, title, message, detail="", retry_text=None,
                 font_mono=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(520)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 14)
        layout.setSpacing(10)
        header = QLabel(message, self)
        header.setWordWrap(True)
        layout.addWidget(header)
        if detail:
            view = QPlainTextEdit(self)
            view.setReadOnly(True)
            view.setPlainText(detail)
            if font_mono:
                from PySide6.QtGui import QFont

                view.setFont(QFont(font_mono, 9))
            view.setMinimumHeight(90)
            layout.addWidget(view)

        self.retry_requested = False
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        close = QPushButton("Close", self)
        close.clicked.connect(self.reject)
        buttons.addWidget(close)
        if retry_text:
            retry = QPushButton(retry_text, self)
            retry.setObjectName("primary-button")
            retry.setDefault(True)
            retry.clicked.connect(self._retry)
            buttons.addWidget(retry)
        layout.addLayout(buttons)

    def _retry(self):
        self.retry_requested = True
        self.accept()
