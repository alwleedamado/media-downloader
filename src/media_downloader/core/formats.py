"""Varia-style format normalization, labeling, and playlist-safe selectors.

All presentation logic for resolved formats lives here. Raw yt-dlp format
dicts are classified (video+audio / video-only / audio-only), synthetic
merged choices are synthesized for video-only streams, duplicates collapse,
and playlist selections persist property-based selectors instead of
first-item raw IDs.
"""

import re
from dataclasses import replace

from ..constants import GROUP_AUDIO_ONLY, GROUP_VIDEO_AUDIO, GROUP_VIDEO_ONLY
from .models import FormatResolution, ResolvedFormat

_HEIGHT_BY_WIDTH = (
    (7680, 4320), (3840, 2160), (2560, 1440), (1920, 1080), (1280, 720),
    (1024, 576), (854, 480), (640, 360), (426, 240), (320, 180),
)

_VIDEO_CODEC_FAMILIES = (
    ("av01", "AV1"), ("avc", "H.264"), ("h264", "H.264"),
    ("hevc", "H.265/HEVC"), ("h265", "H.265/HEVC"),
    ("vp09", "VP9"), ("vp9", "VP9"), ("vp8", "VP8"),
)
_AUDIO_CODEC_FAMILIES = (
    ("opus", "Opus"), ("mp4a", "AAC"), ("aac", "AAC"), ("vorbis", "Vorbis"),
    ("flac", "FLAC"), ("ec-3", "EAC-3"), ("ac-3", "AC-3"),
)


def _none_as_absent(value):
    if value is None:
        return None
    text = str(value).strip().lower()
    if not text or text == "none":
        return None
    return text


def _to_number(value):
    if isinstance(value, (int, float)):
        return value
    try:
        return float(str(value))
    except (TypeError, ValueError):
        return None


def _to_int(value):
    number = _to_number(value)
    return int(number) if number is not None else None


def _match_family(codec, table):
    codec = _none_as_absent(codec)
    if codec is None:
        return None
    for marker, friendly in table:
        if marker in codec:
            return friendly
    return None


def _raw_family(codec):
    codec = _none_as_absent(codec)
    if codec is None:
        return None
    return codec.split(".")[0].upper() or None


def _codec_family(codec, table):
    """Family within one table, falling back to the raw codec identifier."""
    return _match_family(codec, table) or _raw_family(codec)


def friendly_codec(codec):
    """Friendly codec family for a yt-dlp vcodec/acodec string."""
    return (_match_family(codec, _VIDEO_CODEC_FAMILIES)
            or _match_family(codec, _AUDIO_CODEC_FAMILIES)
            or _raw_family(codec))


def _classify(raw):
    vcodec = _none_as_absent(raw.get("vcodec"))
    acodec = _none_as_absent(raw.get("acodec"))
    has_video = vcodec is not None
    has_audio = acodec is not None
    if raw.get("vcodec") is None and raw.get("acodec") is None:
        if raw.get("height") or raw.get("width"):
            has_video, has_audio = True, False
        elif raw.get("abr") is not None or raw.get("asr") is not None:
            has_video, has_audio = False, True
    if has_video and has_audio:
        return GROUP_VIDEO_AUDIO
    if has_video:
        return GROUP_VIDEO_ONLY
    if has_audio:
        return GROUP_AUDIO_ONLY
    return None


