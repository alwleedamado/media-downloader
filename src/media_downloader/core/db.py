"""SQLite persistence: additive migrations and main-thread CRUD."""

import json
import sqlite3
from datetime import datetime

from ..constants import (
    ALL_STATUSES,
    DB_PATH,
    DONE,
    DOWNLOADING,
    ERROR,
    PAUSED,
)
from .models import Entry, _decode_args, _encode_args

SCHEMA = """
CREATE TABLE IF NOT EXISTS downloads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    url         TEXT NOT NULL UNIQUE,
    directory   TEXT NOT NULL,
    title       TEXT,
    status      TEXT NOT NULL DEFAULT 'pending',
    added_at    TEXT NOT NULL,
    finished_at TEXT
);
"""

MIGRATIONS = {
    "kind": "ALTER TABLE downloads ADD COLUMN kind TEXT NOT NULL DEFAULT 'playlist'",
    "quality": "ALTER TABLE downloads ADD COLUMN quality TEXT",
    "audio_only": "ALTER TABLE downloads ADD COLUMN audio_only INTEGER NOT NULL DEFAULT 0",
    "last_error": "ALTER TABLE downloads ADD COLUMN last_error TEXT",
    "attempts": "ALTER TABLE downloads ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0",
    "format_selector": "ALTER TABLE downloads ADD COLUMN format_selector TEXT",
    "format_label": "ALTER TABLE downloads ADD COLUMN format_label TEXT",
    "media_mode": "ALTER TABLE downloads ADD COLUMN media_mode TEXT NOT NULL DEFAULT 'video_audio'",
    "output_template": "ALTER TABLE downloads ADD COLUMN output_template TEXT",
    "extra_ytdlp_args": "ALTER TABLE downloads ADD COLUMN extra_ytdlp_args TEXT",
    "extra_ffmpeg_args": "ALTER TABLE downloads ADD COLUMN extra_ffmpeg_args TEXT",
}

DOWNLOADED_MEDIA_SCHEMA = """
CREATE TABLE IF NOT EXISTS downloaded_media (
    entry_id INTEGER NOT NULL,
    extractor TEXT NOT NULL,
    media_id TEXT NOT NULL,
    downloaded_at TEXT NOT NULL,
    PRIMARY KEY (entry_id, extractor, media_id),
    FOREIGN KEY (entry_id) REFERENCES downloads(id) ON DELETE CASCADE
);
CREATE INDEX IF NOT EXISTS downloaded_media_lookup
ON downloaded_media (entry_id, extractor, media_id);
"""

UPDATABLE_TEXT = (
    "url",
    "directory",
    "title",
    "kind",
    "format_selector",
    "format_label",
    "media_mode",
    "output_template",
)
UPDATABLE_LIST = ("extra_ytdlp_args", "extra_ffmpeg_args")


def _now():
    return datetime.now().isoformat(timespec="seconds")


def connect(path=DB_PATH):
    conn = sqlite3.connect(str(path), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    conn.executescript(DOWNLOADED_MEDIA_SCHEMA)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(downloads)")}
    for column, ddl in MIGRATIONS.items():
        if column not in cols:
            conn.execute(ddl)
    conn.commit()
    return conn


def recover_stuck(conn):
    conn.execute("UPDATE downloads SET status = ? WHERE status = ?",
                 (PAUSED, DOWNLOADING))
    conn.commit()


def list_entries(conn):
    return [Entry.from_row(row)
            for row in conn.execute("SELECT * FROM downloads ORDER BY id")]


def get_entry(conn, entry_id):
    row = conn.execute("SELECT * FROM downloads WHERE id = ?",
                       (entry_id,)).fetchone()
    return Entry.from_row(row) if row else None


def add_entry(conn, url, directory, *, kind="playlist", title=None,
              format_selector=None, format_label=None, media_mode="video_audio",
              output_template=None, extra_ytdlp_args=None,
              extra_ffmpeg_args=None):
    try:
        cur = conn.execute(
            "INSERT INTO downloads (url, directory, title, status, added_at, "
            "kind, format_selector, format_label, media_mode, output_template, "
            "extra_ytdlp_args, extra_ffmpeg_args) "
            "VALUES (?, ?, ?, 'pending', ?, ?, ?, ?, ?, ?, ?, ?)",
            (url, directory, title, _now(), kind, format_selector,
             format_label, media_mode, output_template,
             _encode_args(extra_ytdlp_args or []),
             _encode_args(extra_ffmpeg_args or [])),
        )
        conn.commit()
        return cur.lastrowid
    except sqlite3.IntegrityError:
        return None


def update_entry(conn, entry_id, **fields):
    sets, values = [], []
    for key, value in fields.items():
        if key in UPDATABLE_TEXT:
            sets.append(f"{key} = ?")
            values.append(value)
        elif key in UPDATABLE_LIST:
            sets.append(f"{key} = ?")
            values.append(_encode_args(value))
    if not sets:
        return
    values.append(entry_id)
    conn.execute(f"UPDATE downloads SET {', '.join(sets)} WHERE id = ?", values)
    conn.commit()


def set_status(conn, entry_id, status, error=None):
    if status not in ALL_STATUSES:
        raise ValueError(f"unknown status: {status}")
    finished = _now() if status == DONE else None
    stored_error = error if status == ERROR else None
    conn.execute(
        "UPDATE downloads SET status = ?, finished_at = ?, last_error = ? "
        "WHERE id = ?",
        (status, finished, stored_error, entry_id),
    )
    conn.commit()


def increment_attempts(conn, entry_id):
    conn.execute("UPDATE downloads SET attempts = attempts + 1 WHERE id = ?",
                 (entry_id,))
    conn.commit()


def delete_entry(conn, entry_id):
    conn.execute("DELETE FROM downloads WHERE id = ?", (entry_id,))
    conn.commit()


def mark_media_downloaded(conn, entry_id, extractor, media_id):
    """Record one successful yt-dlp item against a download entry."""
    extractor = str(extractor or "generic").strip() or "generic"
    media_id = str(media_id or "").strip()
    if not media_id:
        return False
    try:
        conn.execute(
            "INSERT OR IGNORE INTO downloaded_media "
            "(entry_id, extractor, media_id, downloaded_at) VALUES (?, ?, ?, ?)",
            (entry_id, extractor, media_id, _now()),
        )
        conn.commit()
        return True
    except sqlite3.Error:
        return False


def media_is_downloaded(conn, entry_id, extractor, media_id):
    """True when this media item is already recorded for the entry."""
    row = conn.execute(
        "SELECT 1 FROM downloaded_media "
        "WHERE entry_id = ? AND extractor = ? AND media_id = ?",
        (entry_id, str(extractor or "generic"), str(media_id or "")),
    ).fetchone()
    return row is not None


def downloaded_media_ids(conn, entry_id):
    """Return the stored (extractor, media_id) pairs for an entry."""
    return [
        (row["extractor"], row["media_id"])
        for row in conn.execute(
            "SELECT extractor, media_id FROM downloaded_media "
            "WHERE entry_id = ? ORDER BY downloaded_at, media_id",
            (entry_id,),
        )
    ]


def purge_media_records(conn, entry_id):
    """Remove all completed-media records for an entry."""
    conn.execute("DELETE FROM downloaded_media WHERE entry_id = ?", (entry_id,))
    conn.commit()
