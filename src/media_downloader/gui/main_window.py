"""Main window: queue-first download console."""

import os
import shutil
import threading
from collections import deque

from PySide6.QtCore import (
    QObject,
    QSortFilterProxyModel,
    Qt,
    Signal,
)
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QFileDialog,
    QHBoxLayout,
    QHeaderView,
    QInputDialog,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMenu,
    QPushButton,
    QStackedLayout,
    QStatusBar,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from .. import __version__
from . import theme as C
from ..constants import APP_NAME, DONE, DOWNLOADING, ERROR, LOW_SPACE_BYTES, PAUSED, PENDING
from ..core import db
from ..core.downloader import (
    SUCCESS_RC,
    build_cmd,
    cleanup_empty_thumbnails,
    kill_tree,
    run_download,
)
from ..core.organize import detect_output_items, move_completed, move_items, path_from_line
from ..core.downloader import output_template_path
from ..core.ytdlp import failure_hint, fetch_meta
from .delegates.progress_delegate import ProgressDelegate
from .delegates.status_delegate import StatusDelegate
from .dialogs.confirm_dialog import ConfirmDialog
from .dialogs.download_dialog import DownloadDialog
from .dialogs.error_dialog import ErrorDialog
from .dialogs.job_output_dialog import JobOutputDialog
from .dialogs.settings_dialog import SettingsDialog
from .models.download_table_model import (
    COLUMN_DEFAULT_WIDTHS,
    COLUMN_IDS,
    COL_FORMAT,
    DownloadTableModel,
)
from .widgets.active_job import ActiveJobsPanel
from .widgets.empty_state import EmptyState

OUTPUT_BUFFER_LIMIT = 5000

FILTERS = (
    ("all", "All"),
    ("active", "Active"),
    ("paused", "Paused"),
    ("completed", "Completed"),
    ("errors", "Errors"),
)


class JobSignals(QObject):
    progress = Signal(int, dict)
    destination = Signal(int, str)
    output = Signal(int, str)
    moved = Signal(int, str)
    finished = Signal(int, str, str)


class MoveSignals(QObject):
    done = Signal(int, str, str)


class FilterProxyModel(QSortFilterProxyModel):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.filter_mode = "all"
        self.search_text = ""

    def filterAcceptsRow(self, source_row, source_parent):
        model = self.sourceModel()
        entry = model.entry_at(source_row)
        if entry is None:
            return False
        status = entry.status
        mode = self.filter_mode
        if mode == "active" and status not in (PENDING, DOWNLOADING):
            return False
        if mode == "paused" and status != PAUSED:
            return False
        if mode == "completed" and status != DONE:
            return False
        if mode == "errors" and status != ERROR:
            return False
        if self.search_text:
            haystack = " ".join((entry.display_title, entry.url,
                                 entry.directory)).lower()
            if self.search_text not in haystack:
                return False
        return True


