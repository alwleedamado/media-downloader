# Technical Specification — Media Downloader v3.0 Qt Rewrite

Companion to `SRS.md`. This document defines target modules, interfaces, data flow, Qt threading rules, format resolution, command construction, and migration behavior for the approved rewrite.

---

## 1. Architecture

```text
run.py ──► media_downloader.app.main()
                │
                ├── config.py             Config (JSON + migration/default merge)
                ├── core/ytdlp.py         executable discovery + metadata/JSON calls
                ├── core/formats.py       normalize/label resolved formats
                ├── core/db.py            main-thread SQLite connection
                ├── core/downloader.py    build_cmd / classify_line / run_stream / kill_tree
                │
                └── gui/application.py    QApplication + theme setup
                        │
                        └── gui/main_window.py   MainWindow
                                ├── QTableView / DownloadTableModel
                                ├── delegates (progress/status)
                                ├── Add/Edit dialog
                                ├── Settings dialog
                                ├── per-job Output dialog
                                ├── ActiveJobs panel
                                └── worker objects + Qt signals
```

Dependency rule:

```text
gui → core → config/constants
```

`core` must not import PySide6. Qt types/signals stay in `gui`.

SQLite remains owned by the GUI/main thread. Worker threads never use the live connection.

---

## 2. Module Specifications

### 2.1 `constants.py`

```python
APP_ROOT = Path(__file__).resolve().parents[2]
DB_PATH = APP_ROOT / "yt_playlists.db"
CONFIG_PATH = APP_ROOT / "config.json"

YT_DLP_NAMES = ("yt-dlp.exe", "yt-dlp")
AUDIO_FORMATS = ("m4a", "mp3", "opus", "flac", "wav")

PENDING = "pending"
DOWNLOADING = "downloading"
PAUSED = "paused"
DONE = "done"
ERROR = "error"
ALL_STATUSES = (PENDING, DOWNLOADING, PAUSED, ERROR, DONE)

MEDIA_VIDEO_AUDIO = "video_audio"
MEDIA_VIDEO_ONLY = "video_only"
MEDIA_AUDIO_ONLY = "audio_only"
MEDIA_MODES = (MEDIA_VIDEO_AUDIO, MEDIA_VIDEO_ONLY, MEDIA_AUDIO_ONLY)
```

The old fixed `QUALITIES = (...)` constant is removed from the Qt path. Format choices come from resolution results.

UI display mapping:

```python
DISPLAY_STATUS = {
    PENDING: "-",
    DOWNLOADING: "Downloading",
    PAUSED: "Paused",
    DONE: "Completed",
    ERROR: "-",
}
```

Error remains an internal state and is indicated separately in the table.

---

### 2.2 `config.py`

```python
class Config:
    def __init__(self, path=CONFIG_PATH): ...
    def load(self) -> None: ...
    def save(self) -> None: ...
    def get(self, key): ...
    def set(self, key, value, save=True): ...
```

Target defaults are the SRS §7 keys:

```python
DEFAULTS = {
    "ytdlp_path": "",
    "default_directory": "",
    "cookies_file": "%USERPROFILE%/Downloads/cookies.txt",
    "cookies_from_browser": "",
    "write_subs": True,
    "sub_langs": "en.*,en-orig",
    "embed_metadata": True,
    "embed_thumbnail": False,
    "limit_rate": "",
    "concurrent_fragments": 4,
    "max_concurrent_downloads": 3,
    "extra_ytdlp_args": [],
    "extra_ffmpeg_args": [],
    "theme": "system",
    "window": "1100x720",
    "table_columns": {},
}
```

Compatibility behavior:

- Existing `extra_args` is treated as legacy global yt-dlp args if `extra_ytdlp_args` is absent.
- Existing `quality` and `audio_only` may be read during v2→v3 compatibility conversion but are not written as authoritative v3 settings.
- Unknown keys are preserved when practical so hand-edited configuration is not destructively rewritten.
- Lists are stored as JSON arrays, not whitespace-joined strings.