def _height_label(height, width):
    if height:
        return f"{int(height)}p"
    if width:
        for from_width, to_height in _HEIGHT_BY_WIDTH:
            if abs(width - from_width) <= max(24, from_width // 32):
                return f"{to_height}p"
        return f"{width}w"
    return None


def _container(ext):
    ext = _none_as_absent(ext)
    return ext.upper() if ext else None


def friendly_size(n=None, approx=None):
    """Human size from exact or approximate bytes; None when unknown."""
    value = n if n else approx
    if not value:
        return None
    text = _human_bytes(value)
    if text is None:
        return None
    return ("~" if n is None else "") + text


def _human_bytes(value):
    value = float(value)
    for unit, scale in (("GB", 1000.0 ** 3), ("MB", 1000.0 ** 2), ("kB", 1000.0)):
        if value >= scale:
            number = value / scale
            if unit == "kB":
                return f"{number:.0f} kB"
            text = f"{number:.2f}".rstrip("0").rstrip(".")
            return f"{text} {unit}"
    return f"{value:.0f} B"


def _kbps(abr):
    abr = _to_number(abr)
    if not abr:
        return None
    return f"{abr:.0f} kbps"


def _fps(fps):
    fps = _to_number(fps)
    if not fps:
        return None
    if abs(fps - round(fps)) < 0.05:
        fps = round(fps)
        if fps <= 1:
            return None
        return f"{fps} fps"
    return f"{fps:.1f} fps"


def _video_parts(fmt):
    parts = []
    height = _height_label(fmt.height, fmt.width)
    if height:
        parts.append(height)
    if fmt.ext:
        parts.append(fmt.ext.upper())
    vcodec = _codec_family(fmt.vcodec, _VIDEO_CODEC_FAMILIES)
    if vcodec:
        parts.append(vcodec)
    fps = _fps(fmt.fps)
    if fps:
        parts.append(fps)
    size = friendly_size(fmt.filesize, fmt.filesize_approx)
    if size:
        parts.append(size)
    return parts


def _audio_parts(fmt):
    parts = []
    if fmt.ext:
        parts.append(fmt.ext.upper())
    acodec = _codec_family(fmt.acodec, _AUDIO_CODEC_FAMILIES)
    if acodec:
        parts.append(acodec)
    kbps = _kbps(fmt.abr or fmt.tbr)
    if kbps:
        parts.append(kbps)
    size = friendly_size(fmt.filesize, fmt.filesize_approx)
    if size:
        parts.append(size)
    return parts


def friendly_format_label(fmt):
    """Human label: `1080p \xb7 MP4 \xb7 H.264 \xb7 30 fps \xb7 ~412 MB` etc."""
    parts = _audio_parts(fmt) if fmt.group == GROUP_AUDIO_ONLY \
        else _video_parts(fmt)
    return " \xb7 ".join(parts) if parts else (fmt.selector or "Automatic")


def _format_sort_key(fmt):
    size = fmt.size_bytes or 0
    if fmt.group == GROUP_AUDIO_ONLY:
        return (fmt.abr or fmt.tbr or 0.0, size)
    return (fmt.height or 0, fmt.fps or 0.0, fmt.tbr or 0.0, size)


def _quality_tier(fmt):
    size = fmt.size_bytes or 0
    if fmt.group == GROUP_AUDIO_ONLY:
        return (fmt.abr or fmt.tbr or 0)
    return (fmt.height or 0, fmt.fps or 0.0, fmt.tbr or 0.0, size)


def _as_resolved(raw, group):
    return ResolvedFormat(
        selector=str(raw.get("format_id") or ""),
        label="",
        group=group,
        format_id=_none_as_absent(raw.get("format_id")),
        ext=_none_as_absent(raw.get("ext")),
        width=_to_int(raw.get("width")),
        height=_to_int(raw.get("height")),
        fps=_to_number(raw.get("fps")),
        vcodec=_none_as_absent(raw.get("vcodec")),
        acodec=_none_as_absent(raw.get("acodec")),
        abr=_to_number(raw.get("abr")),
        tbr=_to_number(raw.get("tbr")),
        filesize=_to_int(raw.get("filesize")),
        filesize_approx=_to_int(raw.get("filesize_approx")),
    )


def _dedupe(formats):
    """Collapse user-facing duplicates, keeping the stronger candidate."""
    best = {}
    for fmt in formats:
        if not fmt.format_id:
            continue
        if fmt.group == GROUP_AUDIO_ONLY:
            key = (fmt.ext or "", _codec_family(fmt.acodec, _AUDIO_CODEC_FAMILIES))
        else:
            fps_bucket = round(fmt.fps or 0.0)
            key = (fmt.height or 0, fps_bucket, fmt.ext or "",
                   _codec_family(fmt.vcodec, _VIDEO_CODEC_FAMILIES),
                   fmt.group)
        current = best.get(key)
        if current is None or _quality_tier(fmt) > _quality_tier(current):
            best[key] = fmt
    return list(best.values())


def _preferred_audio(audio_formats, video_ext):
    if not audio_formats:
        return None
    preferred_ext = {"mp4": ("m4a", "mp4"), "webm": ("webm",)}.get(
        video_ext or "", ())
    compatible = [a for a in audio_formats if a.ext in preferred_ext]
    pool = compatible or audio_formats
    return max(pool, key=_quality_tier)


def _synthesize_merges(video_only, audio_formats):
    """Video+Audio merged choices from useful video-only formats."""
    merged = []
    families = {}
    for fmt in video_only:
        ext = fmt.ext or ""
        key = (fmt.height or 0, "webm" if "webm" in ext else "avc")
        families.setdefault(key, []).append(fmt)
    for (height, family), candidates in families.items():
        best = max(candidates, key=_quality_tier)
        audio = _preferred_audio(audio_formats, best.ext)
        if audio is None:
            continue
        size = None
        approx = None
        if best.filesize and audio.filesize:
            size = best.filesize + audio.filesize
        else:
            approx = (best.size_bytes or 0) + (audio.size_bytes or 0) or None
        merged.append(ResolvedFormat(
            selector=f"{best.format_id}+{audio.format_id}",
            label="",
            group=GROUP_VIDEO_AUDIO,
            format_id=f"{best.format_id}+{audio.format_id}",
            ext=best.ext,
            width=best.width,
            height=best.height,
            fps=best.fps,
            vcodec=best.vcodec,
            acodec=audio.acodec,
            abr=audio.abr,
            tbr=best.tbr,
            filesize=size,
            filesize_approx=approx,
            is_synthetic_merge=True,
        ))
    return merged


def resolve_formats(raw, kind):
    """Build a FormatResolution from a raw yt-dlp JSON entry dict."""
    entry = raw if isinstance(raw.get("formats"), list) and raw["formats"] \
        else None
    representative_url = None
    if entry is None:
        for candidate in raw.get("entries") or []:
            if isinstance(candidate, dict) and candidate.get("formats"):
                entry = candidate
                break
            if isinstance(candidate, dict) and candidate.get("url"):
                representative_url = representative_url or candidate.get("url")
    if entry is None:
        raise ValueError("no formats available in resolved metadata")

    raw_formats = [f for f in entry["formats"] if isinstance(f, dict)]
    progressive, video_only, audio_only = [], [], []
    for item in raw_formats:
        group = _classify(item)
        if group is None or not item.get("format_id"):
            continue
        fmt = _as_resolved(item, group)
        if group == GROUP_VIDEO_AUDIO:
            progressive.append(fmt)
        elif group == GROUP_VIDEO_ONLY:
            video_only.append(fmt)
        else:
            audio_only.append(fmt)

    audio_only = _dedupe(audio_only)
    video_only = _dedupe(video_only)
    merged = _synthesize_merges(video_only, audio_only)
    progressive = [p for p in _dedupe(progressive)]

    combined = _dedupe(merged + progressive)
    combined = sorted(combined, key=_format_sort_key, reverse=True)
    video_only = sorted(video_only, key=_format_sort_key, reverse=True)
    audio_only = sorted(audio_only, key=_format_sort_key, reverse=True)

    combined = [replace(fmt, label=friendly_format_label(fmt))
                for fmt in combined]
    video_only = [replace(fmt, label=friendly_format_label(fmt))
                  for fmt in video_only]
    audio_only = [replace(fmt, label=friendly_format_label(fmt))
                  for fmt in audio_only]

    formats = combined + video_only + audio_only
    extractor = str(raw.get("extractor_key") or raw.get("extractor") or "").strip()
    return FormatResolution(
        title=str(raw.get("title") or entry.get("title") or ""),
        kind=kind,
        formats=formats,
        duration=_to_number(raw.get("duration") or entry.get("duration")),
        extractor=extractor or None,
        representative_entry_url=(
            entry.get("webpage_url") or entry.get("url") or representative_url),
    )


def playlist_selector_for(fmt):
    """Property-based fallback selector for playlists (no raw item IDs)."""
    ext = (fmt.ext or "").lower()
    height = fmt.height or 0
    if fmt.group == GROUP_AUDIO_ONLY:
        if ext:
            return f"ba[ext={ext}]/ba/best"
        return "ba/best"
    if fmt.group == GROUP_VIDEO_ONLY:
        if height and ext:
            return f"bv*[height<={height}][ext={ext}]/bv*[height<={height}]/bv"
        if height:
            return f"bv*[height<={height}]/bv"
        return "bv*"
    if height and ext:
        return (
            f"bv*[height<={height}][ext={ext}]+ba/"
            f"b[height<={height}][ext={ext}]/"
            f"bv*[height<={height}]+ba/"
            f"b[height<={height}]/best"
        )
    if height:
        return (
            f"bv*[height<={height}]+ba/"
            f"b[height<={height}]/"
            f"bv*[height<={height}]+ba/"
            f"b[height<={height}]/best"
        )
    return "bv*+ba/b/best"


def legacy_automatic_selector(quality=None, audio_only=0):
    """Automatic selector for legacy v2 rows based on quality/audio_only."""
    if audio_only:
        return "ba/best"
    if quality and re.fullmatch(r"\d{3,4}p", quality or ""):
        height = quality[:-1]
        return (
            f"bv*[height<={height}]+ba/"
            f"b[height<={height}]/"
            f"bv*[height<={height}]+ba/"
            f"b[height<={height}]/best"
        )
    return None


def automatic_selector(media_mode):
    """Best-available selector for a media mode."""
    if media_mode == "audio_only":
        return "ba/best"
    if media_mode == "video_only":
        return "bv*"
    return "bv*+ba/b"
