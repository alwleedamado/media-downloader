"""Locating and querying yt-dlp (metadata and structured format JSON)."""

import json
import os
import re
import shutil
import tempfile
import time
import uuid
from pathlib import Path

from ..constants import APP_ROOT

# yt-dlp rewrites the cookie jar it is given while it runs, so two concurrent
# jobs pointed at the same cookies.txt can interleave writes and corrupt it.
# Every invocation therefore gets a private copy under this temp folder; see
# copy_cookies(). Files older than COOKIE_COPY_TTL are pruned as leftovers.
COOKIE_COPY_TTL = 24 * 60 * 60
_cookie_copy_dir = None


class YtdlpError(RuntimeError):
    def __init__(self, message, details=""):
        super().__init__(message)
        self.details = details


# yt-dlp's wording for "your cookie jar is missing/expired or the request was
# bot-checked". Surfacing the fix beats a bare failure in the UI.
LOGIN_HINT = (
    "Cookies are missing or expired \u2014 re-export them while logged in "
    "(Settings > Downloads), or set 'Cookies from browser'."
)
_LOGIN_RE = re.compile(
    r"sign in to confirm"
    r"|not a bot"
    r"|cookies are no longer valid"
    r"|login required"
    r"|please sign in"
    r"|failed to decrypt"
    r"|could not copy .* cookie database",
    re.IGNORECASE,
)


def login_hint(text):
    """Actionable hint when output indicates a cookie/login problem."""
    return LOGIN_HINT if text and _LOGIN_RE.search(str(text)) else ""


# yt-dlp ships as a PyInstaller one-file exe: before yt-dlp runs, its
# bootloader unpacks DLLs into %TEMP%/_MEI<...>. When the drive holding
# %TEMP% is full (or antivirus quarantines a DLL mid-extraction) yt-dlp
# dies before doing anything, e.g.
# "[PYI-7896:ERROR] Failed to extract entry: Cryptodome\\Cipher\\_ARC4.pyd".
EXTRACTION_HINT = (
    "yt-dlp could not unpack itself \u2014 the drive holding your temp "
    "folder is out of space, or antivirus removed a file it extracted. "
    "Free up disk space and click Retry."
)
_EXTRACTION_RE = re.compile(
    r"PYI-\d+:ERROR"
    r"|failed to extract entry"
    r"|no space left"
    r"|not enough space"
    r"|disk full",
    re.IGNORECASE,
)


def failure_hint(text):
    """Actionable hint for known failure classes (login first, then disk)."""
    if not text:
        return ""
    text = str(text)
    if _LOGIN_RE.search(text):
        return LOGIN_HINT
    if _EXTRACTION_RE.search(text):
        return EXTRACTION_HINT
    return ""


def _windows_pid_alive(pid):
    """Best-effort liveness check used to spare active extraction dirs."""
    if os.name != "nt" or pid <= 0:
        return False
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, int(pid))
        if not handle:
            return False
        kernel32.CloseHandle(handle)
        return True
    except Exception:
        return False


def prune_stale_extraction_dirs(max_age=1800, now=None):
    """Delete `_MEI*` dirs left in %TEMP% by killed yt-dlp runs.

    yt-dlp ships as a PyInstaller one-file exe that unpacks itself into
    `%TEMP%/_MEI<...>` and only removes it on a clean exit. The app kills the
    process tree on pause/stop, so those dirs accumulate, fill the disk, and
    the next run then fails with "Failed to extract ... _chacha20.pyd".

    Only call this when no job of this process is running (app startup): a
    long download would otherwise have its extraction dir removed under it.
    """
    base = tempfile.gettempdir()
    now = time.time() if now is None else now
    removed = 0
    try:
        names = os.listdir(base)
    except OSError:
        return 0
    for name in names:
        if not name.startswith("_MEI"):
            continue
        path = os.path.join(base, name)
        try:
            if not os.path.isdir(path):
                continue
            suffix = name[4:]
            if suffix.isdigit() and _windows_pid_alive(int(suffix)):
                continue
            if now - os.path.getmtime(path) < max_age:
                continue
            shutil.rmtree(path, ignore_errors=True)
            removed += 1
        except OSError:
            continue
    return removed


def cookies_file(config, base=APP_ROOT):
    """Resolve the configured cookie file; relative paths resolve from base."""
    raw = str(config.get("cookies_file") or "").strip()
    if not raw:
        return None
    path = Path(os.path.expandvars(raw)).expanduser()
    if not path.is_absolute():
        path = Path(base) / path
    return path if path.exists() else None


def cookie_copy_dir():
    """Private per-run cookie folder, pruned of stale leftovers once."""
    global _cookie_copy_dir
    if _cookie_copy_dir is None:
        _cookie_copy_dir = Path(tempfile.gettempdir()) / "media-downloader-cookies"
        try:
            _cookie_copy_dir.mkdir(parents=True, exist_ok=True)
            prune_cookie_copies()
        except OSError:
            pass
    return _cookie_copy_dir


def prune_cookie_copies(max_age=COOKIE_COPY_TTL, now=None):
    """Delete leftover cookie copies older than `max_age` seconds."""
    directory = Path(tempfile.gettempdir()) / "media-downloader-cookies"
    if not directory.is_dir():
        return
    now = time.time() if now is None else now
    for item in directory.iterdir():
        try:
            if item.is_file() and now - item.stat().st_mtime > max_age:
                item.unlink()
        except OSError:
            continue


