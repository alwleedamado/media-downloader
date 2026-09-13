"""Shared constants: paths, statuses, media modes, display vocabulary."""

import os
from pathlib import Path

APP_NAME = "Media Downloader"
APP_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = Path(os.environ.get("MEDIA_DOWNLOADER_DB") or (APP_ROOT / "yt_playlists.db"))
CONFIG_PATH = Path(os.environ.get("MEDIA_DOWNLOADER_CONFIG") or (APP_ROOT / "config.json"))

YT_DLP_NAMES = ("yt-dlp.exe", "yt-dlp")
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
