"""Active-downloads panel: one card per running job, auto-hidden when idle."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QProgressBar,
    QVBoxLayout,
    QWidget,
)

from .. import theme as C


class ActiveJobCard(QFrame):
    stopRequested = Signal(int)

    def __init__(self, entry_id, title, parent=None):
        super().__init__(parent)
        self.entry_id = entry_id
        self.setObjectName("active-card")
        self.setStyleSheet(
            "#active-card { background: @surface; border: 1px solid @border; "
            "border-radius: @radius; }".replace("@surface", C.theme.tokens["surface"])
            .replace("@border", C.theme.tokens["border"])
            .replace("@radius", f"{C.RADIUS}px"))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 9, 12, 9)
        layout.setSpacing(6)

        top = QHBoxLayout()
        top.setSpacing(8)
        self.title_label = QLabel(title, self)
        self.title_label.setMaximumWidth(420)
        self.bar = QProgressBar(self)
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(False)
        self.info_label = QLabel("starting\u2026", self)
        self.info_label.setProperty("mono", True)
        self.info_label.setStyleSheet(
            f"color: {C.theme.tokens['text_dim']};")
        self.stop_button = QPushButton("Pause", self)
        self.stop_button.setObjectName("flat")
        self.stop_button.clicked.connect(self._emit_stop)
        top.addWidget(self.title_label)
        top.addWidget(self.bar, 1)
        top.addWidget(self.info_label)
        top.addWidget(self.stop_button)
        layout.addLayout(top)

        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        self.thin = QProgressBar(self)
        self.thin.setProperty("thin", True)
        self.thin.setRange(0, 100)
        self.thin.setValue(0)
        self.thin.setTextVisible(False)
        self.thin.setMaximumHeight(3)
        self.sub_label = QLabel(" ", self)
        self.sub_label.setProperty("dim", True)
        bottom.addWidget(self.thin, 1)
        bottom.addWidget(self.sub_label)
        layout.addLayout(bottom)

    def _emit_stop(self):
        self.stopRequested.emit(self.entry_id)

    def update_state(self, state):
        pct = state.get("pct")
        if pct is not None:
            self.bar.setValue(int(min(pct, 100.0)))
            text = f"{pct:.0f}% of {state.get('size', '')}"
            if state.get("speed"):
                text += f" \xb7 {state['speed']}"
            if state.get("eta"):
                text += f" \xb7 ETA {state['eta']}"
            self.info_label.setText(text)
        else:
            self.bar.setValue(0)
            self.info_label.setText(state.get("size") or "\u2026")
        item, total = state.get("item"), state.get("total")
        if pct is not None and item and total:
            overall = ((item - 1) + pct / 100.0) / total * 100.0
            self.thin.setValue(int(min(overall, 100.0)))
            self.sub_label.setText(
                f"{overall:.0f}% of this playlist \xb7 video {item}/{total}")

    def mark_stopping(self):
        self.stop_button.setText("Stopping\u2026")
        self.stop_button.setEnabled(False)


class ActiveJobsPanel(QWidget):
    stopRequested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 4, 0, 4)
        outer.setSpacing(4)
        header = QHBoxLayout()
        self.heading = QLabel("ACTIVE", self)
        self.heading.setProperty("heading", True)
        header.addWidget(self.heading)
        header.addStretch(1)
        outer.addLayout(header)
        self.cards_host = QWidget(self)
        self.cards_layout = QVBoxLayout(self.cards_host)
        self.cards_layout.setContentsMargins(0, 0, 0, 0)
        self.cards_layout.setSpacing(4)
        outer.addWidget(self.cards_host)
        self.cards = {}
        self.set_visible(False)

    def set_visible(self, visible):
        self.setVisible(visible)

    def begin_job(self, entry_id, title):
        card = ActiveJobCard(entry_id, title, self)
        card.stopRequested.connect(self._forward_stop)
        self.cards[entry_id] = card
        self.cards_layout.addWidget(card)
        self._refresh()
        self.set_visible(True)

    def _forward_stop(self, entry_id):
        self.stopRequested.emit(entry_id)

    def update_job(self, entry_id, state):
        card = self.cards.get(entry_id)
        if card is not None:
            card.update_state(state)

    def mark_stopping(self, entry_id):
        card = self.cards.get(entry_id)
        if card is not None:
            card.mark_stopping()

    def finish_job(self, entry_id):
        card = self.cards.pop(entry_id, None)
        if card is not None:
            card.setParent(None)
            card.deleteLater()
        self._refresh()
        self.set_visible(bool(self.cards))

    def _refresh(self):
        count = len(self.cards)
        self.heading.setText(f"ACTIVE DOWNLOADS \xb7 {count}" if count else "ACTIVE")
