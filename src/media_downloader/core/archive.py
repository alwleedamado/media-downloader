"""Download-archive (.downloaded.txt) maintenance.

yt-dlp records finished items as `<extractor> <id>` lines in the
--download-archive file next to the output template. Removing a download
entry from the app must also drop the matching lines, otherwise yt-dlp
keeps skipping those videos as "has already been downloaded".
"""

import os
import re
import tempfile
from pathlib import Path

ARCHIVE_NAME = ".downloaded.txt"

VIDEO_ID_RE = re.compile(
    r"(?:youtube(?:-nocookie)?\.com/"
    r"(?:watch\?(?:[^\s&#]*&)*v=|shorts/|embed/|live/|v/)"
    r"|youtu\.be/)"
    r"([A-Za-z0-9_-]{11})"
)
BARE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{11}$")


def video_ids_from_url(url):
    """Video ids a direct video URL refers to ([] for playlists/channels)."""
    text = str(url or "").strip()
    if not text:
        return []
    if BARE_ID_RE.match(text):
        return [text]
    seen = []
    for match in VIDEO_ID_RE.finditer(text):
        video_id = match.group(1)
        if video_id not in seen:
            seen.append(video_id)
    return seen


def purge_ids(archive_path, ids):
    """Remove lines whose item id is one of `ids`; returns lines removed."""
    wanted = {str(item) for item in (ids or []) if item}
    path = Path(archive_path)
    if not wanted or not path.is_file():
        return 0
    try:
        lines = path.read_text(encoding="utf-8",
                               errors="replace").splitlines()
    except OSError:
        raise
    kept, removed = [], 0
    for line in lines:
        parts = line.split()
        if parts and parts[-1] in wanted:
            removed += 1
            continue
        kept.append(line)
    if not removed:
        return 0
    text = "\n".join(kept)
    text = text + "\n" if text else text
    temp_path = None
    try:
        with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", newline="\n",
                dir=path.parent, prefix=f".{path.name}.", suffix=".tmp",
                delete=False) as handle:
            temp_path = Path(handle.name)
            handle.write(text)
        os.chmod(temp_path, path.stat().st_mode)
        os.replace(temp_path, path)
    except OSError:
        if temp_path is not None:
            try:
                temp_path.unlink(missing_ok=True)
            except OSError:
                pass
        raise
    return removed


def purge_entry_records(directory, ids, completed_subdir="Completed"):
    """Purge ids from the entry's archive and its Completed copy.

    move_completed() merges the base archive into `<dir>/<subdir>`, so a
    finished entry's ids can live in both files. Returns total lines
    removed.
    """
    if not ids:
        return 0
    base = Path(directory)
    removed = purge_ids(base / ARCHIVE_NAME, ids)
    subdir = str(completed_subdir or "Completed").strip() or "Completed"
    completed = base / subdir / ARCHIVE_NAME
    if completed != base / ARCHIVE_NAME:
        removed += purge_ids(completed, ids)
    return removed