`table_columns` stores display order, width, and visibility keyed by stable column IDs.

---

### 2.3 `core/models.py`

```python
@dataclass
class Entry:
    id: int
    url: str
    directory: str
    title: str | None
    status: str
    added_at: str
    finished_at: str | None

    kind: str = "playlist"          # "video" | "playlist" | "channel"

    # v2 compatibility fields (still readable)
    quality: str | None = None
    audio_only: int = 0

    # v3 authoritative format/output fields
    format_selector: str | None = None
    format_label: str | None = None
    media_mode: str = "video_audio"
    output_template: str | None = None
    extra_ytdlp_args: list[str] = field(default_factory=list)
    extra_ffmpeg_args: list[str] = field(default_factory=list)

    last_error: str | None = None
    attempts: int = 0

    @classmethod
    def from_row(cls, row: sqlite3.Row) -> "Entry": ...

    @property
    def display_title(self) -> str: ...

    @property
    def display_status(self) -> str: ...

    @property
    def has_error(self) -> bool:
        return self.status == ERROR
```

Structured list fields are decoded from DB JSON text. Invalid JSON falls back to `[]` without crashing startup.

Resolved format model:

```python
@dataclass(frozen=True)
class ResolvedFormat:
    selector: str
    label: str
    group: str              # video_audio | video_only | audio_only
    format_id: str | None
    ext: str | None
    width: int | None
    height: int | None
    fps: float | None
    vcodec: str | None
    acodec: str | None
    abr: float | None
    tbr: float | None
    filesize: int | None
    filesize_approx: int | None
    is_synthetic_merge: bool = False
```

Resolution result:

```python
@dataclass
class FormatResolution:
    title: str
    kind: str
    formats: list[ResolvedFormat]
    duration: float | None = None
    extractor: str | None = None
    representative_entry_url: str | None = None
```

---

### 2.4 `core/db.py`

Connection policy is unchanged: one `sqlite3.Connection` owned by the GUI/main thread; worker threads emit results to it indirectly.

Public API:

```python
connect(path=DB_PATH) -> sqlite3.Connection
recover_stuck(conn) -> None
list_entries(conn) -> list[Entry]
get_entry(conn, entry_id) -> Entry | None

add_entry(
    conn,
    url,
    directory,
    *,
    kind="playlist",
    title=None,
    format_selector=None,
    format_label=None,
    media_mode="video_audio",
    output_template=None,
    extra_ytdlp_args=None,
    extra_ffmpeg_args=None,
) -> int | None

update_entry(conn, entry_id, **fields) -> None
set_status(conn, entry_id, status, error=None) -> None
increment_attempts(conn, entry_id) -> None
delete_entry(conn, entry_id) -> None
```

Allowed v3 update fields include:

```text
url
directory
title
kind
format_selector
format_label
media_mode
output_template
extra_ytdlp_args
extra_ffmpeg_args
```

Existing v2 fields remain accepted only for compatibility/migration code paths.

Additive migrations:

```sql
ALTER TABLE downloads ADD COLUMN format_selector    TEXT;
ALTER TABLE downloads ADD COLUMN format_label       TEXT;
ALTER TABLE downloads ADD COLUMN media_mode         TEXT NOT NULL DEFAULT 'video_audio';
ALTER TABLE downloads ADD COLUMN output_template    TEXT;
ALTER TABLE downloads ADD COLUMN extra_ytdlp_args   TEXT;
ALTER TABLE downloads ADD COLUMN extra_ffmpeg_args  TEXT;
```

Never remove `quality` or `audio_only`.

Status behavior:

- start path → `downloading`, increment attempts;
- success rc 0/101 → `done`, stamp `finished_at`;
- rc 1 where every reported error is ignorable — an unavailable-item skip
  (private, members-only, removed) or a thumbnail-embed failure
  (`only_ignorable_errors`) → `done`; yt-dlp exits 1 for ignored errors, it
  no longer returns 101;
- user pause/stop → `paused`;
- other rc → `error`, store last error;
- marking pending/done clears `last_error` unless explicitly preserving diagnostic history.

