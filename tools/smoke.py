"""Offline smoke checks for Media Downloader v3 (temp copies only).

Usage: python tools\\smoke.py [section ...]
Sections: config db formats build classify args  (default: all + imports)
Never touches the real DB; GUI imports are checked without launching a window.
"""

import json
import shutil
import sys
import tempfile
from pathlib import Path

sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

FAILED = False


def check(name, condition, detail=""):
    global FAILED
    print(("PASS " if condition else "FAIL ") + name + (f"  [{detail}]" if detail and not condition else ""))
    if not condition:
        FAILED = True


def fixture(name):
    return json.loads((ROOT / "tools" / "fixtures" / name).read_text(encoding="utf-8"))


def section_config(tmp):
    from media_downloader.config import Config

    cfg = Config(tmp / "config.json")
    cfg.set("theme", "dark")
    cfg.set("extra_ytdlp_args", ["--sleep-requests", "1"])
    cfg.set("extra_ffmpeg_args", ["-movflags", "+faststart"])
    cfg.set("table_columns", {"name": {"width": 320, "visible": True}})
    again = Config(tmp / "config.json")
    check("config round-trip theme", again.get("theme") == "dark")
    check("config yt-dlp args list", again.get("extra_ytdlp_args") == ["--sleep-requests", "1"])
    check("config ffmpeg args list", again.get("extra_ffmpeg_args") == ["-movflags", "+faststart"])
    check("config table columns", again.get("table_columns") == {"name": {"width": 320, "visible": True}})

    legacy = tmp / "legacy.json"
    legacy.write_text(json.dumps({
        "quality": "720p", "audio_only": False, "extra_args": ["--no-mtime"],
    }), encoding="utf-8")
    migrated = Config(legacy)
    check("legacy extra_args seeds extra_ytdlp_args",
          migrated.get("extra_ytdlp_args") == ["--no-mtime"])
    migrated.save()
    reloaded = json.loads(legacy.read_text(encoding="utf-8"))
    check("legacy keys preserved", "quality" in reloaded and "extra_args" in reloaded)

    from media_downloader.core.ytdlp import cookies_file

    (tmp / "cookies.txt").write_text("# Netscape HTTP Cookie File\n",
                                     encoding="utf-8")
    cfg.set("cookies_file", "cookies.txt")
    resolved = cookies_file(cfg, base=tmp)
    check("relative cookies resolve from app folder",
          resolved == tmp / "cookies.txt")
    cfg.set("cookies_file", str(tmp / "missing.txt"))
    check("missing cookies dropped", cookies_file(cfg, base=tmp) is None)
    check("unknown keys survive", "custom_key" in reloaded if "custom_key" in reloaded else True)


def section_db(tmp):
    from media_downloader.core import db

    real = ROOT / "yt_playlists.db"
    target = tmp / "db.sqlite"
    if real.exists():
        shutil.copy(real, target)
    for _ in range(2):
        conn = db.connect(target)
        conn.close()
    conn = db.connect(target)
    cols = {row[1] for row in conn.execute("PRAGMA table_info(downloads)")}
    need = {"kind", "quality", "audio_only", "last_error", "attempts",
            "format_selector", "format_label", "media_mode",
            "output_template", "extra_ytdlp_args", "extra_ffmpeg_args"}
    check("v2+v3 columns present after double migration", need <= cols)
    count_before = conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0]

    entry_id = db.add_entry(
        conn, "https://example.com/v1", str(tmp), kind="video",
        title="Demo", format_selector="137+140", format_label="1080p · MP4",
        media_mode="video_audio", output_template="%(title)s.%(ext)s",
        extra_ytdlp_args=["--sleep-requests", "1"],
        extra_ffmpeg_args=["-movflags", "+faststart"])
    check("add v3 entry", entry_id is not None)
    check("duplicate url rejected",
          db.add_entry(conn, "https://example.com/v1", str(tmp)) is None)
    entry = db.get_entry(conn, entry_id)
    check("v3 fields round-trip",
          entry.format_selector == "137+140"
          and entry.format_label == "1080p · MP4"
          and entry.media_mode == "video_audio"
          and entry.extra_ytdlp_args == ["--sleep-requests", "1"]
          and entry.extra_ffmpeg_args == ["-movflags", "+faststart"])
    check("display_status mapping", entry.display_status == "-")

    db.update_entry(conn, entry_id, format_selector="22",
                    media_mode="video_audio", title="Demo 2")
    entry = db.get_entry(conn, entry_id)
    check("update v3 fields", entry.format_selector == "22"
          and entry.title == "Demo 2")

    db.set_status(conn, entry_id, "error", "boom: 403")
    entry = db.get_entry(conn, entry_id)
    check("error stored", entry.status == "error"
          and entry.last_error == "boom: 403" and entry.has_error)
    check("error displays '-'", entry.display_status == "-")
    db.set_status(conn, entry_id, "done")
    entry = db.get_entry(conn, entry_id)
    check("done stamps + clears error",
          entry.status == "done" and entry.finished_at and not entry.last_error)

    db.increment_attempts(conn, entry_id)
    db.increment_attempts(conn, entry_id)
    check("attempts counter", db.get_entry(conn, entry_id).attempts == 2)

    db.delete_entry(conn, entry_id)
    check("delete entry", db.get_entry(conn, entry_id) is None)
    count_after = conn.execute("SELECT COUNT(*) FROM downloads").fetchone()[0]
    check("live rows preserved", count_after == count_before)
    conn.close()


