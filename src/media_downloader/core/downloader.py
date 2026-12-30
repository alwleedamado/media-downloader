"""Building yt-dlp commands, parsing output, and running jobs.

v3 contract (SPEC 2.7): resolved selector > legacy-derived selector >
automatic per media mode; per-entry output template > kind default;
layering global yt-dlp args, per-entry yt-dlp args, then ffmpeg args via
yt-dlp's postprocessor-args mechanism. argv-list execution only.
"""

import os
import re
import shlex

from ..constants import MEDIA_AUDIO_ONLY
from .formats import automatic_selector, legacy_automatic_selector
from .ytdlp import cookies_file

PROGRESS_RE = re.compile(
    r"\[download\]\s+(?P<pct>\d+(?:\.\d+)?)% of\s+(?:~\s+)?(?P<size>\S+)"
    r"(?:\s+at\s+(?P<speed>\S+))?(?:\s+ETA\s+(?P<eta>[^\s\]]+))?"
)
ITEM_RE = re.compile(r"\[download\] Downloading item (\d+) of (\d+)")

SUCCESS_RC = (0, 101)

# Without the Windows long-path setting (LongPathsEnabled, off by default),
# paths over 260 chars fail with "unable to open for writing: [Errno 2]".
# Long playlist folders plus long titles regularly cross that line on the
# temporary .part/.srt.part files while the final files (shorter names) fit.
# `--trim-filenames` truncates the rendered path so it stays under the limit,
# but truncates from the start of the path, so it is only applied when the
# target directory is short enough to survive untouched.
WINDOWS_PATH_LIMIT = 260
WINDOWS_TRIM_LENGTH = 230


def windows_long_paths_enabled():
    """True when Windows long paths (registry LongPathsEnabled) are on."""
    if os.name != "nt":
        return False
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"SYSTEM\CurrentControlSet\Control\FileSystem",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "LongPathsEnabled")
        return bool(value)
    except OSError:
        return False


def trim_filenames_limit(config, *, is_windows=None, long_paths=None):
    """`--trim-filenames` value, or None when trimming is not needed.

    Trimming is Windows-only, off once long paths are enabled, and can be
    disabled or retuned with the `trim_filenames` config key (0 disables).
    """
    if is_windows is None:
        is_windows = os.name == "nt"
    if long_paths is None:
        long_paths = windows_long_paths_enabled()
    if not is_windows or long_paths:
        return None
    try:
        limit = int(config.get("trim_filenames") or 0)
    except (TypeError, ValueError):
        return WINDOWS_TRIM_LENGTH
    return limit if limit > 0 else None


_PPROCESSOR_KEYS = (
    "ffmpeg_i", "ffmpeg_o", "ffmpeg", "ffprobe",
    "pre_process", "after_move", "video", "audio", "extract_audio",
)


def tokenize_args(text):
    """Split an argument line preserving quoted values (never .split())."""
    text = (text or "").strip()
    if not text:
        return []
    tokens = []
    try:
        raw_tokens = shlex.split(text, posix=False)
    except ValueError:
        raw_tokens = [token for token in text.split(" ") if token]
    for token in raw_tokens:
        if len(token) >= 2 and token[0] == token[-1] and token[0] in "\"'":
            token = token[1:-1]
        if token:
            tokens.append(token)
    return tokens


def effective_selector(entry):
    """Resolved selector > legacy quality/audio_only > automatic."""
    if entry.format_selector:
        return entry.format_selector
    if entry.audio_only:
        return legacy_automatic_selector(None, 1)
    legacy = legacy_automatic_selector(entry.quality, 0)
    if legacy:
        return legacy
    mode = entry.media_mode or "video_audio"
    if mode not in ("video_audio", "video_only", "audio_only"):
        mode = "video_audio"
    return automatic_selector(mode)


TEMPLATE_VIDEO = "%(title)s.%(ext)s"
TEMPLATE_LISTING = ("%(playlist_title&{}|)s/"
                    "%(playlist_index&{:03} - |)s%(title)s.%(ext)s")

# yt-dlp only treats a `/` as a directory separator when it is literal in the
# template. A `/` inside a conditional replacement (`&{}/`) is sanitized into
# the following path segment, so the playlist folder is never created. Older
# saved templates and rows use that broken form; repair it on the way out.
_LEGACY_CONDITIONAL_FOLDER = "%(playlist_title&{}/|)s"
_FIXED_CONDITIONAL_FOLDER = "%(playlist_title&{}|)s/"


def normalize_template(template):
    """Repair the conditional-folder form so yt-dlp creates the folder."""
    if not template:
        return template
    return template.replace(_LEGACY_CONDITIONAL_FOLDER,
                            _FIXED_CONDITIONAL_FOLDER)


