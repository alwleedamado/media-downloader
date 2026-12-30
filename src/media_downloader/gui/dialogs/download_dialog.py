"""Add/Edit download dialog with Varia-style format resolution."""

import os
import threading
import traceback
from pathlib import Path

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from ...core.channels import (
    CHANNEL_LABEL,
    channel_selector,
    is_channel_url,
    normalize_channel_url,
)
from ...core.downloader import (
    TEMPLATE_LISTING,
    TEMPLATE_VIDEO,
    build_cmd,
    preview_output,
    tokenize_args,
)
from ...core.models import Entry
from .. import theme as C
from ..widgets.command_preview import CommandPreview
from ..widgets.format_combo import FormatComboBox


class _ResolveSignals(QObject):
    resolved = Signal(str, object)
    failed = Signal(str, str, str)
    meta = Signal(str, str, object)


def _now_stamp():
    from datetime import datetime

    return datetime.now().isoformat(timespec="seconds")


class DownloadDialog(QDialog):
    def __init__(self, parent, config, ytdlp, entry=None, *,
                 format_cache=None, conn=None):
        super().__init__(parent)
        self.setWindowTitle("Edit download\u2026" if entry else "Add Download")
        self.setModal(True)
        self.setMinimumWidth(640)
        self.config = config
        self.ytdlp = ytdlp
        self.entry = entry
        self.format_cache = format_cache if format_cache is not None else {}
        self.result_data = None
        self._resolution = None
        self._resolved_url = None
        self._resolve_token = 0
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(700)
        self._debounce.timeout.connect(self._resolve_url)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(10)

        layout.addWidget(QLabel("URL", self))
        self.url_edit = QLineEdit(self)
        self.url_edit.setPlaceholderText("https://youtube.com/watch?v=\u2026")
        if entry:
            self.url_edit.setText(entry.url)
        else:
            self.url_edit.setText(self._clipboard_url())
        self.url_edit.textEdited.connect(lambda _t: self._schedule_resolve())
        self.url_edit.textChanged.connect(lambda _t: self._schedule_resolve())
        self.url_edit.textChanged.connect(lambda _t: self._sync_default_template())
        layout.addWidget(self.url_edit)

        self.preview_label = QLabel(
            entry.display_title if entry else "Metadata appears after the URL is resolved.",
            self)
        self.preview_label.setProperty("dim", True)
        self.preview_label.setWordWrap(True)
        layout.addWidget(self.preview_label)

        layout.addWidget(QLabel("Save to", self))
        dir_row = QHBoxLayout()
        self.dir_edit = QLineEdit(
            entry.directory if entry else str(config.get("default_directory") or ""),
            self)
        browse = QPushButton("Browse\u2026", self)
        browse.clicked.connect(self._browse)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(browse)
        layout.addLayout(dir_row)

        self.remember_dir = QCheckBox("Remember as default location", self)
        self.remember_dir.setChecked(entry is None)
        layout.addWidget(self.remember_dir)

        format_header = QHBoxLayout()
        format_header.setSpacing(8)
        format_header.addWidget(QLabel("Format", self))
        self.retry_button = QPushButton("Retry", self)
        self.retry_button.hide()
        self.retry_button.clicked.connect(self._force_resolve)
        format_header.addStretch(1)
        format_header.addWidget(self.retry_button)
        layout.addLayout(format_header)
        self.format_combo = FormatComboBox(self)
        if entry and (entry.format_selector or entry.format_label):
            self.format_combo.set_saved_selection(
                entry.format_label, entry.format_selector)
        layout.addWidget(self.format_combo)
        self.format_combo.currentIndexChanged.connect(self._refresh_command)

        layout.addWidget(QLabel("Output template", self))
        template_row = QHBoxLayout()
        self.template_edit = QLineEdit(self._current_template(), self)
        restore = QToolButton(self)
        restore.setText("Default")
        restore.clicked.connect(self._restore_template)
        template_row.addWidget(self.template_edit, 1)
        template_row.addWidget(restore)
        layout.addLayout(template_row)
        self.template_preview = QLabel("Preview: \u2014", self)
        self.template_preview.setProperty("mono", True)
        self.template_preview.setProperty("dim", True)
        layout.addWidget(self.template_preview)

        self.advanced_toggle = QToolButton(self)
        self.advanced_toggle.setText("Advanced options")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setToolButtonStyle(
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.advanced_toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.advanced_toggle.toggled.connect(self._toggle_advanced)
        layout.addWidget(self.advanced_toggle)

        self.advanced_box = QWidget(self)
        advanced = QVBoxLayout(self.advanced_box)
        advanced.setContentsMargins(0, 0, 0, 0)
        advanced.setSpacing(8)
        advanced.addWidget(QLabel("Extra yt-dlp arguments (one per line)", self))
        self.ytdlp_args_edit = QPlainTextEdit(self)
        self.ytdlp_args_edit.setFixedHeight(52)
        advanced.addWidget(self.ytdlp_args_edit)
        advanced.addWidget(QLabel("Extra ffmpeg arguments (one per line)", self))
        self.ffmpeg_args_edit = QPlainTextEdit(self)
        self.ffmpeg_args_edit.setFixedHeight(52)
        advanced.addWidget(self.ffmpeg_args_edit)
        self.override_globals = QCheckBox(
            "Override global advanced arguments instead of appending (preview)", self)
        advanced.addWidget(self.override_globals)
        advanced.addWidget(QLabel("Effective command", self))
        self.command_preview = CommandPreview(self)
        advanced.addWidget(self.command_preview)
        self.advanced_box.setVisible(False)
        layout.addWidget(self.advanced_box)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        self.error_label = QLabel("", self)
        self.error_label.setProperty("danger", True)
        buttons.addWidget(self.error_label)
        cancel = QPushButton("Cancel", self)
        cancel.clicked.connect(self.reject)
        confirm_text = "Save" if entry else "Download"
        confirm = QPushButton(confirm_text, self)
        confirm.setObjectName("primary-button")
        confirm.setDefault(True)
        confirm.clicked.connect(self._confirm)
        buttons.addWidget(cancel)
        buttons.addWidget(confirm)
        layout.addLayout(buttons)

        self.template_edit.textEdited.connect(lambda _t: self._refresh_preview())
        self.url_edit.textChanged.connect(lambda _t: self._refresh_preview())
        self.ytdlp_args_edit.textChanged.connect(self._refresh_command)
        self.ffmpeg_args_edit.textChanged.connect(self._refresh_command)
        self.override_globals.toggled.connect(self._refresh_command)

        if entry:
            self.ytdlp_args_edit.setPlainText(
                "\n".join(entry.extra_ytdlp_args or []))
            self.ffmpeg_args_edit.setPlainText(
                "\n".join(entry.extra_ffmpeg_args or []))

        self._refresh_preview()
        self._refresh_command()
        self._schedule_resolve(0)

    # ----- helpers -----

    def _clipboard_url(self):
        try:
            text = QApplication_clipboard()
        except Exception:
            return ""
        return text if text.startswith("http") else ""

    def _current_template(self):
        if self.entry and self.entry.output_template:
            return self.entry.output_template
        return TEMPLATE_VIDEO if self._guess_kind() == "video" \
            else TEMPLATE_LISTING

    def _guess_kind(self):
        url = self._normalized_url()
        if is_channel_url(url):
            return "channel"
        if self.entry and url == self.entry.url:
            return self.entry.kind
        if "watch?v=" in url and "list=" not in url:
            return "video"
        if "list=" in url:
            return "playlist"
        if self._resolution is not None and self._resolution.kind == "playlist":
            return "playlist"
        return "video"

    def _resolved_title(self):
        if self._resolution is not None:
            return self._resolution.title
        if self.entry:
            return self.entry.display_title
        return ""

    def _browse(self):
        path = QFileDialog.getExistingDirectory(
            self, "Target directory", self.dir_edit.text() or "")
        if path:
            self.dir_edit.setText(path)

    def _restore_template(self):
        self.template_edit.setText(self._current_template())

    def _toggle_advanced(self, checked):
        self.advanced_box.setVisible(checked)
        self.advanced_toggle.setArrowType(
            Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow)
        self.adjustSize()

    # ----- resolution -----

    def _schedule_resolve(self, _delay=700):
        self._debounce.start()

    def _force_resolve(self):
        self._debounce.stop()
        self._resolve_url()

    def _resolve_url(self):
        url = self._normalized_url()
        if not url.startswith("http"):
            return
        if url == self._resolved_url and self._resolution is not None:
            return
        cached = self.format_cache.get(url)
        if cached is not None:
            self._apply_resolution(url, cached)
            return
        token = self._reserve_token(url)
        kind = self._guess_kind()
        signals = _ResolveSignals()
        signals.meta.connect(self._on_meta)
        signals.resolved.connect(self._on_resolved)
        signals.failed.connect(self._on_failed)

        def work():
            from ...core.models import FormatResolution
            from ...core.ytdlp import fetch_format_json, fetch_meta, YtdlpError

            title, meta_kind = fetch_meta(self.config, self.ytdlp, url)
            signals.meta.emit(title, meta_kind, url)
            if is_channel_url(url):
                signals.resolved.emit(url, FormatResolution(
                    title=title, kind="channel", formats=[]))
                return
            try:
                raw = fetch_format_json(self.config, self.ytdlp, url)
            except YtdlpError as exc:
                signals.failed.emit(url, str(exc),
                                    getattr(exc, "details", "") or "")
                return
            except Exception as exc:
                signals.failed.emit(url, f"{type(exc).__name__}: {exc}",
                                    traceback.format_exc())
                return
            from ...core.formats import resolve_formats

            try:
                resolution = resolve_formats(raw, meta_kind)
            except Exception as exc:
                signals.failed.emit(url, str(exc), "")
                return
            signals.resolved.emit(url, resolution)

        thread = threading.Thread(target=work, daemon=True)
        self._begin_waiting(token, url, kind)
        thread.start()

    def _reserve_token(self, url):
        self._resolve_token += 1
        token = self._resolve_token
        self._pending_url = url
        self._token = token
        return token

    def _begin_waiting(self, token, url, kind):
        self._token = token
        self.format_combo.begin_resolving()
        self.preview_label.setText("Resolving available formats\u2026")

    def _current_token(self):
        return getattr(self, "_token", 0)

    def _on_meta(self, title, kind, url):
        if url != self._normalized_url():
            return
        kind_label = self._kind_label("channel" if is_channel_url(url) else kind)
        self.preview_label.setText(f"\u2713 {title} \xb7 {kind_label}")

    def _on_resolved(self, url, resolution):
        if url != self._normalized_url():
            return
        self.format_cache[url] = resolution
        self._apply_resolution(url, resolution)

    def _apply_resolution(self, url, resolution):
        if self._current_token() and url != getattr(self, "_pending_url", url):
            return
        self._resolution = resolution
        self._resolved_url = url
        kind_label = self._kind_label(resolution.kind)
        duration = resolution.duration
        duration_text = ""
        if duration:
            minutes, seconds = divmod(int(duration), 60)
            hours, minutes = divmod(minutes, 60)
            duration_text = " \xb7 " + (f"{hours}:{minutes:02d}:{seconds:02d}"
                                     if hours else f"{minutes}:{seconds:02d}")
        self.preview_label.setText(
            f"\u2713 {resolution.title or url}{duration_text} \xb7 {kind_label}")
        if resolution.kind == "channel":
            self.format_combo.set_channel_default(channel_selector())
        else:
            self.format_combo.set_resolution(resolution)
        self.retry_button.hide()
        self._sync_default_template()
        self._refresh_preview()
        self._refresh_command()

    def _on_failed(self, url, message, details=""):
        if url != self._normalized_url():
            return
        self._resolution = None
        from ...core.ytdlp import failure_hint

        hint = failure_hint(message + details)
        self.format_combo.set_failed(message)
        self.retry_button.show()
        suffix = f" {hint}" if hint else ""
        self.preview_label.setText(
            f"Format resolution failed: {message}{suffix} "
            "Automatic / Best available remains usable.")
        self._log_failure(url, message + (f"\n{hint}" if hint else ""), details)

    def _log_failure(self, url, message, details=""):
        try:
            from ...constants import APP_ROOT

            log_dir = APP_ROOT / "logs"
            log_dir.mkdir(exist_ok=True)
            with open(log_dir / "format-resolution.log", "a",
                      encoding="utf-8") as handle:
                handle.write(f"{_now_stamp()} FAILED {url}\n{message}\n")
                if details:
                    handle.write(details + "\n")
                handle.write("\n")
        except OSError:
            pass

    # ----- preview / command -----

    def _refresh_preview(self, *_):
        template = self.template_edit.text().strip() or self._current_template()
        self.template_preview.setText(
            "Preview: " + preview_output(
                template, self._resolved_title(), self._guess_kind()))

    def _normalized_url(self):
        return normalize_channel_url(self.url_edit.text().strip())

    @staticmethod
    def _kind_label(kind):
        return kind if kind in ("channel", "playlist") else "video"

    def _format_selection(self, kind):
        """(selector, media_mode, format_label) for the current dialog state.

        Channels ignore the picker: every item gets the same property-based
        selector instead of a raw first-item format id.
        """
        if kind == "channel":
            return channel_selector(), "video_audio", CHANNEL_LABEL
        fmt = self.format_combo.current_format()
        selector = fmt.selector if fmt else None
        if fmt is not None and kind == "playlist":
            from ...core.formats import playlist_selector_for

            selector = playlist_selector_for(fmt)
        if fmt is not None:
            return selector, fmt.group, fmt.label
        base = self.entry
        media_mode = ("audio_only" if base and base.audio_only
                      else (base.media_mode if base else "video_audio"))
        return selector, media_mode, None

    def _sync_default_template(self):
        """Upgrade an untouched default template once the kind is resolved."""
        current = self.template_edit.text().strip()
        if current and current not in (TEMPLATE_VIDEO, TEMPLATE_LISTING):
            return
        default = self._current_template()
        if current != default:
            self.template_edit.setText(default)

    def _refresh_command(self, *_args):
        entry = self._preview_entry()
        if entry is None:
            self.command_preview.set_command([])
            return
        cmd = build_cmd(self.config, self.ytdlp, entry)
        if self.override_globals.isChecked():
            cmd = _without_global_args(cmd, self.config)
        self.command_preview.set_command(cmd)

    def _preview_entry(self):
        url = self._normalized_url()
        if not url:
            return None
        base = self.entry
        template = self.template_edit.text().strip() or None
        kind = base.kind if base else self._guess_kind()
        selector, media_mode, format_label = self._format_selection(kind)
        return Entry(
            id=base.id if base else 0,
            url=url,
            directory=self.dir_edit.text().strip() or (base.directory if base else ""),
            title=self._resolved_title() or (base.title if base else None),
            status="pending",
            added_at=base.added_at if base else "",
            finished_at=None,
            kind=kind,
            quality=base.quality if base else None,
            audio_only=base.audio_only if base else 0,
            format_selector=selector,
            format_label=format_label,
            media_mode=media_mode,
            output_template=template,
            extra_ytdlp_args=tokenize_args(self.ytdlp_args_edit.toPlainText()),
            extra_ffmpeg_args=tokenize_args(self.ffmpeg_args_edit.toPlainText()),
        )

    # ----- commit -----

    def _confirm(self):
        url = self._normalized_url()
        directory = self.dir_edit.text().strip()
        if not url.startswith("http"):
            self.error_label.setText("Enter a valid URL (must start with http).")
            return
        if not directory:
            self.error_label.setText("Choose a target directory.")
            return
        directory = str(Path(os.path.expandvars(directory)).expanduser())
        template = self.template_edit.text().strip()
        base = self.entry
        kind = base.kind if base else self._guess_kind()
        selector, media_mode, format_label = self._format_selection(kind)
        self.result_data = {
            "url": url,
            "directory": directory,
            "kind": kind,
            "title": self._resolved_title() or (base.title if base else None),
            "format_selector": selector,
            "format_label": format_label,
            "media_mode": media_mode,
            "output_template": template or None,
            "extra_ytdlp_args": tokenize_args(self.ytdlp_args_edit.toPlainText()),
            "extra_ffmpeg_args": tokenize_args(self.ffmpeg_args_edit.toPlainText()),
            "remember_default_directory": self.remember_dir.isChecked(),
        }
        self.accept()


def QApplication_clipboard():
    from PySide6.QtWidgets import QApplication

    return QApplication.clipboard().text()


def _without_global_args(cmd, config):
    """Strip global yt-dlp args from a built command (preview-only toggle)."""
    global_args = list(config.get("extra_ytdlp_args") or [])
    if not global_args:
        return cmd
    result = list(cmd)
    for arg in global_args:
        while arg in result:
            index = result.index(arg)
            del result[index]
    return result
