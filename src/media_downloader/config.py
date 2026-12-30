"""Application configuration persisted as JSON next to the app.

v3 targets the keys below. Legacy v2 keys (quality, audio_only, extra_args)
are preserved on load: extra_args seeds extra_ytdlp_args when the new key is
absent, and unknown keys survive saves so hand-edited values are not lost.
"""

import copy
import json
from pathlib import Path

from .constants import CONFIG_PATH

DEFAULTS = {
    "cookies_file": "%USERPROFILE%/Downloads/cookies.txt",
    "cookies_from_browser": "",
    "write_subs": True,
    "sub_langs": "en.*,en-orig",
    "embed_metadata": True,
    "embed_thumbnail": False,
    "limit_rate": "",
    "concurrent_fragments": 4,
    "max_concurrent_downloads": 3,
    "trim_filenames": 230,
    "move_completed": True,
    "completed_subdir": "Completed",
    "extra_ytdlp_args": [],
    "extra_ffmpeg_args": [],
    "theme": "system",
    "window": "1100x720",
    "table_columns": {},
}

THEMES = ("system", "light", "dark")


def _load_raw(path):
    try:
        loaded = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return loaded if isinstance(loaded, dict) else {}


def _normalized_defaults():
    defaults = copy.deepcopy(DEFAULTS)
    return defaults


class Config:
    def __init__(self, path=CONFIG_PATH):
        self.path = Path(path)
        self.data = _normalized_defaults()
        first_run = not self.path.exists()
        raw = _load_raw(self.path)
        if "extra_ytdlp_args" not in raw and isinstance(raw.get("extra_args"), list):
            raw["extra_ytdlp_args"] = list(raw["extra_args"])
        for key in DEFAULTS:
            if key in raw:
                self.data[key] = raw[key]
        self.extra = {k: v for k, v in raw.items() if k not in DEFAULTS}
        if first_run:
            self.save()

    def load(self):
        fresh = Config(self.path)
        self.data = fresh.data
        self.extra = fresh.extra

    def save(self):
        payload = dict(self.extra)
        payload.update(self.data)
        try:
            self.path.write_text(
                json.dumps(payload, indent=2) + "\n", encoding="utf-8"
            )
        except OSError:
            pass

    def get(self, key):
        if key in self.data:
            return self.data[key]
        return copy.deepcopy(DEFAULTS.get(key))

    def set(self, key, value, save=True):
        self.data[key] = value
        self.extra.pop(key, None)
        if save:
            self.save()