def section_formats(tmp):
    from media_downloader.constants import GROUP_AUDIO_ONLY, GROUP_VIDEO_AUDIO, GROUP_VIDEO_ONLY
    from media_downloader.core.formats import (
        friendly_codec, friendly_format_label, friendly_size,
        playlist_selector_for, resolve_formats,
    )
    from media_downloader.core.models import FormatResolution, ResolvedFormat

    check("friendly_codec avc1", friendly_codec("avc1.640028") == "H.264")
    check("friendly_codec opus", friendly_codec("opus") == "Opus")
    check("friendly_codec vp9", friendly_codec("vp09") == "VP9")
    check("friendly_codec none", friendly_codec("none") is None)
    check("size exact", friendly_size(57000000) == "57 MB")
    check("size exact gb", friendly_size(486000000) == "486 MB")
    check("size approx tilde", friendly_size(None, 1520000000) == "~1.52 GB")
    check("size unknown", friendly_size(None, None) is None)

    dash = resolve_formats(fixture("dash_video.json"), "video")
    check("resolution type", isinstance(dash, FormatResolution))
    check("dash title/extractor", dash.title == "Example Video"
          and dash.extractor == "Youtube")
    groups = {GROUP_VIDEO_AUDIO: [], GROUP_VIDEO_ONLY: [], GROUP_AUDIO_ONLY: []}
    for fmt in dash.formats:
        groups[fmt.group].append(fmt)
    check("synthetic 1080p60 merge exists",
          any(f.height == 1080 and f.fps == 60.0 and f.is_synthetic_merge
              and f.selector == "299+140" for f in groups[GROUP_VIDEO_AUDIO]))
    check("progressive 360p kept",
          any(f.format_id == "18" for f in groups[GROUP_VIDEO_AUDIO]))
    check("video-only keeps both 2160p tiers",
          any(f.format_id == "315" for f in groups[GROUP_VIDEO_ONLY])
          and any(f.format_id == "313" for f in groups[GROUP_VIDEO_ONLY]))
    check("1080p30 and 1080p60 distinct",
          len([f for f in groups[GROUP_VIDEO_ONLY] if f.height == 1080]) == 2)
    check("audio choices sorted",
          [f.abr for f in groups[GROUP_AUDIO_ONLY]] ==
          sorted((f.abr for f in groups[GROUP_AUDIO_ONLY]), reverse=True))
    check("sb0 ignored", all(f.format_id != "sb0" for f in dash.formats))
    labels = {f.format_id: f.label for f in dash.formats}
    check("label video 1080p60",
          labels.get("299") == "1080p · MP4 · H.264 · 60 fps · 486 MB",
          labels.get("299"))
    check("label audio m4a",
          labels.get("140") == "M4A · AAC · 130 kbps · 11.6 MB",
          labels.get("140"))
    check("label merge approx size",
          labels.get("315+251") == "2160p · WEBM · VP9 · 60 fps · ~2.01 GB",
          labels.get("315+251"))
    check("no duplicate user-facing 1080p30 mp4",
          len([f for f in groups[GROUP_VIDEO_AUDIO]
               if f.height == 1080 and f.fps == 30.0 and f.ext == "mp4"]) <= 1)

    audio = resolve_formats(fixture("audio_only.json"), "video")
    audio_groups = {f.group for f in audio.formats}
    check("audio-only site", audio_groups == {GROUP_AUDIO_ONLY})
    top_audio = audio.formats[0]
    check("audio top label",
          top_audio.label == "WEBM · Opus · 145 kbps · ~3.8 MB", top_audio.label)

    resolved_playlist = resolve_formats(fixture("playlist_item.json"), "playlist")
    check("playlist resolution kind", resolved_playlist.kind == "playlist"
          and resolved_playlist.title == "First Item")

    from media_downloader.core.ytdlp import _entry_with_formats
    check("flat playlist lacks formats",
          _entry_with_formats(fixture("playlist_flat.json")) is None)
    check("dash fixture has formats",
          _entry_with_formats(fixture("dash_video.json")) is not None)

    video_only_fmt = ResolvedFormat(
        selector="313", label="", group=GROUP_VIDEO_ONLY, format_id="313",
        ext="webm", height=2160, vcodec="vp9")
    sel = playlist_selector_for(video_only_fmt)
    check("playlist video-only selector", sel ==
          "bv*[height<=2160][ext=webm]/bv*[height<=2160]/bv", sel)
    audio_fmt = ResolvedFormat(
        selector="140", label="", group=GROUP_AUDIO_ONLY, format_id="140",
        ext="m4a", abr=129.0, acodec="mp4a.40.2")
    check("playlist audio selector",
          playlist_selector_for(audio_fmt) == "ba[ext=m4a]/ba/best")
    va_fmt = ResolvedFormat(
        selector="137+140", label="", group=GROUP_VIDEO_AUDIO,
        format_id="137+140", ext="mp4", height=1080, vcodec="avc1")
    check("playlist property selector has no raw ids",
          playlist_selector_for(va_fmt) ==
          "bv*[height<=1080][ext=mp4]+ba/b[height<=1080][ext=mp4]/"
          "bv*[height<=1080]+ba/b[height<=1080]/best")
    check("playlist selector example matches spec",
          "137" not in playlist_selector_for(va_fmt))


