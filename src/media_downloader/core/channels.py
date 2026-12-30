"""Channel URL recognition and channel download defaults.

A channel is a listing page (YouTube `@handle`, `/channel/UC…`, `/c/…`,
`/user/…`) rather than a single video or a concrete playlist. Channels carry
an item-independent format selector and the listing output template, so adding
one only requires the channel URL.
"""

from urllib.parse import urlsplit, urlunsplit

CHANNEL_MAX_HEIGHT = 720
CHANNEL_LABEL = "720p or below (highest available)"

_YOUTUBE_ROOT = "youtube.com"
_IDENTIFIER_ROOTS = ("channel", "c", "user")
_TABS = {
    "videos", "shorts", "streams", "live", "playlists",
    "podcasts", "featured", "community", "channels", "about",
}


def _segments(url):
    parsed = urlsplit(url if "://" in url else "https://" + url)
    host = (parsed.hostname or "").lower()
    if host != _YOUTUBE_ROOT and not host.endswith("." + _YOUTUBE_ROOT):
        return None, []
    return parsed, [part for part in parsed.path.split("/") if part]


def is_channel_url(url):
    """True for a YouTube channel listing URL (not a video or playlist)."""
    parsed, parts = _segments(url or "")
    if parsed is None or not parts:
        return False
    if parts[0].startswith("@"):
        return True
    return parts[0] in _IDENTIFIER_ROOTS and len(parts) >= 2


def _tab(parts):
    """Explicit tab segment after the channel identifier, if any."""
    if not parts:
        return None
    if parts[0].startswith("@"):
        return parts[1] if len(parts) > 1 else None
    if parts[0] in _IDENTIFIER_ROOTS:
        return parts[2] if len(parts) > 2 else None
    return None


def normalize_channel_url(url):
    """Pin a channel URL to an explicit tab so runs are deterministic.

    Non-channel URLs are returned unchanged. Channel URLs without a tab get
    `/videos`, which also keeps the stored URL deduplicated across the bare
    and explicit forms.
    """
    parsed, parts = _segments(url or "")
    if parsed is None or not is_channel_url(url):
        return url
    if _tab(parts) in _TABS:
        return url
    path = parsed.path.rstrip("/") + "/videos"
    return urlunsplit((parsed.scheme, parsed.netloc, path,
                       parsed.query, parsed.fragment))


def channel_selector(max_height=CHANNEL_MAX_HEIGHT):
    """Best video at or below `max_height`, for every item in a channel.

    Never a raw first-item format id: channel entries reuse this for all
    videos, so it stays property-based.
    """
    return (f"bv*[height<={max_height}]+ba/"
            f"b[height<={max_height}]/"
            f"best")