---

### 2.5 `core/ytdlp.py`

```python
find_ytdlp(config) -> str
cookies_file(config) -> Path | None
copy_cookies(config) -> Path | None
cleanup_cookies(path) -> None
fetch_meta(config, ytdlp, url, timeout=120) -> tuple[str, str]
fetch_format_json(config, ytdlp, url, timeout=120) -> dict
```

#### Cookies are per run

yt-dlp rewrites the cookie jar it is given while it runs. Two concurrent
jobs sharing one `cookies.txt` can interleave writes and corrupt it, so the
root file is never passed to a process directly:

- `copy_cookies` makes a private copy under
  `<temp>/media-downloader-cookies/cookies-<pid>-<uuid>.txt` and returns it;
  `cleanup_cookies` deletes it when the run ends (also on failure/timeout).
- The download job (`main_window._job_main`) makes one copy per entry and
  passes it to `build_cmd(..., cookies_path=...)`.
- Metadata/format calls (`_run`) make a copy per invocation.
- Leftover copies older than `COOKIE_COPY_TTL` (24 h) are pruned lazily.
- `build_cmd` and `_auth_flags` still take `cookies_path=None` for previews,
  which then show the configured root path; no process uses it.

When yt-dlp reports a cookie/login problem — "sign in to confirm you're not a
bot", "cookies are no longer valid", a failed browser cookie-database copy —
`login_hint(text)` returns an actionable message. The job runner puts it in
the error flash and the output buffer, and the Add/Edit dialog appends it to
the format-resolution failure, so an expired jar points at the fix instead of
showing only the raw yt-dlp error.

#### yt-dlp extraction temp

yt-dlp is a PyInstaller one-file exe; it unpacks itself into
`%TEMP%/_MEI<...>` and only removes that on a clean exit. The app kills the
process tree on pause/stop, so those dirs accumulate until the disk fills and
the next run fails with `Failed to extract ... _chacha20.pyd` (exit
`4294967295`).

`prune_stale_extraction_dirs(max_age=1800)` removes `_MEI*` dirs from
`%TEMP%` and is called once at startup (`app.py`) — only there, never while a
job of this process runs, so a long download's extraction dir is never pulled
out from under it. Recent dirs (and, when the name is numeric, dirs whose PID
is alive) are kept.

Jobs also warn when the destination drive has less than `LOW_SPACE_BYTES`
(200 MB) free, since a full disk breaks extraction and downloads alike.

`find_ytdlp` order remains:

1. `config["ytdlp_path"]`
2. app root
3. app root parent (`C:\bin`)
4. `PATH`

`fetch_meta` may retain the lightweight flat metadata call for fast title/kind preview.

`fetch_format_json` performs a non-flat structured JSON query sufficient to retrieve formats for a single video or one representative playlist item. Target command shape:

```text
yt-dlp --dump-single-json --playlist-items 1 --no-warnings <cookie flags> <url>
```

Parsing rule:

- single video: use top-level object and `formats`;
- playlist: use first resolved entry containing a `formats` array;
- if a playlist JSON response lacks fully resolved entry formats, perform one follow-up JSON call for the representative entry URL;
- timeout/failure returns a controlled error to the GUI; Add remains possible using Automatic.

No network call occurs on the GUI thread.

---

### 2.6 `core/formats.py`

This module owns all Varia-style presentation logic and playlist-safe selector construction.

Public API:

```python
resolve_formats(raw: dict, kind: str) -> FormatResolution
friendly_codec(codec: str | None) -> str | None
friendly_size(n: int | None, approx: int | None = None) -> str | None
friendly_format_label(fmt: ResolvedFormat) -> str
playlist_selector_for(fmt: ResolvedFormat) -> str
```

#### 2.6.1 Raw classification

Treat yt-dlp's `"none"` codec marker as absent.

```text
vcodec present + acodec present  → progressive Video + Audio
vcodec present + acodec absent   → Video only
vcodec absent  + acodec present  → Audio only
neither                          → ignore
```

#### 2.6.2 Synthetic Video + Audio choices