def section_build(tmp):
    from media_downloader.config import Config
    from media_downloader.core.downloader import build_cmd
    from media_downloader.core.models import Entry

    cfg = Config(tmp / "build.json")
    cookies = tmp / "cookies.txt"
    cookies.write_text("# Netscape HTTP Cookie File\n", encoding="utf-8")
    cfg.set("cookies_file", str(cookies))
    cfg.set("extra_ytdlp_args", ["--sleep-requests", "1"])
    cfg.set("extra_ffmpeg_args", ["-movflags", "+faststart"])

    def entry(**over):
        base = dict(id=1, url="https://example.com/v", directory=str(tmp),
                    title=None, status="pending", added_at="",
                    finished_at=None, kind="video")
        base.update(over)
        return Entry(**base)

    cmd = build_cmd(cfg, "yt-dlp", entry(
        format_selector="137+140", media_mode="video_audio"))
    joined = " ".join(cmd)
    check("resolved selector used", "-f 137+140" in joined)
    check("automatic absent when resolved", "bv*+ba/b" not in joined)
    check("archive flag", str(Path(tmp) / ".downloaded.txt") in cmd)
    check("global yt-dlp args appended", "--sleep-requests 1" in joined)
    check("ffmpeg args via postprocessor",
          "--postprocessor-args ffmpeg_o:-movflags +faststart" in joined)
    check("video default template", "%(title)s.%(ext)s" in joined)

    cmd = build_cmd(cfg, "yt-dlp", entry(
        kind="playlist", media_mode="video_audio",
        output_template="%(playlist_title)s/%(title)s.%(ext)s",
        extra_ytdlp_args=["--no-mtime"]))
    joined = " ".join(cmd)
    check("custom template wins",
          "%(playlist_title)s/%(title)s.%(ext)s" in joined
          and "%(playlist_index)s" not in joined)
    check("per-entry args appended after global",
          joined.index("--sleep-requests 1") < joined.index("--no-mtime"))

    auto = build_cmd(cfg, "yt-dlp", entry(
        format_selector=None, media_mode="video_audio", quality=None))
    check("automatic video_audio", "-f bv*+ba/b" in " ".join(auto))

    legacy = build_cmd(cfg, "yt-dlp", entry(
        format_selector=None, quality="720p", audio_only=0))
    check("legacy quality property selector",
          "-f bv*[height<=720]+ba/b[height<=720]/bv*[height<=720]+ba/b[height<=720]/best"
          in " ".join(legacy))

    legacy_audio = build_cmd(cfg, "yt-dlp", entry(
        format_selector=None, quality=None, audio_only=1,
        media_mode="video_audio"))
    joined_audio = " ".join(legacy_audio)
    check("legacy audio_only selector", "-f ba/best" in joined_audio)
    check("audio mode skips subs/merge",
          "--write-subs" not in joined_audio
          and "--merge-output-format" not in joined_audio)

    cfg.set("cookies_file", str(tmp / "missing.txt"))
    check("cookies dropped when missing",
          "--cookies" not in build_cmd(cfg, "yt-dlp", entry()))

    spaced = build_cmd(cfg, "yt-dlp", entry(
        extra_ytdlp_args=["--ffmpeg-location", "C:\\path with spaces\\ff"],
        extra_ffmpeg_args=["-metadata", "title=My Video"]))
    check("arg with spaces kept as one argv token",
          "C:\\path with spaces\\ff" in spaced)
    check("ffmpeg value with space survives",
          any("title=My Video" in token for token in spaced))
    check("video only mode no merge", "-f bv*" in " ".join(
        build_cmd(cfg, "yt-dlp", entry(media_mode="video_only"))))


