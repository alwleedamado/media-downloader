"""Building yt-dlp commands, parsing output, and running jobs.

v3 contract (SPEC 2.7): resolved selector > legacy-derived selector >
automatic per media mode; per-entry output template > kind default;
layering global yt-dlp args, per-entry yt-dlp args, then ffmpeg args via
yt-dlp's postprocessor-args mechanism. argv-list execution only.
"""

import re
import shlex
import subprocess

from ..constants import MEDIA_AUDIO_ONLY
from .formats import automatic_selector, legacy_automatic_selector
from .ytdlp import _auth_flags, cookies_file, wrap_batch

PROGRESS_RE = re.compile(
    r"\[download\]\s+(?P<pct>\d+(?:\.\d+)?)% of\s+(?:~\s+)?(?P<size>\S+)"
    r"(?:\s+at\s+(?P<speed>\S+))?(?:\s+ETA\s+(?P<eta>[^\s\]]+))?"
)
ITEM_RE = re.compile(r"\[download\] Downloading item (\d+) of (\d+)")

SUCCESS_RC = (0, 101)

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


def output_template_for(entry):
    if entry.output_template:
        return entry.output_template
    if entry.kind == "video":
        return "%(title)s.%(ext)s"
    return "%(playlist_title)s/%(playlist_index)s - %(title)s.%(ext)s"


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


def build_cmd(config, ytdlp, entry):
    from pathlib import Path

    directory = Path(entry.directory)
    cmd = [ytdlp, "--remote-components", "ejs:github"]
    cmd = _auth_flags(config, cmd)
    cmd += [
        "--windows-filenames", "--newline", "--ignore-errors",
        "--no-overwrites", "--continue",
    ]
    cmd += ["--download-archive", str(directory / ".downloaded.txt")]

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
        cmd += ["--embed-thumbnail"]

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


def run_stream(cmd, on_event, proc_holder=None):
    """Run yt-dlp, forwarding events; returns (returncode, last_error_line)."""
    try:
        proc = subprocess.Popen(
            wrap_batch(cmd), stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", bufsize=1,
        )
    except OSError as exc:
        return 1, f"failed to start yt-dlp: {exc}"
    if proc_holder is not None:
        proc_holder["proc"] = proc
    last_error = ""
    for line in proc.stdout:
        line = line.rstrip()
        if not line:
            continue
        kind, payload = classify_line(line)
        if kind == "error":
            last_error = line[:300]
        on_event(kind, payload)
    returncode = proc.wait()
    if proc_holder is not None:
        proc_holder["proc"] = None
    return returncode, last_error


def kill_tree(proc):
    """Terminate a yt-dlp process and its children (ffmpeg) on Windows."""
    if proc is None or proc.poll() is not None:
        return
    try:
        subprocess.run(
            ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
            capture_output=True, timeout=10,
        )
    except (OSError, subprocess.TimeoutExpired):
        try:
            proc.kill()
        except OSError:
            pass
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        pass