def output_template_for(entry):
    if entry.output_template:
        return normalize_template(entry.output_template)
    if entry.kind == "video":
        return TEMPLATE_VIDEO
    return TEMPLATE_LISTING


def preview_output(template, title, kind):
    """Render a template with sample values for the dialog preview.

    Handles the conditional/padded listing fields the app generates
    (`%(playlist_title&{}|)s/`, `%(playlist_index&{:03} - |)s`); unknown
    fields are left visible. Legacy conditional-folder templates are
    repaired first so the preview matches what yt-dlp will produce.
    """
    listing = kind != "video"
    name = title or ("Example Channel" if listing else "Example Video")
    index = "001" if listing else ""
    values = (
        ("%(playlist_title&{}|)s/", f"{name}/" if listing else ""),
        ("%(playlist_index&{:03} - |)s", f"{index} - " if listing else ""),
        ("%(playlist_title&{}|)s", name if listing else ""),
        ("%(playlist_index&{}|)s", index if listing else ""),
        ("%(playlist_title)s", name if listing else ""),
        ("%(playlist_index)s", index if listing else ""),
        ("%(title)s", name),
        ("%(ext)s", "mp4"),
    )
    rendered = normalize_template(template)
    for field, value in values:
        rendered = rendered.replace(field, value)
    for match in re.finditer(r"%\(playlist_index\)(\d*)d", rendered):
        text = str(1).zfill(int(match.group(1) or 1)) if listing else ""
        rendered = rendered.replace(match.group(0), text)
    return rendered


def append_ffmpeg_args(cmd, groups):
    """Attach ffmpeg args through yt-dlp postprocessor-args.

    `groups` is a list of token lists appended in order into one ffmpeg_o
    group unless a token carries an explicit postprocessor key prefix.
    """
    tokens = [token for group in groups for token in (group or [])]
    if not tokens:
        return
    plain = []
    for token in tokens:
        key = token.split(":", 1)[0].lower()
        if ":" in token and key in _PPROCESSOR_KEYS:
            cmd += ["--postprocessor-args", token]
        else:
            plain.append(token)
    if plain:
        cmd += ["--postprocessor-args", "ffmpeg_o:" + " ".join(plain)]


def output_template_path(entry):
    directory = entry.directory.rstrip("\\/")
    return directory + "/" + output_template_for(entry)


def build_cmd(config, ytdlp, entry, cookies_path=None):
    from pathlib import Path

    directory = Path(entry.directory)
    cmd = [str(ytdlp), "--remote-components", "ejs:github"]
    if cookies_path:
        cmd += ["--cookies", str(cookies_path)]

    cmd += [
        "--windows-filenames", "--newline", "--ignore-errors",
        "--no-overwrites", "--continue",
    ]

    media_mode = entry.media_mode or "video_audio"
    is_audio = media_mode == MEDIA_AUDIO_ONLY or bool(
        entry.audio_only and not entry.format_selector)
    cmd += ["-f", effective_selector(entry)]
    if not is_audio:
        cmd += ["--merge-output-format", "mp4"]
        if config.get("write_subs"):
            cmd += [
                "--sub-langs", str(config.get("sub_langs") or "en.*,en-orig"),
                "--write-subs", "--write-auto-subs",
                "--sub-format", "srt/best", "--convert-subs", "srt",
            ]
    if config.get("embed_metadata"):
        cmd += ["--embed-metadata"]
    if config.get("embed_thumbnail") and not is_audio:
        # mp4 cannot carry a webp cover; without a conversion the embed step
        # falls back to ffmpeg and fails with "Invalid data found".
        cmd += ["--embed-thumbnail", "--convert-thumbnails", "jpg"]

    rate = str(config.get("limit_rate") or "").strip()
    if rate:
        cmd += ["--limit-rate", rate]
    fragments = config.get("concurrent_fragments")
    try:
        fragments = max(1, int(fragments or 4))
    except (TypeError, ValueError):
        fragments = 4
    cmd += ["--concurrent-fragments", str(fragments)]

    cmd += ["-o", output_template_path(entry)]

    trim = trim_filenames_limit(config)
    if trim is not None and len(entry.directory) + 1 < trim:
        cmd += ["--trim-filenames", str(trim)]

    for token in config.get("extra_ytdlp_args") or []:
        cmd.append(str(token))
    for token in entry.extra_ytdlp_args or []:
        cmd.append(str(token))
    append_ffmpeg_args(cmd, [
        config.get("extra_ffmpeg_args") or [],
        entry.extra_ffmpeg_args or [],
    ])

    cmd.append(entry.url)
    return cmd


