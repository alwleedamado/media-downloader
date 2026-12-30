"""Move finished downloads into a "Completed" subfolder.

After a job ends successfully the produced files/folders are moved into
`<destination>/<subdir>` (default `Completed`), and the entry's stored
directory is repointed there so later runs keep downloading into it. The
download archive is merged across so already-fetched videos stay skipped.
"""

import os
import shutil
import threading
from pathlib import Path

DEFAULT_SUBDIR = "Completed"

_MOVE_LOCK = threading.Lock()


def path_from_line(line):
    """Extract an output path from a yt-dlp '[download] ...' line."""
    if not line:
        return None
    text = str(line)
    if "Destination:" in text:
        return text.split("Destination:", 1)[1].strip()
    marker = " has already been downloaded"
    if marker in text:
        text = text.split(marker, 1)[0]
        if text.startswith("[download]"):
            text = text[len("[download]"):]
        return text.strip() or None
    return None


def is_completed_directory(directory, subdir=DEFAULT_SUBDIR):
    """True when `directory` already is the completed subfolder."""
    name = str(subdir or DEFAULT_SUBDIR).strip().lower()
    return Path(directory).name.lower() == name


def _top_level_items(base, paths, subdir):
    """Top-level files/folders under `base` that this run produced."""
    base_text = str(base).rstrip("\\/")
    prefixes = (base_text + os.sep, base_text + "/")
    wanted = str(subdir or DEFAULT_SUBDIR).strip().lower()
    items = set()
    for raw in paths:
        if not raw:
            continue
        text = str(raw)
        rel = None
        for prefix in prefixes:
            if text.lower().startswith(prefix.lower()):
                rel = text[len(prefix):]
                break
        if rel is None:
            continue
        top = rel.replace("/", os.sep).split(os.sep, 1)[0]
        if not top or top.lower() == wanted:
            continue
        item = base / top
        items.add(item)
        if item.is_file():
            # Single video: carry its subtitles/thumbnails along.
            stem = item.stem
            try:
                siblings = list(base.iterdir())
            except OSError:
                siblings = []
            for sibling in siblings:
                if not sibling.is_file():
                    continue
                if sibling.name == item.name or sibling.name.startswith(stem + "."):
                    items.add(sibling)
    return items


def detect_output_items(directory, title=None, subdir=DEFAULT_SUBDIR):
    """Top-level files/folders under `directory` that look like this entry's.

    Returns a list. A single item is unambiguous; several mean the directory
    is shared (e.g. a common downloads root) and the caller should ask which
    one to move. `title` (the resolved playlist/video title) is matched first.
    """
    base = Path(directory)
    if not base.is_dir():
        return []
    wanted_subdir = str(subdir or DEFAULT_SUBDIR).strip().lower()
    reserved = {"cookies.txt"}
    candidates = []
    try:
        children = list(base.iterdir())
    except OSError:
        return []
    for child in children:
        name = child.name
        if name.startswith(".") or name.lower() in reserved:
            continue
        if name.lower() == wanted_subdir:
            continue
        candidates.append(child)
    if title:
        wanted = str(title).strip().lower()
        for child in candidates:
            if child.name.strip().lower() == wanted:
                return [child]
    return candidates


def _same_volume(a, b):
    drive_a = os.path.splitdrive(os.path.abspath(str(a)))[0].lower()
    drive_b = os.path.splitdrive(os.path.abspath(str(b)))[0].lower()
    return drive_a == drive_b


def _verify_copy(source, target):
    """True when `target` holds the same files and sizes as `source`."""
    src = Path(source)
    dst = Path(target)
    if src.is_file():
        return dst.is_file() and dst.stat().st_size == src.stat().st_size
    src_files = {p.relative_to(src).as_posix(): p.stat().st_size
                 for p in src.rglob("*") if p.is_file()}
    dst_files = {p.relative_to(dst).as_posix(): p.stat().st_size
                 for p in dst.rglob("*") if p.is_file()}
    return src_files == dst_files


def _safe_move(item, target):
    """Move `item` to `target`, deleting the source only after the copy checks out.

    Same-volume moves are a plain rename (atomic, no data copy). Cross-volume
    moves copy first and verify file-for-file; if verification fails the
    partial destination is removed and the source is left untouched, so a bad
    external drive can never cost the original.
    """
    item = Path(item)
    target = Path(target)
    if _same_volume(item, target):
        shutil.move(str(item), str(target))
        return
    if item.is_file():
        shutil.copy2(str(item), str(target))
        if target.stat().st_size != item.stat().st_size:
            raise OSError(f"size mismatch copying {item}")
        item.unlink()
        return
    shutil.copytree(str(item), str(target))
    if not _verify_copy(item, target):
        shutil.rmtree(str(target), ignore_errors=True)
        raise OSError(f"verification failed copying {item}; source kept")
    shutil.rmtree(str(item))


def move_items(items, destination, archive_source=None):
    """Move top-level `items` into `destination`, merging the archive.

    Raises OSError/FileExistsError on failure; the caller reports it.
    """
    dest = Path(destination)
    dest.mkdir(parents=True, exist_ok=True)
    with _MOVE_LOCK:
        for item in items:
            target = dest / Path(item).name
            if target.exists():
                raise FileExistsError(
                    f"{target} already exists")
            _safe_move(item, target)
    return dest


def move_completed(directory, paths, subdir=DEFAULT_SUBDIR):
    """Move this run's output into `<directory>/<subdir>`.

    Returns the new directory when anything moved, otherwise None.
    """
    subdir = str(subdir or DEFAULT_SUBDIR).strip() or DEFAULT_SUBDIR
    base = Path(directory)
    if is_completed_directory(base, subdir):
        return None
    items = _top_level_items(base, paths, subdir)
    if not items:
        return None
    target_root = base / subdir
    with _MOVE_LOCK:
        try:
            target_root.mkdir(parents=True, exist_ok=True)
        except OSError:
            return None
        moved = 0
        for item in items:
            if item.parent != base or item.name.lower() == subdir.lower():
                continue
            target = target_root / item.name
            if target.exists():
                continue
            try:
                _safe_move(item, target)
                moved += 1
            except OSError:
                continue
    return target_root if moved else None