Modern sites often expose high-resolution video-only streams plus separate audio. To avoid forcing users to understand this distinction, synthesize merged `Video + Audio` options from useful video-only formats plus a preferred compatible audio format.

Rules:

- Do not create every combinatorial video/audio pair.
- For each useful video quality/container family, select one preferred audio stream.
- Prefer compatible containers/codecs where this improves merge reliability; otherwise yt-dlp/ffmpeg may remux.
- Synthetic selector example: `<video_format_id>+<audio_format_id>`.
- Mark with `is_synthetic_merge=True`.

Progressive combined streams remain valid `Video + Audio` options.

#### 2.6.3 De-duplication and ordering

Within each group, collapse obviously duplicate user-facing choices while keeping the better candidate according to practical quality metadata.

Display order:

1. `Automatic / Best available`
2. `Video + Audio`
3. `Video only`
4. `Audio only`

Video options sort primarily by height descending, then FPS, then bitrate/size. Audio options sort primarily by bitrate descending.

Do not invent missing filesize/bitrate values.

#### 2.6.4 Friendly labels

Examples:

```text
2160p · MP4 · AV1 · 60 fps · ~1.84 GB
1080p · MP4 · H.264 · 30 fps · ~412 MB
M4A · AAC · 129 kbps · ~11 MB
WEBM · Opus · 145 kbps · ~12 MB
```

Raw `format_id` belongs in tooltip/details, not the main label.

#### 2.6.5 Playlist selector construction

A playlist menu is built from a representative item, but raw IDs must not be persisted as if globally valid.

For a representative selected video option with known height `H` and extension `EXT`, build a resilient preference selector. Example intent:

```text
best video <= H, preferably EXT + suitable audio
/ combined media <= H, preferably EXT
/ best video <= H + best audio
/ best <= H
/ best
```

Implementation may produce an expression such as:

```text
bv*[height<=1080][ext=mp4]+ba/b[height<=1080][ext=mp4]/bv*[height<=1080]+ba/b[height<=1080]/best
```

For audio-only playlist choice with preferred extension:

```text
ba[ext=m4a]/ba/best
```

For video-only playlist choice:

```text
bv*[height<=H][ext=EXT]/bv*[height<=H]/bv
```

The exact expression may evolve with tests, but the contract is property-based fallback, not first-item raw IDs.

---

### 2.7 `core/downloader.py`

Public API:

```python
build_cmd(config, ytdlp, entry: Entry) -> list[str]
classify_line(line) -> tuple[str, object]
run_stream(cmd, on_event, proc_holder: dict) -> tuple[int, str]
kill_tree(proc) -> None
```

`build_cmd` order:

1. executable/wrapper invocation;
2. base yt-dlp flags;
3. cookies/browser flags;
4. archive path;
5. selected format/media-mode flags;
6. subtitles/metadata/thumbnail/rate/fragments;
7. output template;
8. global extra yt-dlp args;
9. per-entry extra yt-dlp args;
10. ffmpeg/postprocessor args;
11. URL.

#### Format contract

```python
if entry.format_selector:
    cmd += ["-f", entry.format_selector]
else:
    cmd += automatic_selector(entry.media_mode)
```

For old v2 rows with no v3 selector:

- derive an automatic selector from legacy `quality` / `audio_only` if present;
- do not require the user to edit every old row before resuming.

#### Output template contract

```python
TEMPLATE_VIDEO = "%(title)s.%(ext)s"
TEMPLATE_LISTING = ("%(playlist_title&{}|)s/"
                    "%(playlist_index&{:03} - |)s%(title)s.%(ext)s")

if entry.output_template:
    template = normalize_template(entry.output_template)
elif entry.kind == "video":
    template = TEMPLATE_VIDEO
else:                          # playlist | channel
    template = TEMPLATE_LISTING
```

The listing conditional emits the folder and index prefix only when
`playlist_title` / `playlist_index` exist, and zero-pads the index so `010`
sorts after `009`.