def build_ydl_opts(config, entry, cookies_path=None, match_filter=None,
                   progress_hook=None, post_hook=None):
    """Build yt-dlp Python API options for a download entry."""
    from .ytdlp import cookies_file

    directory = entry.directory.rstrip("\\/")
    opts = {
        "quiet": True,
        "noprogress": True,
        "ignoreerrors": True,
        "nooverwrites": True,
        "continuedl": True,
        "windowsfilenames": True,
        "format": effective_selector(entry),
        "outtmpl": output_template_path(entry),
        "paths": {"home": directory},
        "concurrent_fragment_downloads": max(1, int(config.get("concurrent_fragments") or 4)),
    }

    cookies = cookies_file(config) if cookies_path is None else cookies_path
    if cookies:
        opts["cookiefile"] = str(cookies)
    browser = str(config.get("cookies_from_browser") or "").strip()
    if browser:
        opts["cookiesfrombrowser"] = tuple(browser.replace("\\", "/").split("/", 1))

    media_mode = entry.media_mode or "video_audio"
    is_audio = media_mode == MEDIA_AUDIO_ONLY or bool(
        entry.audio_only and not entry.format_selector)
    if not is_audio:
        opts["merge_output_format"] = "mp4"
        if config.get("write_subs"):
            opts.update({
                "subtitleslangs": [str(config.get("sub_langs") or "en.*,en-orig")],
                "writesubtitles": True,
                "writeautomaticsub": True,
                "subtitlesformat": "srt/best",
            })
    if config.get("embed_metadata"):
        opts["writethumbnail"] = False
        opts["embedmetadata"] = True
    if config.get("embed_thumbnail") and not is_audio:
        opts["embedthumbnail"] = True
        opts["convertthumbnails"] = "jpg"

    rate = str(config.get("limit_rate") or "").strip()
    if rate:
        opts["ratelimit"] = rate

    trim = trim_filenames_limit(config)
    if trim is not None and len(entry.directory) + 1 < trim:
        opts["trim_file_name"] = trim

    extra_argv = []
    extra_argv.extend(str(token) for token in (config.get("extra_ytdlp_args") or []))
    extra_argv.extend(str(token) for token in (entry.extra_ytdlp_args or []))
    if extra_argv:
        try:
            import yt_dlp
            parsed = yt_dlp.parse_options(extra_argv)
            for key, value in parsed.ydl_opts.items():
                if key not in ("download_archive", "quiet", "no_warnings") and value:
                    opts[key] = value
        except Exception:
            pass

    ffmpeg_tokens = [
        str(token)
        for group in (
            config.get("extra_ffmpeg_args") or [],
            entry.extra_ffmpeg_args or [],
        )
        for token in (group or [])
    ]
    if ffmpeg_tokens:
        try:
            import yt_dlp
            parsed = yt_dlp.parse_options([
                "--postprocessor-args",
                "ffmpeg_o:" + " ".join(ffmpeg_tokens),
            ])
            opts["postprocessor_args"] = parsed.ydl_opts.get("postprocessor_args") or {}
        except Exception:
            pass

    opts.pop("download_archive", None)

    hooks = []
    if progress_hook:
        hooks.append(progress_hook)
    if hooks:
        opts["progress_hooks"] = hooks
    if post_hook:
        opts["post_hooks"] = [post_hook]
    if match_filter:
        opts["match_filter"] = match_filter

    return opts


class DownloadStopped(Exception):
    pass


