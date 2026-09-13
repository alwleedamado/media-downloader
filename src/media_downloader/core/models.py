"""Data models: persisted download entries and resolved format metadata."""

import json
import sqlite3
from dataclasses import dataclass, field

from ..constants import DONE, DISPLAY_STATUS, ERROR


def _decode_args(text):
    if not text:
        return []
    try:
        loaded = json.loads(text)
    except ValueError:
        return []
    if isinstance(loaded, list):
        return [str(item) for item in loaded]
    return []


def _encode_args(value):
    if value is None:
        return None
    if isinstance(value, str):
        try:
            decoded = json.loads(value)
            if isinstance(decoded, list):
                return json.dumps([str(item) for item in decoded])
        except ValueError:
            return json.dumps([value])
    return json.dumps([str(item) for item in value])


@dataclass
class Entry:
    id: int
    url: str
    directory: str
    title: str | None
    status: str
    added_at: str
    finished_at: str | None

    kind: str = "playlist"

    quality: str | None = None
    audio_only: int = 0

    format_selector: str | None = None
    format_label: str | None = None
    media_mode: str = "video_audio"
    output_template: str | None = None
    extra_ytdlp_args: list[str] = field(default_factory=list)
    extra_ffmpeg_args: list[str] = field(default_factory=list)

    last_error: str | None = None
    attempts: int = 0

    @classmethod
    def from_row(cls, row):
        keys = set(row.keys())
        return cls(
            id=row["id"],
            url=row["url"],
            directory=row["directory"],
            title=row["title"],
            status=row["status"],
            added_at=row["added_at"],
            finished_at=row["finished_at"] if "finished_at" in keys else None,
            kind=row["kind"] if "kind" in keys else "playlist",
            quality=row["quality"] if "quality" in keys else None,
            audio_only=row["audio_only"] if "audio_only" in keys else 0,
            format_selector=row["format_selector"] if "format_selector" in keys else None,
            format_label=row["format_label"] if "format_label" in keys else None,
            media_mode=row["media_mode"] if "media_mode" in keys else "video_audio",
            output_template=row["output_template"] if "output_template" in keys else None,
            extra_ytdlp_args=_decode_args(row["extra_ytdlp_args"]) if "extra_ytdlp_args" in keys else [],
            extra_ffmpeg_args=_decode_args(row["extra_ffmpeg_args"]) if "extra_ffmpeg_args" in keys else [],
            last_error=row["last_error"] if "last_error" in keys else None,
            attempts=row["attempts"] if "attempts" in keys else 0,
        )

    @property
    def display_title(self):
        return (self.title or self.url).replace("\n", " ")

    @property
    def display_status(self):
        return DISPLAY_STATUS.get(self.status, self.status)

    @property
    def has_error(self):
        return self.status == ERROR

    @property
    def done(self):
        return self.status == DONE


@dataclass(frozen=True)
class ResolvedFormat:
    selector: str
    label: str
    group: str
    format_id: str | None = None
    ext: str | None = None
    width: int | None = None
    height: int | None = None
    fps: float | None = None
    vcodec: str | None = None
    acodec: str | None = None
    abr: float | None = None
    tbr: float | None = None
    filesize: int | None = None
    filesize_approx: int | None = None
    is_synthetic_merge: bool = False

    @property
    def size_bytes(self):
        return self.filesize if self.filesize else self.filesize_approx

    @property
    def size_approximate(self):
        return self.filesize is None and self.filesize_approx is not None


@dataclass
class FormatResolution:
    title: str
    kind: str
    formats: list[ResolvedFormat]
    duration: float | None = None
    extractor: str | None = None
    representative_entry_url: str | None = None