The trailing `/` after `%(playlist_title&{}|)s` **must stay outside the
field**. yt-dlp only splits directories on literal `/` characters in the
template; a `/` inside a conditional replacement (`&{}/`) is treated as part
of the field value and sanitized into the next path segment, so the playlist
folder is never created. `normalize_template` repairs saved rows and custom
templates that still use the old `%(playlist_title&{}/|)s` form.

#### Windows path length

Without the Windows long-path setting (`LongPathsEnabled`, off by default)
paths over 260 characters fail with `[Errno 2]` "unable to open for writing"
on the temporary `.part` / `.srt.part` names, even when the shorter final
names fit. Channel folders plus long titles reach that routinely.

`build_cmd` therefore appends `--trim-filenames <n>` when running on Windows
with long paths disabled. `trim_filenames_limit` returns:

- `None` on non-Windows, when `LongPathsEnabled` is set, or when the
  `trim_filenames` config key is `0`/invalid;
- otherwise the configured length (default `230`).

`--trim-filenames` truncates the whole rendered path from the start, so the
flag is only added when `len(entry.directory) + 1 < limit`, i.e. when the
target directory itself survives untouched. Enabling `LongPathsEnabled`
removes the need for trimming; `yt-dlp.exe` is already `longPathAware`.

#### Extra yt-dlp args

Arguments are stored as arrays and appended as argv tokens. Global and per-entry lists normally concatenate. If the entry has an explicit override flag in the future schema/config, global args are omitted for that entry.

#### Extra ffmpeg args

They are passed through yt-dlp's postprocessor/ffmpeg argument mechanism. Do not concatenate them into the executable shell string.

A helper may be used:

```python
append_ffmpeg_args(cmd, args: list[str]) -> None
```

The final implementation must verify quoting with spaces/Windows paths in smoke tests.

#### Output parsing

`classify_line` retains existing events and may add normalized fields:

```text
item       → (n, total)
progress   → {pct, size, speed, eta}
dest       → path
already    → text
error      → text
line       → text
```

`run_stream` keeps stdout/stderr merged, text UTF-8, `errors="replace"`, line buffering, and stores `proc_holder["proc"]` while active.

Every console subprocess — `run_stream`, `ytdlp._run`, and `kill_tree` — is
spawned with `creationflags=subprocess_creationflags()` (`CREATE_NO_WINDOW`
on Windows). The GUI runs under `pythonw.exe` with no console, so without the
flag each yt-dlp/taskkill process would open its own visible terminal window.
yt-dlp hides its own ffmpeg children via `STARTUPINFO`/`SW_HIDE`.

Success codes remain `0` and `101`. Additionally, exit code `1` counts as
success when every `ERROR:` line collected during the run is ignorable
(`only_ignorable_errors`): either an unavailable-item message
(`SKIPPED_ITEM_RE`: private video, unavailable, members-only,
removed/terminated) or a thumbnail-embed failure (`THUMBNAIL_EMBED_RE`:
unable to embed, could not determine image type, skipping embedding, error
opening output files). `--ignore-errors` makes yt-dlp skip such problems and
finish the playlist, but current yt-dlp still exits `1`.

#### Thumbnails

When `embed_thumbnail` is on, `build_cmd` also passes `--convert-thumbnails
jpg`: mp4 cannot carry a webp cover, so without the conversion the embed
falls back to ffmpeg and fails with "Invalid data found".

Interrupted runs can leave zero-byte `.webp`/`.jpg` covers behind. yt-dlp
then sees "thumbnail is already present", tries to embed an empty image, and
fails on every later run. Before a job with `embed_thumbnail` enabled,
`cleanup_empty_thumbnails(entry.directory)` deletes zero-byte
thumbnail-extension files so yt-dlp fetches a real one.

#### Post-download: Completed folder

When `move_completed` is on (default), each job whose run finished as `done`
moves its output into `<directory>/<completed_subdir>`:

- `core/organize.py::move_completed(directory, paths, subdir)` derives the
  top-level items from the destination paths seen this run; a listing gets
  its `<playlist_title>` folder moved, a single video is moved together with
  its sidecars (same stem).