def copy_cookies(config):
    """Return a private copy of the configured cookies file for one run.

    yt-dlp writes the jar back, so concurrent jobs must never share the root
    cookies.txt. The caller deletes the copy when the run finishes (see
    cleanup_cookies). Returns None when no readable cookies file is set.
    """
    root = cookies_file(config)
    if root is None:
        return None
    target = cookie_copy_dir() / f"cookies-{os.getpid()}-{uuid.uuid4().hex}.txt"
    try:
        # copy (not copy2): a fresh mtime keeps prune_cookie_copies from
        # treating an in-use copy as a stale leftover.
        shutil.copy(root, target)
    except OSError:
        return None
    return target


def cleanup_cookies(path):
    """Remove a per-run cookie copy; missing files are ignored."""
    if not path:
        return
    try:
        Path(path).unlink()
    except OSError:
        pass


def _python_options(config, cookie_copy=None):
    """Build yt-dlp Python API options for metadata and download calls."""
    options = {"quiet": True, "no_warnings": True}
    cookies = cookies_file(config) if cookie_copy is None else cookie_copy
    if cookies:
        options["cookiefile"] = str(cookies)
    browser = str(config.get("cookies_from_browser") or "").strip()
    if browser:
        browser_profile = browser.replace("\\", "/")
        parts = browser_profile.split("/", 1)
        options["cookiesfrombrowser"] = tuple(parts)
    return options


def fetch_meta(config, ytdlp, url, timeout=120):
    """Lightweight flat extraction: returns (title, kind). Never raises."""
    cookie_copy = copy_cookies(config)
    try:
        import yt_dlp
        options = _python_options(config, cookie_copy)
        options.update({
            "extract_flat": "in_playlist",
            "playlist_items": "1",
            "skip_download": True,
        })
        with yt_dlp.YoutubeDL(options) as ydl:
            raw = ydl.extract_info(url, download=False)
        if not isinstance(raw, dict):
            return url[:100], "playlist" if "list=" in url else "video"
        playlist_title = raw.get("playlist_title") or raw.get("title")
        entries = raw.get("entries")
        if entries:
            try:
                first = next(iter(entries), None)
            except TypeError:
                first = None
            if isinstance(first, dict):
                playlist_title = playlist_title or first.get("playlist_title")
        if playlist_title:
            kind = "playlist" if raw.get("_type") in ("playlist", "multi_video") or raw.get("entries") is not None else "video"
            return str(playlist_title)[:100], kind
        title = raw.get("title")
        if title:
            return str(title)[:100], "video"
    except Exception:
        pass
    finally:
        cleanup_cookies(cookie_copy)
    return url[:100], "playlist" if "list=" in url else "video"


def _entry_with_formats(raw):
    if isinstance(raw, dict) and isinstance(raw.get("formats"), list) \
            and raw["formats"]:
        return raw
    if isinstance(raw, dict):
        for entry in raw.get("entries") or []:
            if isinstance(entry, dict) and entry.get("formats"):
                return entry
    return None


def _follow_up_url(candidate):
    """Best URL to fully extract a playlist entry (never a media manifest)."""
    for key in ("webpage_url", "original_url"):
        url = candidate.get(key)
        if url:
            return url
    url = candidate.get("url")
    if url and "googlevideo.com" not in url:
        path = url.split("?", 1)[0].lower()
        if not path.endswith((".m3u8", ".mpd")):
            return url
    video_id = candidate.get("id")
    extractor = str(candidate.get("extractor_key")
                    or candidate.get("ie_key") or "").lower()
    if video_id and "youtube" in extractor:
        return f"https://www.youtube.com/watch?v={video_id}"
    return url


def fetch_format_json(config, ytdlp, url, timeout=180):
    """Structured JSON for one video or the first resolvable playlist item."""
    cookie_copy = copy_cookies(config)
    try:
        import yt_dlp
        options = _python_options(config, cookie_copy)
        options.update({"playlist_items": "1", "skip_download": True})
        with yt_dlp.YoutubeDL(options) as ydl:
            raw = ydl.extract_info(url, download=False)
    except Exception as exc:
        raise YtdlpError(str(exc)[:300]) from exc
    finally:
        cleanup_cookies(cookie_copy)
    entry = _entry_with_formats(raw)
    if entry is not None:
        return entry
    structure = "not-a-dict"
    if isinstance(raw, dict):
        structure = json.dumps({
            "top_keys": sorted(raw.keys())[:20],
            "entries": [
                {
                    "keys": sorted(candidate.keys())[:20],
                    "has_url": bool(candidate.get("url")),
                    "webpage_url": bool(candidate.get("webpage_url")),
                    "formats": len(candidate.get("formats") or []),
                }
                for candidate in (raw.get("entries") or [])[:3]
                if isinstance(candidate, dict)
            ],
        })
    if isinstance(raw, dict):
        for candidate in raw.get("entries") or []:
            if not isinstance(candidate, dict):
                continue
            follow_up = _follow_up_url(candidate)
            if follow_up:
                return fetch_format_json(config, ytdlp, follow_up, timeout)
        raise YtdlpError("no entry with format metadata was resolved",
                         structure)
    raise YtdlpError("no entry with format metadata was resolved", structure)