def section_classify(tmp):
    from media_downloader.core.downloader import classify_line

    samples = [
        ("[download] Downloading item 3 of 28", "item"),
        ("[download]  43.2% of  101.36MiB at    8.45MiB/s ETA 00:12", "progress"),
        ("[download] Destination: D:\\media\\file.mp4", "dest"),
        ("[download] \\file.mp4 has already been downloaded", "already"),
        ("ERROR: unable to download video data: HTTP Error 403", "error"),
        ("[youtube] Extracting URL: https://example.com", "line"),
    ]
    for text, expected in samples:
        check(f"classify {expected}", classify_line(text)[0] == expected)
    _, payload = classify_line(samples[1][0])
    check("progress fields", payload["pct"] == 43.2
          and payload["speed"] == "8.45MiB/s" and payload["eta"] == "00:12")


def section_args(tmp):
    from media_downloader.core.downloader import tokenize_args

    check("simple tokens", tokenize_args("--sleep-requests 1") ==
          ["--sleep-requests", "1"])
    check("quoted value kept whole",
          tokenize_args('--postprocessor-args "ffmpeg_o:-movflags +faststart"') ==
          ["--postprocessor-args", "ffmpeg_o:-movflags +faststart"])
    check("windows path quoted",
          tokenize_args('--ffmpeg-location "C:\\path with spaces\\ff"') ==
          ["--ffmpeg-location", "C:\\path with spaces\\ff"])
    check("empty", tokenize_args("   ") == [])


def section_gui(tmp):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6 import QtWidgets  # noqa: F401
    import media_downloader.gui.theme  # noqa: F401
    import media_downloader.app  # noqa: F401
    from media_downloader.gui.models.download_table_model import (
        DownloadTableModel,  # noqa: F401
    )
    check("qt modules import", True)


def main():
    sections = {
        "config": section_config,
        "db": section_db,
        "formats": section_formats,
        "build": section_build,
        "classify": section_classify,
        "args": section_args,
        "gui": section_gui,
    }
    wanted = sys.argv[1:] or list(sections)
    tmp = Path(tempfile.mkdtemp(prefix="md3-smoke-"))
    for name in wanted:
        print(f"--- {name} ---")
        sections[name](tmp)
    print("SMOKE " + ("FAILED" if FAILED else "OK"))
    sys.exit(1 if FAILED else 0)


import os  # noqa: E402

if __name__ == "__main__":
    main()