def run_download(config, entry, on_event, proc_holder=None,
                 downloaded_record=None, match_filter=None):
    """Download with yt-dlp's Python API and no text archive file."""
    from .ytdlp import copy_cookies, cleanup_cookies

    import yt_dlp

    cookie_copy = copy_cookies(config)
    last_error = ""
    error_lines = []

    def progress_hook(info):
        status = info.get("status")
        if proc_holder is not None and proc_holder.get("stop"):
            raise DownloadStopped()
        if status == "downloading":
            downloaded = info.get("downloaded_bytes") or 0
            total = info.get("total_bytes") or info.get("total_bytes_estimate") or 0
            pct = (downloaded * 100.0 / total) if total else 0.0
            on_event("progress", {
                "pct": pct,
                "size": str(info.get("total_bytes") or info.get("total_bytes_estimate") or ""),
                "speed": str(info.get("speed") or ""),
                "eta": str(info.get("eta") or ""),
            })
            filename = info.get("filename")
            if filename:
                on_event("dest", filename)

    def post_hook(info):
        if info.get("status") != "finished":
            return
        media_id = str(info.get("id") or "").strip()
        extractor = str(info.get("extractor_key") or info.get("extractor") or "generic")
        if media_id and downloaded_record:
            downloaded_record(entry.id, extractor, media_id)

    class Logger:
        def debug(self, message):
            if message:
                on_event("line", str(message))
        def info(self, message):
            if message:
                on_event("line", str(message))
        def warning(self, message):
            if message:
                on_event("line", str(message))
        def error(self, message):
            text = str(message)
            error_lines.append(text)
            on_event("error", text)

    try:
        opts = build_ydl_opts(
            config, entry, cookies_path=cookie_copy,
            match_filter=match_filter,
            progress_hook=progress_hook,
            post_hook=post_hook,
        )
        opts.update({"logger": Logger(), "remote_components": "ejs:github"})
        with yt_dlp.YoutubeDL(opts) as ydl:
            result = ydl.download([entry.url])
        returncode = 0 if result == 0 else 1
    except DownloadStopped:
        returncode, last_error = 101, ""
    except Exception as exc:
        last_error = str(exc)[:300]
        error_lines.append(last_error)
        on_event("error", last_error)
        returncode = 1
    finally:
        cleanup_cookies(cookie_copy)
        if proc_holder is not None:
            proc_holder["proc"] = None

    return returncode, last_error, only_ignorable_errors(error_lines)


def classify_line(line):
    """Map one yt-dlp output line to (kind, payload)."""
    match = ITEM_RE.search(line)
    if match:
        return "item", (int(match.group(1)), int(match.group(2)))
    match = PROGRESS_RE.search(line)
    if match:
        return "progress", {
            "pct": float(match.group("pct")),
            "size": match.group("size"),
            "speed": match.group("speed") or "",
            "eta": match.group("eta") or "",
        }
    if "[download] Destination:" in line:
        return "dest", line.split("Destination:", 1)[1].strip()
    if "has already been downloaded" in line:
        return "already", line
    if "ERROR:" in line:
        return "error", line
    return "line", line


# yt-dlp (since 2023) exits 1 for errors even with --ignore-errors; it no
# longer returns 101 for "finished with ignored errors". When every ERROR
# line only reports an item that is unavailable (private, members-only,
# removed), yt-dlp has skipped those items and finished the rest, so the
# job is a success with skipped items rather than a failure.
SKIPPED_ITEM_RE = re.compile(
    r"private video"
    r"|video unavailable"
    r"|video is unavailable"
    r"|members[- ]only"
    r"|join this channel"
    r"|removed for violating"
    r"|account associated with this video has been terminated",
    re.IGNORECASE,
)


def is_skipped_item_error(line):
    """True when an ERROR line just means one unavailable playlist item."""
    return bool(SKIPPED_ITEM_RE.search(line))


def only_skipped_item_errors(errors):
    """True when `errors` is non-empty and every line is a skipped item."""
    return bool(errors) and all(is_skipped_item_error(line) for line in errors)


# Thumbnail embedding can fail on a leftover empty/corrupt cover file without
# touching the downloaded media. Those errors must not fail the job.
THUMBNAIL_EMBED_RE = re.compile(
    r"unable to embed"
    r"|could not determine image type"
    r"|skipping embedding"
    r"|error opening output files",
    re.IGNORECASE,
)


def is_ignorable_error(line):
    """True when an ERROR line does not affect the downloaded media."""
    return is_skipped_item_error(line) or bool(THUMBNAIL_EMBED_RE.search(line))


def only_ignorable_errors(errors):
    """True when `errors` is non-empty and every line is ignorable."""
    return bool(errors) and all(is_ignorable_error(line) for line in errors)


def cleanup_empty_thumbnails(root, max_depth=3):
    """Delete zero-byte thumbnail files left behind by interrupted runs.

    yt-dlp skips re-downloading an existing (empty) cover and then fails to
    embed it on every later run. Removing the empty file lets it fetch a real
    one. Returns the number of files deleted.
    """
    import os

    extensions = (".webp", ".jpg", ".jpeg", ".png")
    removed = 0
    root = str(root)
    base_depth = root.rstrip("\\/").count(os.sep)
    for current, dirs, files in os.walk(root):
        if current.count(os.sep) - base_depth >= max_depth:
            dirs[:] = []
        for name in files:
            if not name.lower().endswith(extensions):
                continue
            path = os.path.join(current, name)
            try:
                if os.path.getsize(path) == 0:
                    os.remove(path)
                    removed += 1
            except OSError:
                continue
    return removed


def kill_tree(proc):
    """Native yt-dlp downloads are stopped through progress hooks."""
    return