- The download archive is merged into `<subdir>/.downloaded.txt` so existing
  videos stay skipped, and `MainWindow._on_moved` repoints
  `entry.directory` to the new folder via `db.update_entry`. Later runs
  therefore download straight into the subfolder and the step is idempotent.
- `is_completed_directory` short-circuits when the directory already ends in
  the subfolder name (case-insensitive); a move failure never fails the job,
  it is reported in the output buffer instead.

Config keys: `move_completed` (bool, default `True`), `completed_subdir`
(string, default `Completed`); both are editable in Settings → Downloads.

The same machinery backs the row context menu's *Move downloaded files…*:
`detect_output_items` finds the entry's produced top-level items under
`entry.directory` (exact `entry.title` match first, otherwise the user picks
from the candidate list), then `move_items(..., archive_source)` moves the
chosen item into the picked folder and merges the archive. The move runs on a
worker thread (`MoveSignals.done`) so a large cross-drive move never blocks
the UI, and `_on_move_done` repoints `entry.directory` to the destination and
remembers it as `last_move_destination`. Destination must be outside the
source and must not already contain the item.

`_safe_move` protects the source: same-volume moves are a rename, but a
cross-volume move copies first and verifies the destination file-for-file
(relative path + size); only then is the source deleted. If verification
fails the partial copy is removed and the source is kept, so a flaky or
full external drive cannot cost the originals.

`kill_tree` continues to prefer:

```text
taskkill /PID <pid> /T /F
```

with safe fallback to `proc.kill()`.

---

### 2.8 `gui/theme.py`

Qt theme interface:

```python
class ThemeManager(QObject):
    themeChanged = Signal(str)

    def apply(self, app: QApplication, mode: str) -> None: ...
    def effective_mode(self, requested: str) -> str: ...
```

Supported modes:

```text
system
light
dark
```

Theme module owns:

- palette/QSS tokens;
- icon color/state helpers;
- error/success/accent colors;
- common metrics (radii, row heights, spacing);
- typography setup.

Custom delegates/widgets using QPainter must enable:

```python
QPainter.RenderHint.Antialiasing
QPainter.RenderHint.TextAntialiasing
```

No fixed-resolution raster icon set should be required. Prefer Qt standard icons where suitable plus SVG/vector assets.

---

### 2.9 `gui/models/download_table_model.py`

Use `QAbstractTableModel` as the single source of table data, backed by an in-memory ledger loaded from the DB on the main thread.

Stable columns:

```python
COL_NAME = "name"
COL_STATUS = "status"
COL_PROGRESS = "progress"
COL_SIZE = "size"
COL_SPEED = "speed"
COL_ETA = "eta"
COL_FORMAT = "format"
COL_ITEMS = "items"
COL_ADDED = "added"
COL_DESTINATION = "destination"
```

`QSortFilterProxyModel` handles search/status filtering and sortable columns.

Runtime job telemetry (progress/speed/ETA/item count) is overlaid on persisted Entry data by entry ID without writing every progress tick to SQLite.

Format column edit behavior:

- enabled for pending/paused rows when resolved choices are cached or can be refreshed;
- read-only for active rows;
- selecting a format persists `format_selector`, `format_label`, and `media_mode` via main-thread DB update.

---

### 2.10 Progress/status delegates

`ProgressDelegate(QStyledItemDelegate)` paints:

- rounded trough;
- progress fill;
- percent text;
- antialiased edges/text;
- theme-correct disabled/selected state.

`StatusDelegate` paints only approved visible values:

```text
-
Downloading
Paused
Completed
```

For internal `ERROR`, paint `-` plus a distinct error icon/marker; tooltip exposes `last_error` and attempts.

---

### 2.11 `gui/main_window.py`

`MainWindow(QMainWindow)` owns:

```text
Header / Search
ActionBar
StatusFilterBar
QTableView
ActiveJobsPanel
StatusBar
```

There is no embedded log/output pane.

Core state:

