"""Settings dialog: General / Downloads / Appearance / Advanced."""

import os
import shutil
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from ...constants import APP_ROOT, AUDIO_FORMATS
from ...config import THEMES
from .error_dialog import ErrorDialog


class SettingsDialog(QDialog):
    def __init__(self, parent, config, on_saved=None, on_theme_changed=None,
                 on_table_reset=None):
        super().__init__(parent)
        self.setWindowTitle("Settings")
        self.setModal(True)
        self.setMinimumSize(680, 460)
        self.config = config
        self.on_saved = on_saved
        self.on_theme_changed = on_theme_changed
        self.on_table_reset = on_table_reset

        outer = QHBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        outer.setSpacing(10)

        self.nav = QListWidget(self)
        self.nav.setFixedWidth(140)
        for page_title in ("General", "Downloads", "Appearance", "Advanced"):
            QListWidgetItem(page_title, self.nav)

        self.pages = QStackedWidget(self)
        self._build_general()
        self._build_downloads()
        self._build_appearance()
        self._build_advanced()

        buttons = QWidget(self)
        buttons_layout = QHBoxLayout(buttons)
        buttons_layout.setContentsMargins(0, 0, 0, 0)
        buttons_layout.addStretch(1)
        cancel = QPushButton("Cancel", self)
        cancel.clicked.connect(self.reject)
        save = QPushButton("Save", self)
        save.setObjectName("primary-button")
        save.setDefault(True)
        save.clicked.connect(self._save)
        buttons_layout.addWidget(cancel)
        buttons_layout.addWidget(save)

        right = QVBoxLayout()
        right.setSpacing(10)
        right.addWidget(self.pages, 1)
        right.addWidget(buttons)
        outer.addWidget(self.nav)
        outer.addLayout(right, 1)

        self.nav.currentRowChanged.connect(self.pages.setCurrentIndex)
        self.nav.setCurrentRow(0)

    # ----- page builders -----

    def _page(self):
        page = QWidget(self)
        layout = QVBoxLayout(page)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(10)
        return page, layout

    def _row(self, layout, label):
        row = QHBoxLayout()
        row.setSpacing(8)
        label_widget = QLabel(label, self)
        label_widget.setMinimumWidth(170)
        row.addWidget(label_widget)
        layout.addLayout(row)
        return row

    def _build_general(self):
        page, layout = self._page()
        row = self._row(layout, "Default location")
        self.default_dir = QLineEdit(str(self.config.get("default_directory") or ""), self)
        browse = QPushButton("Browse\u2026", self)
        browse.clicked.connect(self._browse_default_dir)
        row.addWidget(self.default_dir, 1)
        row.addWidget(browse)
        row = self._row(layout, "Max parallel downloads")
        self.max_concurrent = QSpinBox(self)
        self.max_concurrent.setRange(1, 8)
        self.max_concurrent.setValue(int(self.config.get("max_concurrent_downloads") or 3))
        row.addWidget(self.max_concurrent)
        layout.addStretch(1)
        self.pages.addWidget(page)

    def _build_downloads(self):
        page, layout = self._page()
        self.write_subs = QCheckBox("Download English subtitles (convert to srt)", self)
        self.write_subs.setChecked(bool(self.config.get("write_subs")))
        layout.addWidget(self.write_subs)
        row = self._row(layout, "Subtitle languages")
        self.sub_langs = QLineEdit(str(self.config.get("sub_langs") or "en.*,en-orig"), self)
        row.addWidget(self.sub_langs, 1)
        self.embed_metadata = QCheckBox("Embed metadata into files", self)
        self.embed_metadata.setChecked(bool(self.config.get("embed_metadata")))
        layout.addWidget(self.embed_metadata)
        self.embed_thumbnail = QCheckBox("Embed thumbnails", self)
        self.embed_thumbnail.setChecked(bool(self.config.get("embed_thumbnail")))
        layout.addWidget(self.embed_thumbnail)
        self.move_completed = QCheckBox(
            "Move finished downloads into a subfolder", self)
        self.move_completed.setChecked(bool(self.config.get("move_completed")))
        layout.addWidget(self.move_completed)
        row = self._row(layout, "Completed folder name")
        self.completed_subdir = QLineEdit(
            str(self.config.get("completed_subdir") or "Completed"), self)
        self.completed_subdir.setMaximumWidth(200)
        row.addWidget(self.completed_subdir)
        row.addStretch(1)
        row = self._row(layout, "Speed limit")
        self.limit_rate = QLineEdit(str(self.config.get("limit_rate") or ""), self)
        self.limit_rate.setPlaceholderText("e.g. 5M \xb7 empty = off")
        self.limit_rate.setMaximumWidth(160)
        row.addWidget(self.limit_rate)
        row.addStretch(1)
        row = self._row(layout, "Fragments per file")
        self.fragments = QSpinBox(self)
        self.fragments.setRange(1, 16)
        self.fragments.setValue(int(self.config.get("concurrent_fragments") or 4))
        row.addWidget(self.fragments)
        row.addStretch(1)
        row = self._row(layout, "Cookies file")
        self.cookies_file = QLineEdit(
            self._display_cookies_path(self.config.get("cookies_file")), self)
        import_button = QPushButton("Import\u2026", self)
        import_button.setToolTip(
            "Copy the selected cookie file into the app folder and use it")
        import_button.clicked.connect(self._import_cookies)
        row.addWidget(self.cookies_file, 1)
        row.addWidget(import_button)
        hint = QLabel("imported copies are stored in the app folder", self)
        hint.setProperty("dim", True)
        layout.addWidget(hint)
        row = self._row(layout, "Cookies from browser")
        self.cookies_browser = QLineEdit(
            str(self.config.get("cookies_from_browser") or ""), self)
        self.cookies_browser.setPlaceholderText("e.g. chrome \xb7 empty = off")
        self.cookies_browser.setMaximumWidth(200)
        row.addWidget(self.cookies_browser)
        row.addStretch(1)
        layout.addStretch(1)
        self.pages.addWidget(page)

    def _build_appearance(self):
        page, layout = self._page()
        row = self._row(layout, "Theme")
        self.theme_combo = QComboBox(self)
        labels = {"system": "System", "light": "Light", "dark": "Dark"}
        for theme_name in THEMES:
            self.theme_combo.addItem(labels[theme_name], theme_name)
        current = str(self.config.get("theme") or "system")
        index = list(THEMES).index(current) if current in THEMES else 0
        self.theme_combo.setCurrentIndex(index)
        self.theme_combo.currentIndexChanged.connect(self._theme_preview)
        row.addWidget(self.theme_combo)
        row.addStretch(1)
        row = self._row(layout, "Table layout")
        reset = QPushButton("Reset columns to defaults", self)
        reset.clicked.connect(self._reset_table)
        row.addWidget(reset)
        row.addStretch(1)
        layout.addStretch(1)
        self.pages.addWidget(page)

    def _build_advanced(self):
        page, layout = self._page()
        layout.addWidget(QLabel("Global extra yt-dlp arguments", self))
        self.extra_ytdlp = QPlainTextEdit(self)
        self.extra_ytdlp.setFixedHeight(56)
        self.extra_ytdlp.setPlaceholderText("one argument per line, e.g.\n--sleep-requests 1")
        self.extra_ytdlp.setPlainText(
            "\n".join(self.config.get("extra_ytdlp_args") or []))
        layout.addWidget(self.extra_ytdlp)

        layout.addWidget(QLabel("Global extra ffmpeg arguments", self))
        self.extra_ffmpeg = QPlainTextEdit(self)
        self.extra_ffmpeg.setFixedHeight(56)
        self.extra_ffmpeg.setPlaceholderText("one argument per line, e.g.\n-movflags +faststart")
        self.extra_ffmpeg.setPlainText(
            "\n".join(self.config.get("extra_ffmpeg_args") or []))
        layout.addWidget(self.extra_ffmpeg)
        layout.addStretch(1)
        self.pages.addWidget(page)

    # ----- helpers -----

    def _browse_default_dir(self):
        path = QFileDialog.getExistingDirectory(
            self, "Default location", self.default_dir.text() or "")
        if path:
            self.default_dir.setText(path)

    def _import_cookies(self):
        path, _filter = QFileDialog.getOpenFileName(
            self, "Select cookie file", "",
            "Cookie files (*.txt);;All files (*.*)")
        if not path:
            return
        destination = APP_ROOT / "cookies.txt"
        try:
            shutil.copyfile(path, destination)
        except OSError as exc:
            ErrorDialog(self, "Import failed",
                        f"The cookie file could not be copied:\n{exc}").exec()
            return
        self.cookies_file.setText(str(destination))

    @staticmethod
    def _display_cookies_path(raw):
        raw = str(raw or "").strip()
        if not raw:
            return ""
        path = Path(os.path.expandvars(raw)).expanduser()
        if not path.is_absolute():
            path = APP_ROOT / path
        return str(path)

    @staticmethod
    def _store_cookies_path(value):
        value = str(value or "").strip()
        if not value:
            return ""
        path = Path(os.path.expandvars(value)).expanduser()
        if path == APP_ROOT / "cookies.txt":
            return "cookies.txt"
        return str(path)

    def _browse_file(self, line_edit):
        path, _filter = QFileDialog.getOpenFileName(
            self, "Select file", line_edit.text() or "")
        if path:
            line_edit.setText(path)

    def _theme_preview(self, _index):
        mode = self.theme_combo.currentData()
        if self.on_theme_changed:
            self.on_theme_changed(mode)

    def _reset_table(self):
        if self.on_table_reset:
            self.on_table_reset()

    def _args_from_editor(self, editor):
        lines = [line.strip() for line in editor.toPlainText().splitlines()]
        tokens = []
        for line in lines:
            if line:
                tokens.extend(line.split())
        return tokens

    def _save(self):
        updates = {
            "default_directory": self.default_dir.text().strip(),
            "max_concurrent_downloads": int(self.max_concurrent.value()),
            "write_subs": self.write_subs.isChecked(),
            "sub_langs": self.sub_langs.text().strip() or "en.*,en-orig",
            "embed_metadata": self.embed_metadata.isChecked(),
            "embed_thumbnail": self.embed_thumbnail.isChecked(),
            "move_completed": self.move_completed.isChecked(),
            "completed_subdir": self.completed_subdir.text().strip() or "Completed",
            "limit_rate": self.limit_rate.text().strip(),
            "concurrent_fragments": int(self.fragments.value()),
            "cookies_file": self._store_cookies_path(self.cookies_file.text()),
            "cookies_from_browser": self.cookies_browser.text().strip(),
            "theme": self.theme_combo.currentData() or "system",
            "extra_ffmpeg_args": self._args_from_editor(self.extra_ffmpeg),
        }
        for key, value in updates.items():
            self.config.set(key, value, save=False)
        self.config.save()
        if self.on_saved:
            self.on_saved()
        self.accept()
