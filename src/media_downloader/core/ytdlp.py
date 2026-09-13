"""Locating and querying yt-dlp (metadata and structured format JSON)."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

from ..constants import APP_ROOT, YT_DLP_NAMES

CMD_METACHARS = re.compile(r'[\s"^<>|&()%!]')


class YtdlpError(RuntimeError):
    def __init__(self, message, details=""):
        super().__init__(message)
        self.details = details


def wrap_batch(cmd):
    """CreateProcess cannot run .cmd/.bat directly; route via cmd.exe.

    Returns a single command-line string with cmd metacharacters quoted,
    because list2cmdline quoting is not cmd-aware (<, >, &, | inside plain
    args would be treated as redirection or pipes).
    """
    if not str(cmd[0]).lower().endswith((".cmd", ".bat")):
        return cmd
    parts = []
    for index, arg in enumerate(cmd):
        text = str(arg)
        if index == 0 or CMD_METACHARS.search(text):
            text = '"' + text.replace('"', '""') + '"'
        parts.append(text)
    return 'cmd.exe /s /c "' + " ".join(parts) + '"'


def find_ytdlp(config):
    override = config.get("ytdlp_path")
    if override:
        candidate = Path(str(override)).expanduser()
        if candidate.exists():
            return str(candidate)
    for base in (APP_ROOT, APP_ROOT.parent):
        for name in YT_DLP_NAMES:
            candidate = base / name
            if candidate.exists():
                return str(candidate)
    found = shutil.which("yt-dlp") or shutil.which("yt-dlp.exe")
    if not found:
        raise SystemExit(
            "ERROR: yt-dlp not found. Install it, put yt-dlp.exe in the app "
            "folder or its parent, or set ytdlp_path in config.json."
        )
    return found


def cookies_file(config, base=APP_ROOT):
    """Resolve the configured cookie file; relative paths resolve from base."""
    raw = str(config.get("cookies_file") or "").strip()
    if not raw:
        return None
    path = Path(os.path.expandvars(raw)).expanduser()
    if not path.is_absolute():
        path = Path(base) / path
    return path if path.exists() else None


def _auth_flags(config, cmd):
    cookies = cookies_file(config)
    if cookies:
        cmd += ["--cookies", str(cookies)]
    browser = str(config.get("cookies_from_browser") or "").strip()
    if browser:
        cmd += ["--cookies-from-browser", browser]
    return cmd


def _run(config, ytdlp, args, timeout):
    cmd = _auth_flags(config, [ytdlp, *args])
    try:
        proc = subprocess.run(
            wrap_batch(cmd), capture_output=True, text=True, encoding="utf-8",
            errors="replace", timeout=timeout,
        )
    except subprocess.TimeoutExpired as exc:
        raise YtdlpError(f"yt-dlp timed out after {timeout}s") from exc
    except OSError as exc:
        raise YtdlpError(f"failed to run yt-dlp: {exc}") from exc
    return proc


def fetch_meta(config, ytdlp, url, timeout=120):
    """Lightweight flat extraction: returns (title, kind). Never raises."""
    try:
        proc = _run(config, ytdlp, [
            "--flat-playlist", "--playlist-items", "1", "--no-warnings",
            "--print", "%(playlist_title)s", "--print", "%(title)s", url,
        ], timeout)
    except YtdlpError:
        return url[:100], "playlist" if "list=" in url else "video"
    lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    playlist_title = lines[0] if lines else ""
    video_title = lines[1] if len(lines) > 1 else ""
    if playlist_title and playlist_title != "NA":
        return playlist_title[:100], "playlist"
    if video_title and video_title != "NA":
        return video_title[:100], "video"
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
    """Structured JSON for one video or the first resolvable playlist item.

    Returns the raw dict (entry-level when a playlist). Raises YtdlpError on
    failure so the GUI can fall back to Automatic.
    """
    proc = _run(config, ytdlp, [
        "--dump-single-json", "--playlist-items", "1", "--no-warnings", url,
    ], timeout)
    if proc.returncode != 0:
        output = (proc.stderr or proc.stdout or "").strip()
        lines = output.splitlines()
        message = lines[-1][:300] if lines else f"exit code {proc.returncode}"
        raise YtdlpError(message, output[-2000:])
    try:
        raw = json.loads(proc.stdout)
    except ValueError as exc:
        raise YtdlpError("yt-dlp returned invalid JSON") from exc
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