```python
self.jobs: dict[int, JobState]
self.model: DownloadTableModel
self.proxy: QSortFilterProxyModel
self.output_buffers: dict[int, deque[str]]
self.format_cache: dict[str, FormatResolution]
```

Recommended output buffer cap: 5000 lines per active/current-session job.

Action enablement:

- Start: selected non-running entries that are not completed unless explicitly restarted;
- Pause: selected active entries;
- Pause All: any active jobs;
- Retry Failed: any internal `error` rows;
- Edit/Open/Remove: one selected row (or multi-remove if deliberately supported);
- Change Format: pending/paused only;
- Show yt-dlp output: any entry with current-session output or active job.

Double-click default remains Open destination unless the user later requests another action.

Column state is restored from/saved to `config["table_columns"]`.

Window geometry is restored from/saved to `config["window"]`.

---

### 2.12 Worker/event model

Use Qt signals for worker→GUI communication. Worker objects may run through `QThreadPool`/`QRunnable` or controlled Python threads, but widgets and SQLite remain main-thread only.

Signal contract conceptually replaces the Tk queue protocol:

```python
class JobSignals(QObject):
    started = Signal(int, str)           # entry_id, title
    progress = Signal(int, dict)         # telemetry
    destination = Signal(int, str)
    output = Signal(int, str)            # raw/normalized line for popup buffer
    metadata = Signal(int, object)
    finished = Signal(int, str, str)     # id, internal status, error text
```

Format-resolution workers use separate signals:

```python
formatsResolved = Signal(str, object)    # URL/cache key, FormatResolution
formatsFailed = Signal(str, str)         # URL/cache key, message
```

Main-thread slots perform DB writes and model updates.

---

### 2.13 Add/Edit dialog

`DownloadDialog(QDialog)` result:

```python
{
    "url": str,
    "directory": str,
    "kind": "video" | "playlist" | "channel",
    "title": str | None,
    "format_selector": str | None,
    "format_label": str | None,
    "media_mode": str,
    "output_template": str | None,
    "extra_ytdlp_args": list[str],
    "extra_ffmpeg_args": list[str],
    "remember_default_directory": bool,
}
```

Behavior:

- Add dialog attempts clipboard URL prefill.
- URL change debounces metadata + format resolution.
- Metadata preview appears as soon as available.
- Format control displays `Resolving available formats…` until resolution completes.
- Resolved choices are grouped Varia-style.
- Failure leaves `Automatic / Best available` selectable and shows Retry.
- Channel URLs (`/@handle`, `/channel/…`, `/c/…`, `/user/…`) resolve as
  `kind="channel"`: the URL is pinned to `/videos` when no tab is given, only
  metadata is fetched (no format resolution, so a channel never fails on its
  first item), and the picker is replaced by the fixed property selector
  `bv*[height<=720]+ba/b[height<=720]/best`.
- Output-template preview uses available title/kind metadata.
- Advanced args are tokenized with a parser that preserves quoted values; do not use simple `.split()`.
- Effective command preview can be opened/copied before commit when enough data is available.

For Edit, changing URL invalidates cached metadata/formats and re-resolves.

---

### 2.14 Format combo behavior

The format selector should be a custom combo/popup capable of grouped rows rather than a flat native combo that cannot present headings cleanly.

Required group order:

```text
Automatic
Video + Audio
Video only
Audio only
```

Each selectable item stores a `ResolvedFormat` object in model data. Group headings are not selectable.

Primary text = friendly label. Optional secondary text/tooltip can include raw format ID, exact codec string, dimensions, and protocol.

Do not expose raw yt-dlp selectors as the main UX.

---

### 2.15 Job output dialog

`JobOutputDialog(QDialog)` is modeless and entry-scoped.

Controls:

```text
Follow output (checkable)
Copy
Save…
Clear
Close
```

Behavior:

- opening populates from `output_buffers[entry_id]`;
- active job lines append live via main-thread signal slot;
- closing the dialog does not clear the underlying buffer;
- Clear clears the current-session buffer for that entry after optional confirmation if desired;
- Save uses a standard Qt save-file dialog and UTF-8 text.

