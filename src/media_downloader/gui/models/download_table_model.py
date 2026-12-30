"""QAbstractTableModel backing the FDM-style transfer table."""

from collections import defaultdict

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    Qt,
    Signal,
)

from ...constants import (
    DONE,
    DOWNLOADING,
    ERROR,
    PAUSED,
    PENDING,
)
from ...core.models import Entry

COL_NAME = "name"
COL_STATUS = "status"
COL_PROGRESS = "progress"
COL_SIZE = "size"
COL_SPEED = "speed"
COL_ETA = "eta"
COL_FORMAT = "format"
COL_ITEMS = "items"
COL_ADDED = "added"
COL_DESTINATION = "destination"

COLUMNS = (
    (COL_NAME, "Name", 300),
    (COL_STATUS, "Status", 110),
    (COL_PROGRESS, "Progress", 130),
    (COL_SIZE, "Size", 90),
    (COL_SPEED, "Speed", 95),
    (COL_ETA, "ETA", 80),
    (COL_FORMAT, "Format", 140),
    (COL_ITEMS, "Items", 70),
    (COL_ADDED, "Added", 120),
    (COL_DESTINATION, "Destination", 260),
)
COLUMN_IDS = tuple(column_id for column_id, _t, _w in COLUMNS)
COLUMN_TITLES = {column_id: title for column_id, title, _w in COLUMNS}
COLUMN_DEFAULT_WIDTHS = {column_id: width for column_id, _t, width in COLUMNS}

ProgressRole = Qt.ItemDataRole.UserRole + 1
StatusRole = Qt.ItemDataRole.UserRole + 2
EntryIdRole = Qt.ItemDataRole.UserRole + 3
FormatRole = Qt.ItemDataRole.UserRole + 4
SortRole = Qt.ItemDataRole.UserRole + 5


