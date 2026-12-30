"""Grouped Varia-style format selector combo."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QStandardItem, QStandardItemModel
from PySide6.QtWidgets import QComboBox

from ...constants import GROUP_AUDIO_ONLY, GROUP_VIDEO_ONLY


class FormatComboBox(QComboBox):
    GROUP_TITLES = {
        GROUP_VIDEO_ONLY: "Video only",
        GROUP_AUDIO_ONLY: "Audio only",
    }

    def __init__(self, parent=None):
        super().__init__(parent)
        self._model = QStandardItemModel(self)
        self.setModel(self._model)
        self._set_placeholder("Automatic / Best available")
        self._resolving = False

    def _set_placeholder(self, text):
        self.clear()
        item = QStandardItem(text)
        item.setData(None, Qt.ItemDataRole.UserRole)
        self._model.appendRow(item)
        self.setCurrentIndex(0)

    def set_saved_selection(self, label, selector=None):
        """Show the stored selection before resolution completes."""
        self.setEnabled(True)
        self._set_placeholder(label or selector or "Automatic / Best available")
        self.setItemData(0, selector or "", Qt.ItemDataRole.ToolTipRole)

    def begin_resolving(self):
        self._resolving = True
        self.setEnabled(False)
        self._set_placeholder("Resolving available formats\u2026")

    def set_failed(self, message):
        self._resolving = False
        self.setEnabled(True)
        self._set_placeholder("Automatic / Best available")
        self.setItemData(0, message, Qt.ItemDataRole.ToolTipRole)

    def set_channel_default(self, selector, label=None):
        """Single fixed choice for channels (no per-item format picking)."""
        self._resolving = False
        self.setEnabled(True)
        self._set_placeholder(label or "720p or below (highest available)")
        self.setItemData(0, f"selector: {selector}",
                         Qt.ItemDataRole.ToolTipRole)

    def set_resolution(self, resolution):
        """Populate grouped choices; Automatic stays first and selectable."""
        self._resolving = False
        self.setEnabled(True)
        self._model.removeRows(0, self._model.rowCount())

        automatic = QStandardItem("Automatic / Best available")
        automatic.setData(None, Qt.ItemDataRole.UserRole)
        self._model.appendRow(automatic)

        groups = [
            ("Video + Audio",
             [f for f in resolution.formats
              if f.group not in (GROUP_VIDEO_ONLY, GROUP_AUDIO_ONLY)]),
            (self.GROUP_TITLES[GROUP_VIDEO_ONLY],
             [f for f in resolution.formats if f.group == GROUP_VIDEO_ONLY]),
            (self.GROUP_TITLES[GROUP_AUDIO_ONLY],
             [f for f in resolution.formats if f.group == GROUP_AUDIO_ONLY]),
        ]
        for title, formats in groups:
            if not formats:
                continue
            heading = QStandardItem(f"\u2014\u2014 {title} \u2014\u2014")
            heading.setFlags(Qt.ItemFlag.ItemIsEnabled)
            self._model.appendRow(heading)
            for fmt in formats:
                item = QStandardItem(fmt.label or fmt.selector)
                item.setData(fmt, Qt.ItemDataRole.UserRole)
                tooltip = [f"selector: {fmt.selector}"]
                if fmt.vcodec:
                    tooltip.append(f"video: {fmt.vcodec}")
                if fmt.acodec:
                    tooltip.append(f"audio: {fmt.acodec}")
                item.setToolTip("\n".join(tooltip))
                self._model.appendRow(item)
        self.setCurrentIndex(0)

    def current_format(self):
        index = self._model.index(self.currentIndex(), 0)
        return index.data(Qt.ItemDataRole.UserRole)

    def select_by_selector(self, selector):
        if not selector:
            self.setCurrentIndex(0)
            return
        for row in range(self._model.rowCount()):
            fmt = self._model.index(row, 0).data(Qt.ItemDataRole.UserRole)
            if fmt is not None and fmt.selector == selector:
                self.setCurrentIndex(row)
                return
        self.setCurrentIndex(0)

    def is_resolving(self):
        return self._resolving