No main-window log pane exists.

---

### 2.16 Settings dialog

Pages:

**General**
- default directory;
- max concurrent downloads.

**Downloads**
- subtitles/languages;
- metadata/thumbnail;
- rate limit;
- concurrent fragments;
- cookies file/browser.

**Appearance**
- System / Light / Dark;
- optional row density;
- reset table layout.

**Advanced**
- yt-dlp path;
- global extra yt-dlp args;
- global extra ffmpeg args;
- command preview/copy.

Save persists immediately. Theme changes can preview/apply live. Concurrency control is rebuilt safely if max concurrency changes.

---

## 3. Error Handling

| Layer | Policy |
|---|---|
| yt-dlp missing | Startup error with actionable path/install guidance. |
| Metadata resolution fails | Show fallback title/URL; Add may continue. |
| Format resolution fails | Show error inline; keep Automatic / Best available; allow Retry. |
| yt-dlp run failure | Internal status `error`; visible status `-`; save `last_error`; show warning icon and Retry. |
| Popen OSError | Internal error with `failed to start yt-dlp: ...`. |
| DB locked | Themed Qt startup error dialog. |
| Invalid config JSON | Fall back per key; do not auto-delete file. |
| Invalid serialized argument list | Fall back to empty list and surface warning in diagnostics/settings if useful. |
| Destination create failure | Themed error dialog; do not insert entry. |
| Output popup unavailable/no buffer | Show `No yt-dlp output is available for this session.` |

---

## 4. Verification Strategy

Automated checks should be updated before the Qt cutover.

### 4.1 Core smoke tests

1. `python -m compileall src run.py`.
2. Config round trip including theme, table layout, yt-dlp args, ffmpeg args.
3. DB migration on temp copy of real DB; run twice; assert all v2 and v3 columns survive.
4. Entry CRUD with JSON argument fields.
5. Legacy row conversion path (`quality`, `audio_only`) still builds a valid command.
6. Format JSON parser using checked-in fixture data only (offline):
   - progressive video+audio;
   - video-only + audio-only synthetic merge;
   - audio-only choices;
   - missing filesize;
   - duplicate resolution/container candidates;
   - playlist representative item.
7. Friendly-label tests.
8. Playlist selector generation tests: verify no raw representative ID is persisted as the playlist-wide rule.
9. `build_cmd` tests for:
   - Automatic;
   - concrete video selector;
   - playlist property selector;
   - custom output template;
   - global + per-entry yt-dlp args;
   - ffmpeg args;
   - cookies absent/present;
   - audio/video modes.
10. `classify_line` sample coverage.
11. `python -c "import run"` does not launch GUI.

### 4.2 Qt tests/manual checks

- Main table has all required columns.
- Column state survives restart.
- Theme switches System/Light/Dark without restart.
- Progress delegate remains visually correct at 100/125/150/200% Windows scaling.
- Format dialog resolves and groups real options Varia-style.
- Format cell editor updates pending/paused entries.
- Main window has no log pane.
- Context menu opens correct per-job output popup.
- Active output follows live and does not cross-contaminate another entry's buffer.
- Internal error displays status `-` plus warning and remains retryable.
- Pause kills yt-dlp + ffmpeg process tree.

### 4.3 Acceptance mapping

Manual verification must cover SRS AC-1 through AC-15 before the Tkinter UI is retired.

---

## 5. Migration Notes for Implementers

The currently deployed v2 code is Tkinter and uses fixed quality/audio fields. The Qt rewrite must be introduced incrementally:

1. Add v3 DB/config/model compatibility first.
2. Add `core/formats.py` and fixture tests without touching the live DB.
3. Extend `build_cmd` to understand v3 selectors/templates/args while keeping legacy fallback.
4. Implement Qt application/theme/table models.
5. Implement Add/Edit resolution flow and Varia-style format popup.
6. Implement active jobs, context menu, and output popup.
7. Run full smoke suite and real-download acceptance checks.
8. Only then switch the launchers from Tkinter to Qt.