class MainWindow(QMainWindow):
    def __init__(self, config, ytdlp, conn):
        super().__init__()
        self.config = config
        self.ytdlp = ytdlp
        self.conn = conn
        self.jobs = {}
        self.moves = {}
        self.output_buffers = {}
        self.format_cache = {}
        self.output_dialogs = {}
        self.filter_mode = "all"
        self.search_text = ""
        self._closing = False

        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(*self._window_size())

        self.model = DownloadTableModel(self)
        self.proxy = FilterProxyModel(self)
        self.proxy.setSourceModel(self.model)

        central = QWidget(self)
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(18, 14, 18, 10)
        root.setSpacing(10)

        self._build_header(root)
        self._build_actions(root)
        self._build_filters(root)
        self._build_table(root)
        self.active_panel = ActiveJobsPanel(self)
        self.active_panel.stopRequested.connect(self.stop_job)
        root.addWidget(self.active_panel)
        self._build_status_bar()

        self._bind_shortcuts()
        self._load_column_state()
        self.reload_entries()

    # ---------- construction ----------

    def _window_size(self):
        raw = str(self.config.get("window") or "1100x720")
        try:
            width, height = (int(part) for part in raw.lower().split("x", 1))
            return max(width, 860), max(height, 540)
        except ValueError:
            return 1100, 720

    def _build_header(self, root):
        header = QHBoxLayout()
        header.setSpacing(10)

        mark = QLabel("MD", self)
        mark.setFixedSize(38, 38)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        mark.setStyleSheet(
            f"background: {C.theme.tokens['accent_dim']}; "
            f"color: {C.theme.tokens['accent']}; "
            "border: 1px solid " + C.theme.tokens['accent'] + "; "
            f"border-radius: {C.RADIUS}px; font-weight: 700; font-size: 11pt;")
        header.addWidget(mark)

        identity = QVBoxLayout()
        identity.setSpacing(0)
        title = QLabel(APP_NAME, self)
        title.setProperty("title", True)
        identity.addWidget(title)
        subtitle = QLabel("Download queue", self)
        subtitle.setProperty("dim", True)
        identity.addWidget(subtitle)
        header.addLayout(identity)

        header.addStretch(1)
        self.search_edit = QLineEdit(self)
        self.search_edit.setProperty("search", True)
        self.search_edit.setPlaceholderText("Search downloads…")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.setFixedWidth(300)
        self.search_edit.textChanged.connect(self._on_search)
        header.addWidget(self.search_edit)
        self.theme_button = QPushButton("◐", self)
        self.theme_button.setObjectName("flat")
        self.theme_button.setFixedSize(34, 34)
        self.theme_button.setToolTip("Cycle theme (System / Light / Dark)")
        self.theme_button.clicked.connect(self._cycle_theme)
        header.addWidget(self.theme_button)
        settings_button = QPushButton("⚙", self)
        settings_button.setObjectName("flat")
        settings_button.setFixedSize(34, 34)
        settings_button.setToolTip("Settings")
        settings_button.clicked.connect(self.open_settings)
        header.addWidget(settings_button)
        root.addLayout(header)

    def _build_actions(self, root):
        bar = QHBoxLayout()
        bar.setSpacing(7)
        self.add_button = QPushButton("+  Add download", self)
        self.add_button.setObjectName("primary-button")
        self.add_button.clicked.connect(self.add_download)
        self.start_button = QPushButton("Start", self)
        self.start_button.clicked.connect(self.start_selected)
        self.pause_all_button = QPushButton("Pause all", self)
        self.pause_all_button.clicked.connect(self.pause_all)
        self.pause_all_button.setEnabled(False)
        self.retry_button = QPushButton("Retry failed", self)
        self.retry_button.clicked.connect(self.retry_failed)
        for button in (self.add_button, self.start_button,
                       self.pause_all_button, self.retry_button):
            bar.addWidget(button)
        bar.addStretch(1)
        root.addLayout(bar)

    def _build_filters(self, root):
        chips = QHBoxLayout()
        chips.setSpacing(2)
        self.chip_buttons = {}
        for key, label in FILTERS:
            button = QPushButton(label, self)
            button.setObjectName("chip")
            button.setCheckable(True)
            button.clicked.connect(lambda _checked, key=key: self._set_filter(key))
            chips.addWidget(button)
            self.chip_buttons[key] = button
        chips.addStretch(1)
        root.addLayout(chips)
        self._set_filter("all", force=True)

    def _build_table(self, root):
        container = QWidget(self)
        stack = QStackedLayout(container)
        stack.setContentsMargins(0, 0, 0, 0)
        self.table = QTableView(self)
        self.table.setModel(self.proxy)
        self.table.setShowGrid(False)
        self.table.setSelectionBehavior(QTableView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableView.SelectionMode.ExtendedSelection)
        self.table.setWordWrap(False)
        self.table.setSortingEnabled(True)
        self.table.setCornerButtonEnabled(False)
        self.table.verticalHeader().hide()
        self.table.verticalHeader().setDefaultSectionSize(C.ROW_HEIGHT)
        self.table.setHorizontalScrollMode(QTableView.ScrollMode.ScrollPerPixel)
        progress_column = COLUMN_IDS.index("progress")
        status_column = COLUMN_IDS.index("status")
        self.table.setItemDelegateForColumn(progress_column,
                                            ProgressDelegate(self.table))
        self.table.setItemDelegateForColumn(status_column,
                                            StatusDelegate(self.table))
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionsMovable(True)
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._header_menu)
        selection = self.table.selectionModel()
        selection.selectionChanged.connect(lambda *_: self._update_actions())
        self.table.doubleClicked.connect(self._on_double_click)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._context_menu)
        stack.addWidget(self.table)

        self.empty_state = EmptyState(container)
        self.empty_state.actionRequested.connect(self._clear_search)
        stack.addWidget(self.empty_state)
        self.stack = stack
        self.table_model_selection = selection
        root.addWidget(container, 1)

    def _build_status_bar(self):
        status = QStatusBar(self)
        self.setStatusBar(status)
        self.counts_label = QLabel("", self)
        self.counts_label.setProperty("dim", True)
        self.run_label = QLabel("", self)
        self.run_label.setProperty("dim", True)
        status.addWidget(self.counts_label)
        status.addPermanentWidget(self.run_label)

    def _bind_shortcuts(self):
        QShortcut(QKeySequence("Ctrl+N"), self, self.add_download)
        QShortcut(QKeySequence("Ctrl+F"), self, self._focus_search)
        QShortcut(QKeySequence("Return"), self, self.start_selected)
        QShortcut(QKeySequence("Delete"), self, self.remove_selected)
        QShortcut(QKeySequence("F5"), self, self.reload_entries)
        QShortcut(QKeySequence("Esc"), self, self._escape)

    # ---------- data ----------

    def reload_entries(self):
        self.model.set_entries(db.list_entries(self.conn))
        self._refresh_counts()
        self._update_actions()
        self._update_empty_state()

    def _selected_entries(self):
        selection = self.table.selectionModel()
        entries = []
        for proxy_index in selection.selectedRows():
            source_index = self.proxy.mapToSource(proxy_index)
            entry = self.model.entry_at(source_index.row())
            if entry:
                entries.append(entry)
        return entries

    # ---------- filters ----------

    def _set_filter(self, key, force=False):
        if key == self.filter_mode and not force:
            return
        self.filter_mode = key
        for name, button in self.chip_buttons.items():
            button.setChecked(name == key)
        self.proxy.filter_mode = key
        self._apply_filters()

    def _on_search(self, text):
        self.search_text = text.strip().lower()
        self._apply_filters()

    def _clear_search(self):
        self.search_edit.clear()

    def _focus_search(self):
        self.search_edit.setFocus()

    def _apply_filters(self):
        self.proxy.search_text = self.search_text
        self.proxy.invalidateFilter()
        self._refresh_counts()
        self._update_empty_state()

    def _escape(self):
        if QApplication.activeModalWidget():
            return
        if self.search_text:
            self._clear_search()

    def _refresh_counts(self):
        if not hasattr(self, "counts_label"):
            return
        counts = {"all": 0, "active": 0, "pending": 0, "paused": 0,
                  "completed": 0, "errors": 0}
        for entry in self.model.entries:
            counts["all"] += 1
            if entry.status in (PENDING, DOWNLOADING):
                counts["active"] += 1
            if entry.status == PENDING:
                counts["pending"] += 1
            elif entry.status == PAUSED:
                counts["paused"] += 1
            elif entry.status == DONE:
                counts["completed"] += 1
            elif entry.status == ERROR:
                counts["errors"] += 1
        for key, label in FILTERS:
            button = self.chip_buttons.get(key)
            if button:
                button.setText(f"{label} {counts[key]}")
        parts = []
        if counts["pending"]:
            parts.append(f"{counts['pending']} pending")
        if counts["completed"]:
            parts.append(f"{counts['completed']} completed")
        if counts["paused"]:
            parts.append(f"{counts['paused']} paused")
        if counts["errors"]:
            parts.append(f"{counts['errors']} error")
        self.counts_label.setText(
            " \xb7 ".join(parts) if counts["all"] else "no downloads")
        if not self.jobs and counts["all"] \
                and counts["completed"] == counts["all"] and counts["all"] > 0:
            self.run_label.setText("All downloads completed")

    def _update_empty_state(self):
        if not hasattr(self, "stack"):
            return
        total = self.model.rowCount()
        visible = self.proxy.rowCount()
        if total == 0:
            self.stack.setCurrentIndex(1)
            self.empty_state.set_message(
                "No downloads yet \u2014 press Ctrl+N or click + Add.")
        elif visible == 0:
            self.stack.setCurrentIndex(1)
            self.empty_state.set_message(
                f'No downloads match \u201c{self.search_text}\u201d.', "Clear search")
        else:
            self.stack.setCurrentIndex(0)

    # ---------- actions ----------

    def add_download(self):
        dialog = DownloadDialog(self, self.config, self.ytdlp,
                                format_cache=self.format_cache)
        if not dialog.exec():
            return
        result = dialog.result_data
        if result:
            self._commit_result(result)

    def _commit_result(self, result):
        if result.get("remember_default_directory") and \
                result["directory"] != self.config.get("default_directory"):
            self.config.set("default_directory", result["directory"])
        try:
            os.makedirs(result["directory"], exist_ok=True)
        except OSError as exc:
            ErrorDialog(self, "Cannot create folder", str(exc)).exec()
            return
        entry_id = db.add_entry(
            self.conn, result["url"], result["directory"], kind=result["kind"],
            title=result["title"], format_selector=result["format_selector"],
            format_label=result["format_label"],
            media_mode=result["media_mode"],
            output_template=result["output_template"],
            extra_ytdlp_args=result["extra_ytdlp_args"],
            extra_ffmpeg_args=result["extra_ffmpeg_args"])
        if entry_id is None:
            ConfirmDialog(self, "Already in the list",
                          "That URL is already in the download list.",
                          confirm_text="OK", cancel_text=None,
                          danger=False).exec()
            return
        self.reload_entries()
        self._start_jobs([db.get_entry(self.conn, entry_id)])

    def edit_selected(self):
        entries = self._selected_entries()
        if len(entries) != 1:
            self._flash("Select exactly one row to edit")
            return
        entry = entries[0]
        dialog = DownloadDialog(self, self.config, self.ytdlp, entry,
                                format_cache=self.format_cache)
        if not dialog.exec():
            return
        result = dialog.result_data
        if not result:
            return
        try:
            os.makedirs(result["directory"], exist_ok=True)
        except OSError as exc:
            ErrorDialog(self, "Cannot create folder", str(exc)).exec()
            return
        if result["url"] != entry.url:
            self.format_cache.pop(entry.url, None)
        db.update_entry(
            self.conn, entry.id, url=result["url"],
            directory=result["directory"], kind=result["kind"],
            title=result["title"], format_selector=result["format_selector"],
            format_label=result["format_label"],
            media_mode=result["media_mode"],
            output_template=result["output_template"],
            extra_ytdlp_args=result["extra_ytdlp_args"],
            extra_ffmpeg_args=result["extra_ffmpeg_args"])
        self.reload_entries()

    def change_format(self):
        entries = self._selected_entries()
        if len(entries) != 1:
            self._flash("Select exactly one row to change its format")
            return
        entry = entries[0]
        if entry.status not in (PENDING, PAUSED):
            self._flash("Format can only change on pending or paused rows")
            return
        dialog = DownloadDialog(self, self.config, self.ytdlp, entry,
                                format_cache=self.format_cache)
        if not dialog.exec():
            return
        result = dialog.result_data
        if not result:
            return
        db.update_entry(self.conn, entry.id,
                        format_selector=result["format_selector"],
                        format_label=result["format_label"],
                        media_mode=result["media_mode"])
        self.reload_entries()

    def start_selected(self):
        self._start_jobs(self._selected_entries())

    def retry_failed(self):
        rows = [e for e in self.model.entries if e.status == ERROR]
        if not rows:
            self._flash("No failed downloads to retry")
            return
        self._start_jobs(rows)

    def pause_all(self):
        for entry_id in list(self.jobs):
            self.stop_job(entry_id)

    def pause_selected(self):
        for entry in self._selected_entries():
            if entry.id in self.jobs:
                self.stop_job(entry.id)

    def stop_job(self, entry_id):
        job = self.jobs.get(entry_id)
        if job is not None:
            job["stop"] = True
            kill_tree(job["holder"].get("proc"))
            self.active_panel.mark_stopping(entry_id)

    def remove_selected(self):
        entries = self._selected_entries()
        if not entries:
            return
        if any(entry.id in self.jobs for entry in entries):
            self._flash("Pause the running download first")
            return
        label = (entries[0].display_title if len(entries) == 1
                 else f"{len(entries)} entries")
        message = (f"Remove \u201c{label}\u201d from the list?\n"
                   "Downloaded files stay on disk.\n"
                   "This entry's completed-media history is also cleared "
                   "so it can be downloaded again.")
        dialog = ConfirmDialog(self, "Remove", message)
        if not dialog.exec():
            return
        for entry in entries:
            db.purge_media_records(self.conn, entry.id)
            db.delete_entry(self.conn, entry.id)
            self.format_cache.pop(entry.url, None)
            self.output_buffers.pop(entry.id, None)
        self.reload_entries()
        self._flash("Removed from the download list")

    def open_destination(self):
        entries = self._selected_entries()
        if len(entries) != 1:
            self._flash("Select exactly one row to open its folder")
            return
        directory = entries[0].directory
        if not os.path.isdir(directory):
            ErrorDialog(self, "Folder not found",
                        f"The folder does not exist:\n{directory}").exec()
            return
        os.startfile(directory)

    def move_downloaded(self):
        entries = self._selected_entries()
        if len(entries) != 1:
            self._flash("Select exactly one row to move its files")
            return
        entry = entries[0]
        if entry.id in self.jobs:
            self._flash("Pause the running download first")
            return
        if entry.id in self.moves:
            self._flash("That row is already being moved")
            return
        subdir = self.config.get("completed_subdir")
        candidates = detect_output_items(entry.directory, entry.title, subdir)
        if not candidates:
            ErrorDialog(
                self, "Nothing to move",
                f"No files or folders were found under:\n{entry.directory}"
            ).exec()
            return
        if len(candidates) == 1:
            source = candidates[0]
        else:
            names = [item.name for item in candidates]
            name, accepted = QInputDialog.getItem(
                self, "Move downloaded files",
                "Choose what to move:", names, 0, False)
            if not accepted or not name:
                return
            source = next(item for item in candidates if item.name == name)

        default = (str(self.config.get("last_move_destination") or "")
                   or (r"D:\Completed" if os.path.isdir(r"D:\Completed")
                       else os.path.dirname(entry.directory.rstrip("\\/"))))
        destination = QFileDialog.getExistingDirectory(
            self, "Move to folder", default)
        if not destination:
            return
        destination = os.path.normpath(destination)
        source_path = os.path.normpath(str(source))
        if (destination == source_path
                or destination.lower().startswith(source_path.lower() + os.sep)):
            ErrorDialog(self, "Invalid destination",
                        "Pick a folder outside the one being moved.").exec()
            return
        target = os.path.join(destination, source.name)
        if os.path.exists(target):
            ErrorDialog(
                self, "Destination exists",
                f"{target}\nalready exists. Choose another folder.").exec()
            return
        dialog = ConfirmDialog(
            self, "Move downloaded files",
            f"Move\n{source_path}\n\nto\n{target}\n\nThe entry is then pointed "
            "at the new folder and keeps skipping what it already downloaded.")
        if not dialog.exec():
            return

        signals = MoveSignals(self)
        signals.done.connect(self._on_move_done)
        self.moves[entry.id] = signals
        self._flash(f"Moving \u201c{source.name}\u201d\u2026")

        def work():
            try:
                move_items([source], destination)
                signals.done.emit(entry.id, destination, "")
            except Exception as exc:  # noqa: BLE001 - reported to the user
                signals.done.emit(entry.id, "", f"{type(exc).__name__}: {exc}")

        threading.Thread(target=work, daemon=True).start()

    def _on_move_done(self, entry_id, destination, error):
        self.moves.pop(entry_id, None)
        if error:
            ErrorDialog(self, "Move failed", error).exec()
            self._flash("Move failed")
            return
        db.update_entry(self.conn, entry_id, directory=destination)
        self.config.set("last_move_destination", destination)
        self.reload_entries()
        self._flash(f"Moved to {destination}")

    def copy_url(self):
        entries = self._selected_entries()
        if not entries:
            return
        QApplication.clipboard().setText(
            "\n".join(entry.url for entry in entries))
        self._flash("URL copied to the clipboard")

    def copy_output_path(self):
        entries = self._selected_entries()
        if len(entries) != 1:
            self._flash("Select exactly one row")
            return
        QApplication.clipboard().setText(output_template_path(entries[0]))
        self._flash("Output path copied to the clipboard")

    def mark_status(self, status):
        entries = self._selected_entries()
        if not entries:
            return
        if any(entry.id in self.jobs for entry in entries):
            self._flash("Pause the running download first")
            return
        for entry in entries:
            db.set_status(self.conn, entry.id, status)
        self.reload_entries()

    def show_output(self):
        entries = self._selected_entries()
        if len(entries) != 1:
            self._flash("Select exactly one row to show its output")
            return
        entry = entries[0]
        lines = list(self.output_buffers.get(entry.id, ()))
        if not lines and entry.id not in self.jobs:
            ErrorDialog(self, "yt-dlp Output",
                        "No yt-dlp output is available for this session.").exec()
            return
        dialog = self.output_dialogs.get(entry.id)
        if dialog is None or not dialog.isVisible():
            dialog = JobOutputDialog(self, entry.id, entry.display_title,
                                     lines, font_mono=C.theme.mono)
            self.output_dialogs[entry.id] = dialog
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def show_effective_command(self):
        entries = self._selected_entries()
        if len(entries) != 1:
            self._flash("Select exactly one row")
            return
        entry = entries[0]
        cmd = build_cmd(self.config, self.ytdlp, entry)
        ErrorDialog(self, "Effective command", entry.display_title,
                    detail=" ".join(cmd),
                    font_mono=C.theme.mono).exec()

    def refresh_formats(self):
        entries = self._selected_entries()
        if len(entries) != 1:
            self._flash("Select exactly one row to refresh formats")
            return
        entry = entries[0]
        self.format_cache.pop(entry.url, None)
        dialog = DownloadDialog(self, self.config, self.ytdlp, entry,
                                format_cache=self.format_cache)
        if dialog.exec() and dialog.result_data:
            result = dialog.result_data
            db.update_entry(self.conn, entry.id,
                            format_selector=result["format_selector"],
                            format_label=result["format_label"],
                            media_mode=result["media_mode"])
            self.reload_entries()

    def open_settings(self):
        dialog = SettingsDialog(
            self, self.config, on_saved=self._settings_saved,
            on_theme_changed=self._apply_theme,
            on_table_reset=self.reset_table_layout)
        dialog.exec()

    def _settings_saved(self):
        self.reload_entries()

    def _apply_theme(self, mode):
        self.config.set("theme", mode)
        C.theme.apply(QApplication.instance(), mode)

    def _cycle_theme(self):
        order = ["system", "light", "dark"]
        current = str(self.config.get("theme") or "system")
        mode = order[(order.index(current) + 1) % len(order)]
        self._apply_theme(mode)
        self._flash(f"Theme: {mode}")

    def reset_table_layout(self):
        self.config.set("table_columns", {})
        self._load_column_state()

    # ---------- job engine ----------

    def _start_jobs(self, entries):
        started = 0
        for entry in entries:
            if entry is None or entry.id in self.jobs or entry.status == DONE:
                continue
            job = {"stop": False, "holder": {"proc": None}}
            self.jobs[entry.id] = job
            self.output_buffers[entry.id] = deque(maxlen=OUTPUT_BUFFER_LIMIT)
            db.increment_attempts(self.conn, entry.id)
            db.set_status(self.conn, entry.id, DOWNLOADING)
            fresh = db.get_entry(self.conn, entry.id)
            self.model.upsert_entry(fresh)
            self.active_panel.begin_job(entry.id, fresh.display_title)
            signals = JobSignals(self)
            signals.progress.connect(self._on_progress)
            signals.destination.connect(self._on_destination)
            signals.output.connect(self._on_output)
            signals.moved.connect(self._on_moved)
            signals.finished.connect(self._on_finished)
            thread = threading.Thread(target=self._job_main,
                                      args=(fresh, signals, job),
                                      daemon=True)
            job["thread"] = thread
            thread.start()
            started += 1
        if started:
            self._update_actions()

    def _job_main(self, entry, signals, job):
        destinations = []
        try:
            try:
                free = shutil.disk_usage(entry.directory).free
                if free < LOW_SPACE_BYTES:
                    signals.output.emit(
                        entry.id,
                        f"WARNING: only {free // (1024 * 1024)} MB free on "
                        "the destination drive \u2014 yt-dlp may fail")
            except OSError:
                pass
            if self.config.get("embed_thumbnail"):
                cleanup_empty_thumbnails(entry.directory)

            def match_filter(info):
                media_id = str(info.get("id") or "").strip()
                extractor = str(info.get("extractor_key")
                                or info.get("extractor") or "generic")
                if media_id and db.media_is_downloaded(
                        self.conn, entry.id, extractor, media_id):
                    return "Already recorded in Media Downloader"
                return None

            def on_event(kind, payload):
                if kind == "item":
                    signals.progress.emit(entry.id, {"item": payload[0],
                                                     "total": payload[1]})
                elif kind == "progress":
                    signals.progress.emit(entry.id, dict(payload))
                elif kind == "dest":
                    destinations.append(payload)
                    signals.destination.emit(entry.id, payload)
                    signals.output.emit(entry.id, payload)
                elif kind == "already":
                    path = path_from_line(payload)
                    if path:
                        destinations.append(path)
                    signals.output.emit(entry.id, payload)
                else:
                    signals.output.emit(entry.id, payload)

            returncode, last_error, ignorable_only = run_download(
                self.config, entry, on_event, job["holder"],
                downloaded_record=lambda entry_id, extractor, media_id:
                    db.mark_media_downloaded(
                        self.conn, entry_id, extractor, media_id),
                match_filter=match_filter)
        except Exception as exc:
            signals.output.emit(entry.id, str(exc))
            returncode, last_error, ignorable_only = 1, str(exc), False
        stopped = bool(job.get("stop"))
        if stopped:
            status, error = PAUSED, ""
        elif returncode in SUCCESS_RC or (returncode == 1 and ignorable_only):
            status, error = DONE, ""
            if self.config.get("move_completed"):
                try:
                    new_dir = move_completed(
                        entry.directory, destinations,
                        self.config.get("completed_subdir"))
                except Exception as exc:  # never fail a finished job on this
                    new_dir = None
                    signals.output.emit(
                        entry.id, f"WARNING: could not move to "
                                  f"{self.config.get('completed_subdir')}: {exc}")
                if new_dir is not None:
                    signals.moved.emit(entry.id, str(new_dir))
                    signals.output.emit(entry.id, f"Moved to {new_dir}")
        else:
            status = ERROR
            error = last_error or f"yt-dlp exited with code {returncode}"
            hint = failure_hint(error)
            if hint:
                job["failure_hint"] = hint
                signals.output.emit(entry.id, hint)
            signals.output.emit(entry.id, error)
        signals.finished.emit(entry.id, status, error)

    def _on_progress(self, entry_id, state):
        self.model.apply_telemetry(entry_id, state)
        self.active_panel.update_job(entry_id, state)

    def _on_destination(self, entry_id, path):
        buffer = self.output_buffers.get(entry_id)
        if buffer is not None:
            buffer.append(path)

    def _on_output(self, entry_id, text):
        buffer = self.output_buffers.get(entry_id)
        if buffer is not None:
            buffer.append(text)
        dialog = self.output_dialogs.get(entry_id)
        if dialog is not None and dialog.isVisible():
            dialog.append_line(text)

    def _on_moved(self, entry_id, directory):
        db.update_entry(self.conn, entry_id, directory=directory)

    def _on_finished(self, entry_id, status, error):
        if self._closing:
            return
        job = self.jobs.get(entry_id) or {}
        db.set_status(self.conn, entry_id, status,
                      error if status == ERROR else None)
        self.jobs.pop(entry_id, None)
        self.model.clear_telemetry(entry_id)
        self.active_panel.finish_job(entry_id)
        self.reload_entries()
        if status == ERROR:
            self._flash(job.get("failure_hint")
                        or "A download failed \u2014 click its row for details")

    # ---------- menus / UI state ----------

    def _context_menu(self, position):
        index = self.table.indexAt(position)
        if not index.isValid():
            return
        if not self.table.selectionModel().isSelected(index):
            self.table.selectRow(index.row())
        self._popup_menu().popup(self.table.viewport().mapToGlobal(position))

    def _popup_menu(self):
        menu = QMenu(self)
        menu.addAction("Start / Resume", self.start_selected)
        menu.addAction("Pause", self.pause_selected)
        menu.addSeparator()
        menu.addAction("Edit download\u2026", self.edit_selected)
        menu.addAction("Change format\u2026", self.change_format)
        menu.addAction("Refresh formats", self.refresh_formats)
        menu.addSeparator()
        menu.addAction("Open destination", self.open_destination)
        menu.addAction("Move downloaded files\u2026", self.move_downloaded)
        menu.addAction("Copy URL", self.copy_url)
        menu.addAction("Copy output path", self.copy_output_path)
        menu.addSeparator()
        menu.addAction("Show yt-dlp output\u2026", self.show_output)
        menu.addAction("Show effective command\u2026", self.show_effective_command)
        menu.addSeparator()
        menu.addAction("Mark pending", lambda: self.mark_status(PENDING))
        menu.addAction("Mark completed", lambda: self.mark_status(DONE))
        menu.addSeparator()
        menu.addAction("Remove", self.remove_selected)
        return menu

    def _header_menu(self, position):
        header = self.table.horizontalHeader()
        saved = self.config.get("table_columns") or {}
        menu = QMenu(self)
        for logical, column_id in enumerate(COLUMN_IDS):
            title = self.model.headerData(
                logical, Qt.Orientation.Horizontal)
            action = QAction(title, self)
            action.setCheckable(True)
            action.setChecked(bool(saved.get(column_id, {}).get("visible", True)))
            action.toggled.connect(
                lambda checked, cid=column_id: self._set_column_visible(cid, checked))
            menu.addAction(action)
        menu.exec(header.mapToGlobal(position))

    def _set_column_visible(self, column_id, visible):
        self.table.setColumnHidden(COLUMN_IDS.index(column_id), not visible)
        self._save_column_state()

    def _on_double_click(self, proxy_index):
        source_index = self.proxy.mapToSource(proxy_index)
        column_id = COLUMN_IDS[source_index.column()]
        if column_id == COL_FORMAT:
            entry = self.model.entry_at(source_index.row())
            if entry and entry.status in (PENDING, PAUSED):
                self.change_format()
                return
        self.open_destination()

    def _update_actions(self):
        has_selection = bool(self._selected_entries())
        any_error = any(e.status == ERROR for e in self.model.entries)
        self.start_button.setEnabled(has_selection)
        self.retry_button.setEnabled(any_error)
        self.pause_all_button.setEnabled(bool(self.jobs))

    def _flash(self, message):
        self.counts_label.setText(message)

    # ---------- persistence ----------

    def _load_column_state(self):
        saved = self.config.get("table_columns") or {}
        header = self.table.horizontalHeader()
        for logical, column_id in enumerate(COLUMN_IDS):
            state = saved.get(column_id, {})
            width = int(state.get("width", COLUMN_DEFAULT_WIDTHS[column_id]))
            self.table.setColumnWidth(logical, width)
            self.table.setColumnHidden(logical,
                                       not state.get("visible", True))
        order = saved.get("__order__")
        if isinstance(order, list):
            for visual_position, column_id in enumerate(order):
                if column_id in COLUMN_IDS:
                    logical = COLUMN_IDS.index(column_id)
                    if header.visualIndex(logical) != visual_position:
                        header.moveSection(header.visualIndex(logical),
                                           visual_position)
        self._update_empty_state()

    def _save_column_state(self):
        header = self.table.horizontalHeader()
        state = {"__order__": []}
        for visual in range(len(COLUMN_IDS)):
            logical = header.logicalIndex(visual)
            column_id = COLUMN_IDS[logical]
            state["__order__"].append(column_id)
            state[column_id] = {
                "width": self.table.columnWidth(logical),
                "visible": not self.table.isColumnHidden(logical),
            }
        self.config.set("table_columns", state, save=False)
        self.config.save()

    def closeEvent(self, event):
        self._closing = True
        for job in self.jobs.values():
            job["stop"] = True
        for job in self.jobs.values():
            kill_tree(job["holder"].get("proc"))
        self.config.set("window", f"{self.width()}x{self.height()}")
        self._save_column_state()
        super().closeEvent(event)