class DownloadTableModel(QAbstractTableModel):
    formatEditRequested = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.entries = []
        self.row_by_id = {}
        self.telemetry = defaultdict(dict)

    def set_entries(self, entries):
        self.beginResetModel()
        self.entries = list(entries)
        self.row_by_id = {entry.id: row for row, entry in enumerate(self.entries)}
        self.endResetModel()

    def upsert_entry(self, entry):
        if entry.id in self.row_by_id:
            row = self.row_by_id[entry.id]
            self.entries[row] = entry
            self.row_changed(row)
        else:
            count = len(self.entries)
            self.beginInsertRows(QModelIndex(), count, count)
            self.entries.append(entry)
            self.row_by_id[entry.id] = count
            self.endInsertRows()

    def remove_entry(self, entry_id):
        if entry_id not in self.row_by_id:
            return
        row = self.row_by_id.pop(entry_id)
        self.beginRemoveRows(QModelIndex(), row, row)
        del self.entries[row]
        self.row_by_id = {e.id: i for i, e in enumerate(self.entries)}
        self.endRemoveRows()

    def entry_at(self, row):
        return self.entries[row] if 0 <= row < len(self.entries) else None

    def entry_by_id(self, entry_id):
        row = self.row_by_id.get(entry_id)
        return self.entries[row] if row is not None else None

    def row_changed(self, row):
        self.dataChanged.emit(self.index(row, 0),
                              self.index(row, len(COLUMNS) - 1))

    def apply_telemetry(self, entry_id, state):
        self.telemetry[entry_id].update(state)
        row = self.row_by_id.get(entry_id)
        if row is None:
            return
        left = self.index(row, COLUMN_IDS.index(COL_PROGRESS))
        right = self.index(row, COLUMN_IDS.index(COL_ITEMS))
        self.dataChanged.emit(left, right)

    def clear_telemetry(self, entry_id):
        self.telemetry.pop(entry_id, None)
        row = self.row_by_id.get(entry_id)
        if row is not None:
            self.row_changed(row)

    def entry_id_at(self, index):
        return index.sibling(index.row(), 0).data(EntryIdRole)

    # ----- Qt model API -----

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.entries)

    def columnCount(self, parent=QModelIndex()):
        return len(COLUMNS)

    def headerData(self, section, orientation, role=Qt.ItemDataRole.DisplayRole):
        if orientation != Qt.Orientation.Horizontal:
            return None
        if role == Qt.ItemDataRole.DisplayRole:
            column_id = COLUMN_IDS[section]
            return COLUMN_TITLES[column_id]
        return None

    def flags(self, index, ):
        flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
        if self.column_id(index.column()) == COL_FORMAT:
            entry = self.entry_at(index.row())
            if entry and entry.status in (PENDING, PAUSED):
                flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    @staticmethod
    def column_id(column):
        return COLUMN_IDS[column]

    def data(self, index, role=Qt.ItemDataRole.DisplayRole):
        if not index.isValid():
            return None
        entry = self.entry_at(index.row())
        if entry is None:
            return None
        column_id = COLUMN_IDS[index.column()]
        state = self.telemetry.get(entry.id, {})

        if role == EntryIdRole:
            return entry.id
        if role == StatusRole:
            return entry.status
        if role == Qt.ItemDataRole.ToolTipRole:
            return self._tooltip(entry, column_id, state)
        if role == FormatRole:
            return self._format_cell(entry)

        if column_id == COL_NAME:
            if role == Qt.ItemDataRole.DisplayRole:
                return entry.display_title
            return None
        if column_id == COL_STATUS:
            if role == Qt.ItemDataRole.DisplayRole:
                return entry.display_status
            return None
        if column_id == COL_PROGRESS:
            pct = self._progress(entry, state)
            if role == ProgressRole:
                return pct
            if role == Qt.ItemDataRole.DisplayRole:
                return f"{pct:.0f}%" if pct is not None else "\u2014"
            if role == Qt.ItemDataRole.TextAlignmentRole:
                return int(Qt.AlignmentFlag.AlignCenter)
            return None
        if role != Qt.ItemDataRole.DisplayRole:
            return None

        if column_id == COL_SIZE:
            return state.get("size") or "\u2014"
        if column_id == COL_SPEED:
            return state.get("speed") or "\u2014"
        if column_id == COL_ETA:
            return state.get("eta") or "\u2014"
        if column_id == COL_FORMAT:
            return self._format_cell(entry)
        if column_id == COL_ITEMS:
            item, total = state.get("item"), state.get("total")
            if entry.kind == "video":
                return "\u2014"
            if item and total:
                return f"{item}/{total}"
            if entry.done:
                return "\u2713"
            return "\u2014"
        if column_id == COL_ADDED:
            return (entry.added_at or "").replace("T", " ")
        if column_id == COL_DESTINATION:
            return entry.directory
        return None

    def _progress(self, entry, state):
        if entry.status == DONE:
            return 100.0
        pct = state.get("pct")
        if pct is None:
            return None
        item, total = state.get("item"), state.get("total")
        if entry.kind in ("playlist", "channel") and item and total and total > 0:
            return min(((item - 1) + pct / 100.0) / total * 100.0, 100.0)
        return min(pct, 100.0)

    def _format_cell(self, entry):
        if entry.format_label:
            return entry.format_label
        if entry.format_selector:
            return entry.format_selector
        if entry.audio_only:
            return "Audio"
        if entry.quality:
            return f"{entry.quality} \xb7 auto"
        return "Automatic"

    def _tooltip(self, entry, column_id, state):
        if column_id == COL_NAME:
            lines = [entry.display_title, entry.url]
            if entry.has_error:
                lines.append("")
                lines.append(entry.last_error or "yt-dlp failed")
                lines.append(f"attempts: {entry.attempts}")
            return "\n".join(lines)
        if column_id == COL_STATUS and entry.has_error:
            return (entry.last_error or "yt-dlp failed")
        if column_id == COL_FORMAT:
            detail = entry.format_selector or "automatic (best available)"
            return f"selector: {detail}"
        return None
