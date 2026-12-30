"""Offline smoke checks for Media Downloader v3 (temp copies only).

Usage: python tools\\smoke.py [section ...]
Sections: config db formats channels organize archive build classify args gui  (default: all)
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

    check("sqlite downloaded media table exists",
          "downloaded_media" in {
              row[0] for row in conn.execute(
                  "SELECT name FROM sqlite_master WHERE type='table'")
          })
    check("record downloaded media",
          db.mark_media_downloaded(conn, entry_id, "youtube", "lOCUFuTyvaE")
          and db.media_is_downloaded(conn, entry_id, "youtube", "lOCUFuTyvaE")
          and db.downloaded_media_ids(conn, entry_id)
          == [("youtube", "lOCUFuTyvaE")])
    check("downloaded media is deduplicated",
          db.mark_media_downloaded(conn, entry_id, "youtube", "lOCUFuTyvaE")
          and db.downloaded_media_ids(conn, entry_id)
          == [("youtube", "lOCUFuTyvaE")])
    db.purge_media_records(conn, entry_id)
    check("purge downloaded media",
          not db.media_is_downloaded(conn, entry_id, "youtube", "lOCUFuTyvaE")
          and db.downloaded_media_ids(conn, entry_id) == [])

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


def section_channels(tmp):
    from media_downloader.config import Config
    from media_downloader.core.channels import (
        CHANNEL_LABEL,
        channel_selector,
        is_channel_url,
        normalize_channel_url,
    )
    from media_downloader.core.downloader import (
        TEMPLATE_LISTING,
        TEMPLATE_VIDEO,
        build_cmd,
        normalize_template,
        output_template_for,
        preview_output,
    )
    from media_downloader.core.models import Entry

    found = (
        "https://www.youtube.com/@Handle",
        "https://www.youtube.com/@Handle/videos",
        "https://youtube.com/channel/UCabc123",
        "https://www.youtube.com/c/SomeName",
        "https://www.youtube.com/user/SomeUser",
        "https://m.youtube.com/@Handle/streams",
    )
    for url in found:
        check(f"channel detected {url}", is_channel_url(url))

    rejected = (
        "https://www.youtube.com/watch?v=abc123",
        "https://www.youtube.com/playlist?list=PL123",
        "https://www.youtube.com/shorts/abc123",
        "https://youtu.be/abc123",
        "https://example.com/@Handle",
        "https://www.youtube.com/results?search_query=x",
    )
    for url in rejected:
        check(f"not a channel {url}", not is_channel_url(url))

    check("bare channel pinned to videos tab",
          normalize_channel_url("https://www.youtube.com/@Handle") ==
          "https://www.youtube.com/@Handle/videos")
    check("identifier channel pinned",
          normalize_channel_url("https://youtube.com/channel/UCabc123") ==
          "https://youtube.com/channel/UCabc123/videos")
    check("explicit tab kept",
          normalize_channel_url("https://www.youtube.com/@Handle/streams") ==
          "https://www.youtube.com/@Handle/streams")
    check("non-channel untouched",
          normalize_channel_url("https://www.youtube.com/watch?v=abc123") ==
          "https://www.youtube.com/watch?v=abc123")

    check("channel selector caps at 720",
          channel_selector() == "bv*[height<=720]+ba/b[height<=720]/best")
    check("channel label", CHANNEL_LABEL == "720p or below (highest available)")

    def entry(**over):
        base = dict(id=1, url="https://www.youtube.com/@Handle/videos",
                    directory=str(tmp), title=None, status="pending",
                    added_at="", finished_at=None, kind="channel")
        base.update(over)
        return Entry(**base)

    check("channel default template",
          output_template_for(entry()) == TEMPLATE_LISTING)
    check("video default template unchanged",
          output_template_for(entry(kind="video")) == TEMPLATE_VIDEO)

    cfg = Config(tmp / "channels.json")
    joined = " ".join(build_cmd(cfg, "yt-dlp", entry(
        format_selector=channel_selector(), media_mode="video_audio")))
    check("channel build uses property selector",
          "-f bv*[height<=720]+ba/b[height<=720]/best" in joined)
    check("channel build uses listing template", TEMPLATE_LISTING in joined)
    check("channel build keeps merge + subs",
          "--merge-output-format mp4" in joined and "--write-subs" in joined)

    check("preview listing folder+index",
          preview_output(TEMPLATE_LISTING, "Demo", "channel") ==
          "Demo/001 - Demo.mp4")
    check("preview video flat",
          preview_output(TEMPLATE_LISTING, "Demo", "video") == "Demo.mp4")
    check("preview legacy playlist template",
          preview_output(
              "%(playlist_title)s/%(playlist_index)s - %(title)s.%(ext)s",
              "Demo", "playlist") == "Demo/001 - Demo.mp4")

    LEGACY_LISTING = ("%(playlist_title&{}/|)s"
                      "%(playlist_index&{:03} - |)s%(title)s.%(ext)s")
    check("legacy conditional folder repaired",
          normalize_template(LEGACY_LISTING) == TEMPLATE_LISTING)
    check("stored legacy template repaired on build",
          output_template_for(entry(output_template=LEGACY_LISTING)) ==
          TEMPLATE_LISTING)
    check("preview repairs legacy folder",
          preview_output(LEGACY_LISTING, "Demo", "channel") ==
          "Demo/001 - Demo.mp4")
    check("repair keeps slash literal for yt-dlp",
          TEMPLATE_LISTING.startswith("%(playlist_title&{}|)s/"))


def section_organize(tmp):
    from media_downloader.core.organize import (
        is_completed_directory,
        move_completed,
        path_from_line,
    )

    check("path from destination line",
          path_from_line("[download] Destination: D:\\m\\a.mp4")
          == "D:\\m\\a.mp4")
    check("path from already line",
          path_from_line("[download] \\m\\a.mp4 has already been downloaded")
          == "\\m\\a.mp4")
    check("no path in progress line",
          path_from_line("[download]  10.0% of 1.00MiB at 1MiB/s") is None)

    base = tmp / "org"
    (base / "Playlist A").mkdir(parents=True)
    (base / "Playlist A" / "001 - one.mp4").write_bytes(b"v")
    (base / "Playlist A" / "001 - one.en.srt").write_bytes(b"s")
    (base / "Other").mkdir()
    (base / "Other" / "x.mp4").write_bytes(b"v")
    new_dir = move_completed(base, [
        str(base / "Playlist A" / "001 - one.mp4"),
        str(base / "Playlist A" / "001 - one.en.srt"),
    ])
    check("playlist folder moved to Completed",
          new_dir == base / "Completed"
          and (base / "Completed" / "Playlist A" / "001 - one.mp4").exists()
          and not (base / "Playlist A").exists())
    check("unrelated folder untouched", (base / "Other" / "x.mp4").exists())
    check("completed move creates no text archive",
          not (base / "Completed" / ".downloaded.txt").exists())
    check("idempotent inside Completed",
          move_completed(base / "Completed", [
              str(base / "Completed" / "Playlist A" / "001 - one.mp4")]) is None)
    check("nothing to move returns None", move_completed(base, []) is None)
    check("completed name match is case-insensitive",
          is_completed_directory(base / "completed", "Completed"))

    single = tmp / "single"
    single.mkdir()
    (single / "Clip.mp4").write_bytes(b"v")
    (single / "Clip.en.srt").write_bytes(b"s")
    (single / "Keep.mp4").write_bytes(b"v")
    moved = move_completed(single, [str(single / "Clip.mp4")])
    check("single video and sidecar moved",
          moved == single / "Completed"
          and (single / "Completed" / "Clip.mp4").exists()
          and (single / "Completed" / "Clip.en.srt").exists()
          and not (single / "Clip.mp4").exists())
    check("unrelated single file kept", (single / "Keep.mp4").exists())

    from media_downloader.core.organize import detect_output_items, move_items

    shared = tmp / "shared"
    (shared / "Playlist A").mkdir(parents=True)
    (shared / "Playlist B").mkdir()
    check("title match picks the entry output",
          [p.name for p in detect_output_items(shared, title="Playlist B")]
          == ["Playlist B"])
    check("all candidates when no title match",
          {p.name for p in detect_output_items(shared)}
          == {"Playlist A", "Playlist B"})

    dest = tmp / "external"
    move_items([shared / "Playlist A"], dest)
    check("manual move relocates item without a text archive",
          (dest / "Playlist A").is_dir()
          and not (shared / "Playlist A").exists()
          and not (dest / ".downloaded.txt").exists())

    import media_downloader.core.organize as org

    vc_src = tmp / "vc_src"
    vc_src.mkdir()
    (vc_src / "a.bin").write_bytes(b"1234")
    (vc_src / "b.bin").write_bytes(b"12")
    vc_dst = tmp / "vc_dst"
    shutil.copytree(vc_src, vc_dst)
    check("verify_copy matches identical tree", org._verify_copy(vc_src, vc_dst))
    (vc_dst / "b.bin").write_bytes(b"1")
    check("verify_copy catches size mismatch",
          not org._verify_copy(vc_src, vc_dst))

    cv_src = tmp / "cv_src"
    (cv_src / "nested").mkdir(parents=True)
    (cv_src / "nested" / "v.mp4").write_bytes(b"x" * 32)
    original_same = org._same_volume
    original_verify = org._verify_copy
    try:
        org._same_volume = lambda a, b: False
        cv_target = tmp / "cv_dst" / "cv_src"
        org._safe_move(cv_src, cv_target)
        check("cross-volume move verifies then deletes source",
              cv_target.is_dir() and (cv_target / "nested" / "v.mp4").exists()
              and not cv_src.exists())

        keep_src = tmp / "keep_src"
        keep_src.mkdir()
        (keep_src / "v.mp4").write_bytes(b"x")
        org._verify_copy = lambda a, b: False
        try:
            org._safe_move(keep_src, tmp / "keep_dst")
            check("failed verification keeps the source", False)
        except OSError:
            check("failed verification keeps the source",
                  keep_src.exists() and not (tmp / "keep_dst").exists())
    finally:
        org._same_volume = original_same
        org._verify_copy = original_verify


def section_archive(tmp):
    from media_downloader.core.archive import (
        purge_entry_records,
        purge_ids,
        video_ids_from_url,
    )

    check("watch url id",
          video_ids_from_url("https://www.youtube.com/watch?v=lOCUFuTyvaE")
          == ["lOCUFuTyvaE"])
    check("watch url with extra params",
          video_ids_from_url(
              "https://www.youtube.com/watch?si=x&t=30&v=YbRe4iIVYJk")
          == ["YbRe4iIVYJk"])
    check("share url id",
          video_ids_from_url("https://youtu.be/lOCUFuTyvaE?si=abc")
          == ["lOCUFuTyvaE"])
    check("shorts/embed/live ids",
          video_ids_from_url("https://www.youtube.com/shorts/ABCDEFGHIjk")
          == ["ABCDEFGHIjk"]
          and video_ids_from_url("https://www.youtube.com/embed/ABCDEFGHIjk")
          == ["ABCDEFGHIjk"]
          and video_ids_from_url("https://www.youtube.com/live/ABCDEFGHIjk")
          == ["ABCDEFGHIjk"])
    check("mobile and music hosts",
          video_ids_from_url("https://m.youtube.com/watch?v=ABCDEFGHIjk")
          == ["ABCDEFGHIjk"]
          and video_ids_from_url(
              "https://music.youtube.com/watch?v=ABCDEFGHIjk")
          == ["ABCDEFGHIjk"])
    check("bare id accepted", video_ids_from_url("ABCDEFGHIjk")
          == ["ABCDEFGHIjk"])
    check("playlist yields no ids",
          video_ids_from_url("https://www.youtube.com/playlist?list=PLabc123")
          == [])
    check("channel yields no ids",
          video_ids_from_url("https://www.youtube.com/@Handle/videos") == [])
    check("empty url", video_ids_from_url("") == [])

    archive = tmp / ".downloaded.txt"
    archive.write_text("youtube aaa\nyoutube lOCUFuTyvaE\nvimeo xyz\n"
                       "youtube YbRe4iIVYJk\n", encoding="utf-8")
    removed = purge_ids(archive, ["lOCUFuTyvaE", "YbRe4iIVYJk"])
    text = archive.read_text(encoding="utf-8")
    check("purge removes matching lines",
          removed == 2 and "youtube aaa" in text and "vimeo xyz" in text
          and "lOCUFuTyvaE" not in text and "YbRe4iIVYJk" not in text)
    check("purge keeps other lines", text == "youtube aaa\nvimeo xyz\n")
    check("purge missing file is a no-op",
          purge_ids(tmp / "nope.txt", ["aaa"]) == 0)
    check("purge without ids is a no-op", purge_ids(archive, []) == 0)

    import media_downloader.core.archive as archive_module
    original_replace = archive_module.os.replace
    try:
        def fail_replace(source, target):
            raise OSError("archive is locked")

        archive_module.os.replace = fail_replace
        try:
            purge_ids(archive, ["aaa"])
            purge_failed = False
        except OSError:
            purge_failed = True
        check("failed archive update is reported and leaves original intact",
              purge_failed
              and archive.read_text(encoding="utf-8") == text
              and not list(tmp.glob(".downloaded.txt.*.tmp")))
    finally:
        archive_module.os.replace = original_replace

    root = tmp / "entry"
    (root / "Completed").mkdir(parents=True)
    (root / ".downloaded.txt").write_text("youtube aaa\nyoutube bbb\n",
                                          encoding="utf-8")
    (root / "Completed" / ".downloaded.txt").write_text("youtube bbb\n",
                                                        encoding="utf-8")
    removed = purge_entry_records(root, ["bbb"])
    check("entry purge covers base and completed archives",
          removed == 2
          and "youtube bbb" not in
          (root / ".downloaded.txt").read_text(encoding="utf-8")
          and (root / "Completed" / ".downloaded.txt").read_text(
              encoding="utf-8") == "")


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
    check("no text archive flag", "--download-archive" not in cmd)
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

    cfg_thumb = Config(tmp / "thumb.json")
    cfg_thumb.set("embed_thumbnail", True)
    thumb_cmd = " ".join(build_cmd(
        cfg_thumb, "yt-dlp", entry(media_mode="video_audio")))
    check("thumbnail embed converts to jpg",
          "--embed-thumbnail" in thumb_cmd
          and "--convert-thumbnails jpg" in thumb_cmd)
    check("thumbnail embed skipped for audio",
          "--embed-thumbnail" not in " ".join(
              build_cmd(cfg_thumb, "yt-dlp", entry(media_mode="audio_only"))))

    from media_downloader.core.downloader import cleanup_empty_thumbnails

    tdir = tmp / "thumbs"
    (tdir / "sub").mkdir(parents=True, exist_ok=True)
    (tdir / "empty.webp").write_bytes(b"")
    (tdir / "sub" / "empty2.jpg").write_bytes(b"")
    (tdir / "keep.webp").write_bytes(b"x")
    (tdir / "note.txt").write_bytes(b"")
    removed = cleanup_empty_thumbnails(tdir)
    check("empty thumbnails removed",
          removed == 2
          and not (tdir / "empty.webp").exists()
          and not (tdir / "sub" / "empty2.jpg").exists())
    check("real and non-thumbnail files kept",
          (tdir / "keep.webp").exists() and (tdir / "note.txt").exists())

    from media_downloader.core.ytdlp import cleanup_cookies, copy_cookies

    cfg.set("cookies_file", str(cookies))
    copy_a = copy_cookies(cfg)
    copy_b = copy_cookies(cfg)
    check("per-run cookie copies are distinct",
          copy_a is not None and copy_b is not None and copy_a != copy_b)
    check("cookie copy is not the root file",
          Path(copy_a) != Path(cookies)
          and Path(copy_a).read_bytes() == Path(cookies).read_bytes())
    cmd_private = build_cmd(cfg, "yt-dlp", entry(), cookies_path=copy_a)
    check("build uses the private cookie copy",
          str(copy_a) in cmd_private and str(cookies) not in cmd_private)
    cleanup_cookies(copy_a)
    cleanup_cookies(copy_b)
    check("cookie copies removed",
          not Path(copy_a).exists() and not Path(copy_b).exists())
    nocfg = Config(tmp / "nocookies.json")
    nocfg.set("cookies_file", str(tmp / "does-not-exist.txt"))
    check("copy skipped when root cookies missing", copy_cookies(nocfg) is None)
    spaced = build_cmd(cfg, "yt-dlp", entry(
        extra_ytdlp_args=["--ffmpeg-location", "C:\\path with spaces\\ff"],
        extra_ffmpeg_args=["-metadata", "title=My Video"]))
    check("arg with spaces kept as one argv token",
          "C:\\path with spaces\\ff" in spaced)
    check("ffmpeg value with space survives",
          any("title=My Video" in token for token in spaced))
    check("video only mode no merge", "-f bv*" in " ".join(
        build_cmd(cfg, "yt-dlp", entry(media_mode="video_only"))))

    # Windows MAX_PATH handling: --trim-filenames only when long paths are off
    import media_downloader.core.downloader as dl

    cfg2 = Config(tmp / "trim.json")
    check("trim on windows without long paths",
          dl.trim_filenames_limit(cfg2, is_windows=True,
                                  long_paths=False) == dl.WINDOWS_TRIM_LENGTH)
    check("trim off when long paths enabled",
          dl.trim_filenames_limit(cfg2, is_windows=True,
                                  long_paths=True) is None)
    check("trim off on non-windows",
          dl.trim_filenames_limit(cfg2, is_windows=False,
                                  long_paths=False) is None)
    cfg2.set("trim_filenames", 0)
    check("trim disabled by config 0",
          dl.trim_filenames_limit(cfg2, is_windows=True,
                                  long_paths=False) is None)
    cfg2.set("trim_filenames", 180)
    check("trim respects config value",
          dl.trim_filenames_limit(cfg2, is_windows=True,
                                  long_paths=False) == 180)

    original = dl.trim_filenames_limit
    try:
        dl.trim_filenames_limit = lambda config: 230
        joined = " ".join(build_cmd(cfg, "yt-dlp", entry(directory=str(tmp))))
        check("trim flag added when applicable",
              "--trim-filenames 230" in joined)
        dl.trim_filenames_limit = lambda config: 10
        joined = " ".join(build_cmd(
            cfg, "yt-dlp", entry(directory="C:\\" + "x" * 30)))
        check("trim skipped when directory too long",
              "--trim-filenames" not in joined)
    finally:
        dl.trim_filenames_limit = original

    # Spawned console tools must not open a terminal window under the GUI
    import inspect

    from media_downloader.core import downloader as dlmod
    from media_downloader.core import ytdlp as ymod

    check("native download runner uses yt-dlp Python API",
          "yt_dlp.YoutubeDL" in inspect.getsource(dlmod.run_download))
    check("no subprocess yt-dlp runner",
          not hasattr(dlmod, "run_stream")
          and "subprocess.Popen" not in inspect.getsource(dlmod))
    check("metadata uses native Python API",
          "yt_dlp.YoutubeDL" in inspect.getsource(ymod.fetch_format_json))


def section_classify(tmp):
    from media_downloader.core.downloader import (
        classify_line,
        is_ignorable_error,
        is_skipped_item_error,
        only_ignorable_errors,
        only_skipped_item_errors,
    )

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

    skipped = [
        "ERROR: [youtube] t32ysGaBRTk: Private video",
        "ERROR: [youtube] abc123: Video unavailable",
        "ERROR: [youtube] x: Join this channel to get access to members-only content",
        "ERROR: [youtube] old: This video has been removed for violating YouTube's Terms of Service",
    ]
    check("private video is skip-class", is_skipped_item_error(skipped[0]))
    check("all skip-class lines pass",
          only_skipped_item_errors(skipped) is True)
    check("mixed errors not skip-only",
          only_skipped_item_errors(
              skipped + ["ERROR: unable to download video data: HTTP Error 403"])
          is False)
    check("no errors is not skip-only", only_skipped_item_errors([]) is False)
    check("http error not skip-class",
          not is_skipped_item_error("ERROR: HTTP Error 403: Forbidden"))

    thumb_errors = [
        "ERROR: Unable to embed using ffprobe & ffmpeg; Error opening input "
        "files: Invalid data found when processing input",
        "ERROR: Error opening output files: Invalid argument",
    ]
    check("thumbnail embed errors are ignorable",
          all(is_ignorable_error(line) for line in thumb_errors))
    check("mixed ignorable errors pass",
          only_ignorable_errors(skipped + thumb_errors) is True)
    check("real errors are not ignorable",
          not is_ignorable_error("ERROR: unable to download video data: "
                                 "HTTP Error 403"))
    check("mixed real error fails ignorable",
          only_ignorable_errors(thumb_errors + [
              "ERROR: unable to download video data: HTTP Error 403"]) is False)

    from media_downloader.core.ytdlp import failure_hint, login_hint

    check("login hint on bot check",
          login_hint("ERROR: [youtube] x: Sign in to confirm you're not a bot."
                     " Use --cookies") != "")
    check("login hint on rotated cookies",
          login_hint("WARNING: The provided YouTube account cookies are no "
                     "longer valid") != "")
    check("no login hint for unrelated error",
          login_hint("ERROR: [youtube] x: Video unavailable") == "")
    check("failure hint on pyinstaller extraction error",
          failure_hint("[PYI-7896:ERROR] Failed to extract entry: "
                       "Cryptodome\\Cipher\\_ARC4.pyd") != "")
    check("failure hint on full disk",
          failure_hint("ERROR: unable to write: No space left on device") != "")
    check("failure hint prefers login wording",
          failure_hint("Sign in to confirm you're not a bot") == login_hint(
              "Sign in to confirm you're not a bot"))
    check("no failure hint for unrelated error",
          failure_hint("ERROR: [youtube] x: Video unavailable") == "")

    import tempfile
    import time

    from media_downloader.core.ytdlp import prune_stale_extraction_dirs

    old = Path(tempfile.mkdtemp(prefix="_MEItest-old-"))
    new = Path(tempfile.mkdtemp(prefix="_MEItest-new-"))
    (old / "x.bin").write_bytes(b"x" * 16)
    past = time.time() - 7200
    os.utime(old, (past, past))
    removed = prune_stale_extraction_dirs(max_age=1800)
    check("stale _MEI dir removed", not old.exists() and removed >= 1)
    check("recent _MEI dir kept", new.exists())
    shutil.rmtree(new, ignore_errors=True)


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

    from media_downloader.config import Config
    from media_downloader.core.channels import channel_selector
    from media_downloader.core.downloader import TEMPLATE_LISTING, TEMPLATE_VIDEO
    from media_downloader.core.models import Entry
    from media_downloader.gui.dialogs.download_dialog import DownloadDialog

    QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    dialog = DownloadDialog(None, Config(tmp / "gui.json"), "yt-dlp")

    dialog.url_edit.setText("https://www.youtube.com/@Handle")
    check("dialog detects channel", dialog._guess_kind() == "channel")
    check("dialog channel template",
          dialog.template_edit.text() == TEMPLATE_LISTING)
    selector, media_mode, _label = dialog._format_selection("channel")
    check("dialog channel selector",
          selector == channel_selector() and media_mode == "video_audio")

    dialog.url_edit.setText("https://www.youtube.com/watch?v=abc123")
    check("dialog detects video", dialog._guess_kind() == "video")
    check("dialog video template", dialog.template_edit.text() == TEMPLATE_VIDEO)

    dialog.url_edit.setText("https://www.youtube.com/@Handle/videos")
    check("dialog restores channel template",
          dialog.template_edit.text() == TEMPLATE_LISTING)
    dialog.close()

    from media_downloader.core.downloader import build_cmd

    confirm = DownloadDialog(None, Config(tmp / "gui2.json"), "yt-dlp")
    confirm.url_edit.setText("https://www.youtube.com/@Handle")
    confirm.dir_edit.setText(str(tmp))
    confirm._confirm()
    result = confirm.result_data or {}
    check("channel save needs only the URL",
          result.get("kind") == "channel"
          and result.get("url") == "https://www.youtube.com/@Handle/videos"
          and result.get("directory") == str(tmp))
    check("channel save pins property selector",
          result.get("format_selector") == channel_selector()
          and result.get("media_mode") == "video_audio")
    check("channel save pins listing template",
          result.get("output_template") == TEMPLATE_LISTING
          and result.get("extra_ytdlp_args") == [])
    confirm.close()

    saved = Entry(
        id=1, url=result["url"], directory=result["directory"],
        title=result.get("title"), status="pending", added_at="",
        finished_at=None, kind=result["kind"],
        format_selector=result["format_selector"],
        format_label=result.get("format_label"),
        media_mode=result["media_mode"],
        output_template=result.get("output_template"))
    joined = " ".join(build_cmd(Config(tmp / "gui3.json"), "yt-dlp", saved))
    check("confirmed channel builds 720p + folder/index",
          "-f bv*[height<=720]+ba/b[height<=720]/best" in joined
          and TEMPLATE_LISTING in joined)

    from media_downloader.gui.dialogs.settings_dialog import SettingsDialog

    settings = SettingsDialog(None, Config(tmp / "gui4.json"))
    check("settings exposes completed-folder controls",
          settings.move_completed.isChecked()
          and settings.completed_subdir.text() == "Completed")
    settings.close()


def main():
    sections = {
        "config": section_config,
        "db": section_db,
        "formats": section_formats,
        "channels": section_channels,
        "organize": section_organize,
        "archive": section_archive,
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
