"""Shared constants: paths, statuses, media modes, display vocabulary."""

import os
import sys
from pathlib import Path

if getattr(sys, "frozen", False):
    # PyInstaller build: keep the DB/config/yt-dlp next to the executable
    # (portable layout) instead of inside the bundle.
    APP_ROOT = Path(sys.executable).resolve().parent
else:
    APP_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.environ.get("MEDIA_DOWNLOADER_DB") or (APP_ROOT / "yt_playlists.db"))
CONFIG_PATH = Path(os.environ.get("MEDIA_DOWNLOADER_CONFIG") or (APP_ROOT / "config.json"))

COMPLETED_SUBDIR = "Completed"
LOW_SPACE_BYTES = 200 * 1024 * 1024
AUDIO_FORMATS = ("m4a", "mp3", "opus", "flac", "wav")

PENDING = "pending"
DOWNLOADING = "downloading"
PAUSED = "paused"
DONE = "done"
ERROR = "error"
ALL_STATUSES = (PENDING, DOWNLOADING, PAUSED, ERROR, DONE)

DISPLAY_STATUS = {
    PENDING: "-",
    DOWNLOADING: "Downloading",
    PAUSED: "Paused",
    DONE: "Completed",
    ERROR: "-",
}

MEDIA_VIDEO_AUDIO = "video_audio"
MEDIA_VIDEO_ONLY = "video_only"
MEDIA_AUDIO_ONLY = "audio_only"
MEDIA_MODES = (MEDIA_VIDEO_AUDIO, MEDIA_VIDEO_ONLY, MEDIA_AUDIO_ONLY)

GROUP_VIDEO_AUDIO = MEDIA_VIDEO_AUDIO
GROUP_VIDEO_ONLY = MEDIA_VIDEO_ONLY
GROUP_AUDIO_ONLY = MEDIA_AUDIO_ONLY

APP_NAME = "Media Downloader"
