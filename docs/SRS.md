# Software Requirements Specification — Media Downloader v3.0 (Qt Rewrite)

**Status:** APPROVED DESIGN / implementation pending  
**Date:** 2026-09-12  
**Replaces:** Media Downloader v2.0 Tkinter GUI while preserving its database, downloader behavior, launch habits, and legacy scripts.

---

## 1. Introduction

### 1.1 Purpose

This document specifies the Qt rewrite of **Media Downloader**, a Windows desktop application that manages and executes playlist and single-video downloads through the external `yt-dlp` executable.

The rewrite modernizes the user interface without discarding the stable v2 core behaviors: SQLite persistence, yt-dlp subprocess execution, ffmpeg process-tree termination, resumable downloads, archive files, retry/error tracking, and backward-compatible database migration.

### 1.2 Scope

- GUI-only Windows desktop application implemented with **PySide6 / Qt Widgets**.
- Backward-compatible with the existing `yt_playlists.db` database using additive migrations only.
- Existing v2 rows remain readable; legacy `quality` / `audio_only` columns are preserved for compatibility but are superseded by the resolved-format model for new or edited entries.
- Queue management remains fully usable offline; metadata/format resolution and downloads require internet access.
- The existing `legacy\` directory remains untouched.

### 1.3 Intended user

Single user on Windows 10/11, normally launching from `C:\bin\media-downloader`.

### 1.4 Definitions

| Term | Meaning |
|---|---|
| Entry | One persisted download row: playlist URL or single-video URL. |
| Job | One running yt-dlp process for an entry. |
| Kind | `playlist` or `video`. |
| Resolved format | One user-facing format option derived from yt-dlp format metadata. |
| Format selector | The yt-dlp `-f` expression saved for an entry. |
| Media mode | `video_audio`, `video_only`, or `audio_only`. |
| Display status | One of `-`, `Downloading`, `Paused`, `Completed`. Error is represented separately by a warning/error state. |

---

## 2. Overall Description

### 2.1 Product perspective

The v2 application separated business logic into a Python package but used a Tkinter front-end. v3 keeps the core/module boundaries while replacing the front-end with Qt:

```text
C:\bin\media-downloader\
├── run.py
├── media_downloader_gui.cmd
├── yt_playlists.db
├── config.json
├── pyproject.toml
├── README.md
├── legacy\                         # v1 scripts; untouched
└── src\media_downloader\
    ├── app.py
    ├── config.py
    ├── constants.py
    ├── core\
    │   ├── models.py
    │   ├── db.py
    │   ├── ytdlp.py
    │   ├── formats.py              # NEW: resolved format normalization
    │   └── downloader.py
    └── gui\
        ├── application.py
        ├── main_window.py
        ├── theme.py
        ├── icons.py
        ├── models\
        │   └── download_table_model.py
        ├── delegates\
        │   ├── progress_delegate.py
        │   └── status_delegate.py
        ├── widgets\
        │   ├── active_job.py
        │   ├── format_combo.py
        │   ├── command_preview.py
        │   └── empty_state.py
        └── dialogs\
            ├── download_dialog.py
            ├── settings_dialog.py
            ├── job_output_dialog.py
            ├── confirm_dialog.py
            └── error_dialog.py
```

`yt-dlp.exe` remains external to the app. Discovery order remains: config override → app folder → parent folder (`C:\bin`) → `PATH`.

### 2.2 Operating environment

- Windows 10/11.
- Python >= 3.10.
- Runtime Python dependency: **PySide6**.
- External tools: `yt-dlp.exe`; `ffmpeg` available on PATH.
- Qt Widgets is the UI toolkit; no webview is required.

### 2.3 Constraints

- Keep `--remote-components ejs:github` unless explicitly changed by the user.
- Keep `%USERPROFILE%\Downloads\cookies.txt` as the default cookie-file location.
- All yt-dlp interaction stays via subprocess; do not replace it with the yt-dlp Python API.
- Pause/stop must terminate the entire Windows process tree so ffmpeg children do not remain running.
- Database migrations are additive only.
- Existing legacy scripts and `C:\bin\yt-dlp.exe` must not be edited or removed.

---

## 3. Functional Requirements

### 3.1 Core

| ID | Requirement | Priority |
|---|---|---|
| FR-1 | Persist entries in `yt_playlists.db`; preserve existing rows and apply idempotent additive migrations on startup. | MUST |
| FR-2 | Entry data includes URL, directory, title, internal status, timestamps, kind, resolved format selector/label/media mode, per-entry output template, per-entry yt-dlp args, per-entry ffmpeg args, last error, and attempts. | MUST |
| FR-3 | Internal statuses remain `pending`, `downloading`, `paused`, `done`, `error`. Stale `downloading` rows recover to `paused` at startup. | MUST |
| FR-4 | Visible status vocabulary is exactly `-`, `Downloading`, `Paused`, `Completed`. `pending` and `error` display `-`; errors additionally show a red warning indicator and error detail. | MUST |
| FR-5 | Metadata and available formats are resolved from yt-dlp structured JSON before the Add/Edit format selector is populated. | MUST |
| FR-6 | Format presentation follows the approved **Varia-style** model: grouped `Video + Audio`, `Video only`, and `Audio only`, with human-readable resolution/container/codec/FPS/filesize/bitrate information where available. Raw yt-dlp IDs are not the primary UI label. | MUST |
| FR-7 | A single-video selection may persist the concrete yt-dlp format selector/ID combination returned by resolution. | MUST |
| FR-8 | A playlist selection must persist a resilient property-based selector (height/container/media mode fallback rule), not blindly reuse a first-item raw format ID across the playlist. | MUST |
| FR-9 | `Automatic / Best available` is always available even if explicit format resolution fails. | MUST |
| FR-10 | Per-entry custom output template is supported. If unset, video uses `%(title)s.%(ext)s`; playlist and channel use the listing template `%(playlist_title&{}|)s/%(playlist_index&{:03} - |)s%(title)s.%(ext)s` (folder and index only when present, index zero-padded for sorting). | MUST |
| FR-11 | Per-entry extra yt-dlp arguments and per-entry extra ffmpeg arguments are supported and normally append to global advanced arguments. | MUST |
| FR-12 | The effective yt-dlp command can be previewed and copied before or during troubleshooting. | SHOULD |
| FR-13 | Error tracking: non-success exit stores the last relevant yt-dlp error (<=300 chars) and increments attempts; failed rows remain retryable. | MUST |
| FR-14 | Optional cookies-from-browser, subtitle languages, metadata/thumbnail embedding, rate limit, concurrent fragments, and max concurrent jobs remain supported. | MUST |
| FR-15 | Robust job termination uses whole-process-tree termination on Windows. | MUST |
| FR-16 | Progress parsing captures percentage, size, speed, ETA, playlist item N/M, destination, and already-downloaded messages. | MUST |
| FR-17 | An entry cannot run twice concurrently. | MUST |
| FR-18 | Completed jobs can be filed into `<destination>/Completed` (`move_completed`, `completed_subdir`); the entry directory is repointed and the archive merged so later runs stay consistent and idempotent. | SHOULD |
| FR-19 | The row context menu can move an entry's downloaded files to a user-chosen folder; the move runs off the UI thread, merges the archive, and repoints the entry directory (`last_move_destination` remembered). | SHOULD |
| FR-18 | A channel URL (`@handle`, `/channel/…`, `/c/…`, `/user/…`) is recognized as `kind="channel"` and requires only the URL: it is pinned to `/videos` when no tab is given, skips per-item format resolution, persists the property selector `bv*[height<=720]+ba/b[height<=720]/best`, and uses the listing output template. | MUST |

### 3.2 GUI

| ID | Requirement | Priority |
|---|---|---|
| FR-G1 | Main workspace is queue-first. The table consumes the majority of the window; no permanent yt-dlp output/log pane exists in the main layout. | MUST |
| FR-G2 | Queue uses an FDM-inspired transfer table with default columns: Name, Status, Progress, Size, Speed, ETA, Format, Items, Added, Destination. | MUST |
| FR-G3 | Columns are sortable where meaningful; users can resize and reorder them. Optional columns may be shown/hidden from a header context menu. Width/order/visibility persist. | SHOULD |
| FR-G4 | Name gets stretch space; transfer columns remain compact. The table supports horizontal scrolling on narrow windows. | MUST |
| FR-G5 | Progress is rendered directly in the Progress column using an antialiased custom Qt delegate. | MUST |
| FR-G6 | The Format column shows the friendly resolved label such as `1080p · MP4 · H.264` or `M4A · AAC · 129 kbps`. | MUST |
| FR-G7 | For pending/paused rows, the Format cell can open the resolved-format selector directly. Downloading rows are read-only. | SHOULD |
| FR-G8 | Top filters include All, Active, Paused, Completed, and Errors. Search filters title/URL/directory. | SHOULD |
| FR-G9 | Add/Edit dialog includes URL, metadata preview, destination, Varia-style format selector, output template, and collapsible advanced options. | MUST |
| FR-G10 | Format selector remains disabled with `Resolving available formats…` while resolution is active; on failure it falls back to `Automatic / Best available` and offers Retry. | MUST |
| FR-G11 | Right-click row menu includes Start/Resume, Pause, Edit, Change format, Refresh formats, Open destination, Copy URL, Copy output path, Show yt-dlp output, Show effective command, and Remove as context permits. | MUST |
| FR-G12 | `Show yt-dlp output…` opens a modeless per-job popup. Output is no longer shown in the main window. | MUST |
| FR-G13 | Job output popup supports follow-output, copy, save, and clear; active jobs update live. | SHOULD |
| FR-G14 | Active-download panel remains visible only while jobs are active and shows current-file progress plus playlist overall progress where applicable. | MUST |
| FR-G15 | Settings pages: General, Downloads, Appearance, Advanced. | MUST |
| FR-G16 | Appearance supports `System`, `Light`, and `Dark`; switching theme applies live and persists. | MUST |
| FR-G17 | Advanced settings expose global extra yt-dlp args and global extra ffmpeg args. | MUST |
| FR-G18 | Existing keyboard habits remain: Ctrl+N Add, Ctrl+F Search, Enter Start/Resume selected, Del Remove, F5 Refresh, Esc clear search/close modal. | SHOULD |
| FR-G19 | Clean shutdown stops all active process trees before closing the database/window. | MUST |

### 3.3 Launching / packaging

| ID | Requirement | Priority |
|---|---|---|
| FR-L1 | `media_downloader_gui.cmd` launches the Qt GUI. | MUST |
| FR-L2 | `C:\bin\media-downloader.cmd` remains available as PATH shim. | SHOULD |
| FR-L3 | `run.py` and `python -m media_downloader` both work. | MUST |
| FR-L4 | `pyproject.toml` declares PySide6 as the runtime dependency. | MUST |
| FR-L5 | A future packaged `.exe` may be added, but packaging does not block the Qt rewrite. | COULD |

---

## 4. UI Redesign — Download Console Qt

### 4.1 Design thesis

The **queue is the hero**. The application should feel like a modern desktop download manager rather than a form surrounded by controls.

The approved visual/interaction references are:

- **FDM-style queue density:** transfer information belongs in columns directly in the list.
- **Varia-style format selection:** resolve available media first, then present human-readable grouped format/quality choices.

These are interaction references, not pixel-for-pixel copies.

### 4.2 Theme and rendering

The app supports three appearance modes:

- `System` — follow Windows light/dark preference where available.
- `Light`.
- `Dark`.

Dark palette retains the established graphite + amber identity. Light mode uses neutral white/gray surfaces with a darker amber accent for readable contrast.

Qt rendering requirements:

- High-DPI aware.
- SVG icons or vector/custom-painted primitives for scalable controls.
- Custom-painted progress/status elements enable `QPainter.Antialiasing` and `QPainter.TextAntialiasing`.
- Rounded corners should be restrained (about 6–8 px), not mobile-card styling.
- Animation is minimal; active-state indication may pulse/blink subtly, but progress movement is the primary motion.

Suggested theme tokens:

| Token | Dark | Light |
|---|---|---|
| window | `#101419` | `#F5F7FA` |
| surface | `#171C22` | `#FFFFFF` |
| raised | `#202731` | `#EEF2F6` |
| border | `#2D3641` | `#D9E0E7` |
| text | `#E9EEF4` | `#19222C` |
| text-dim | `#929EAA` | `#647281` |
| accent | `#E8A33D` | `#B7680A` |
| ok | `#57AB5A` | `#25863C` |
| paused | `#A78BFA` | `#7457C8` |
| error | `#F0645D` | `#C83C36` |

Typography uses Windows system fonts: Segoe UI for interface text and Cascadia Mono (Consolas fallback) for URLs, command preview, output, speeds, and transfer details.

### 4.3 Main window layout

```text
┌────────────────────────────────────────────────────────────────────────────────────────────┐
│  Media Downloader                                      [ Search downloads... ]    ◐    ⚙   │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│  [+ Add]   [Start]   [Pause All]   [Retry Failed]                                      ⋮   │
│                                                                                            │
│  [ All 24 ]  [ Active 2 ]  [ Paused 3 ]  [ Completed 18 ]  [ Errors 1 ]                   │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│ NAME                  STATUS       PROGRESS   SIZE     SPEED      ETA     FORMAT      ITEMS │
│ ────────────────────────────────────────────────────────────────────────────────────────── │
│ ▸ Agentic Engineering Downloading  ████ 64%   1.4 GB   7.6 MB/s   03:42   1080p MP4   18/31│
│ ▹ Qt Architecture     -            —          264 MB   —          —       1440p MP4      — │
│ ▸ Music Collection    Completed    ████ 100%  2.8 GB   —          —       M4A 129k     48/48│
│ ⚠ Lectures            -            █░░░ 21%   821 MB   —          —       720p MP4      3/14│
│                                                                                            │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│ ACTIVE DOWNLOADS · 2                                                                       │
│ Agentic Engineering                                         64%              [ Pause ]     │
│ ███████████████████████████████░░░░░░░                                             │
│ Video 18/31 · 1.4 GB · 7.6 MB/s · ETA 03:42                                          │
├────────────────────────────────────────────────────────────────────────────────────────────┤
│ 18 completed · 3 paused · 1 error                              2 active · 8.4 MB/s         │
└────────────────────────────────────────────────────────────────────────────────────────────┘
```

There is **no yt-dlp output band** in this layout.

### 4.4 Download table

Default visible columns:

| Column | Content |
|---|---|
| Name | Kind icon + title; error warning when applicable. |
| Status | `-`, `Downloading`, `Paused`, `Completed`. |
| Progress | Progress bar plus percentage. |
| Size | Known/resolved total or current size. |
| Speed | Current job speed; `—` when idle. |
| ETA | Current ETA; `—` when idle/unknown. |
| Format | Friendly selected resolved format. |
| Items | Playlist current/total; `—` for single video. |
| Added | Added timestamp. |
| Destination | Output directory. |

Optional future columns may include Finished, Attempts, Source/Extractor, and URL, but they are not required for the first Qt release.

Error handling in the table:

- Internal `error` displays status `-`.
- Name/status area gets a red warning indicator.
- Tooltip shows the stored last error.
- Errors filter includes the row.
- Context menu exposes Retry and Show yt-dlp output.

### 4.5 Format/quality selector — Varia style

The fixed quality chip set is removed.

After URL metadata is known, the application resolves available formats and populates a grouped selector:

```text
Automatic
  Best available

Video + Audio
  2160p · MP4  · AV1   · 60 fps · ~1.84 GB
  1440p · MP4  · AV1   · 60 fps · ~923 MB
  1080p · MP4  · H.264 · 30 fps · ~412 MB
  720p  · MP4  · H.264 · 30 fps · ~184 MB

Video only
  2160p · WebM · VP9   · 60 fps · ~1.52 GB
  1080p · MP4  · H.264 · 30 fps · ~366 MB

Audio only
  M4A  · AAC  · 129 kbps · ~11 MB
  WebM · Opus · 145 kbps · ~12 MB
```

Display rules:

- Resolution: `2160p`, `1440p`, `1080p`, etc.; use dimensions when a conventional `Np` label is unavailable.
- Container: uppercase friendly extension (`MP4`, `WEBM`, `M4A`).
- Video codec: friendly family where practical (`H.264`, `H.265/HEVC`, `VP9`, `AV1`).
- FPS shown for video when known.
- Filesize uses exact size if available, otherwise approximate size if yt-dlp supplies one; omit rather than fabricate.
- Audio bitrate shown for audio choices when known.
- Raw `format_id` may be exposed in a tooltip/detail view, not as the primary label.

For single videos, a selected concrete combination can be saved directly, e.g. `137+140`.

For playlists, the first resolvable item is used to build the menu, but the persisted selector must be a resilient rule matching the selected quality/container/media mode. Example intent for `1080p · MP4`:

```text
best video <=1080p in MP4 + suitable audio
→ fallback to combined MP4 <=1080p
→ fallback to best <=1080p
→ fallback to best available
```

This avoids assuming that every playlist item uses the same raw format IDs.

### 4.6 Add/Edit Download dialog

```text
┌──────────────────────── Add Download ──────────────────────────┐
│ URL                                                           │
│ [ https://youtube.com/watch?v=...                           ] │
│ ✓ Example Video · 12:41 · YouTube                            │
│                                                               │
│ Save to                                                       │
│ [ D:\Media\Videos                                  ] [Browse]│
│                                                               │
│ Format                                                        │
│ [ 1080p · MP4 · H.264 · 30 fps · ~412 MB                ▼ ] │
│                                                               │
│ Output template                                               │
│ [ %(title)s.%(ext)s                                        ] │
│ Preview: Example Video.mp4                                    │
│                                                               │
│ Advanced options                                         ▾    │
│                                                               │
│                                      [Cancel]    [Download]    │
└───────────────────────────────────────────────────────────────┘
```

Advanced section contains:

```text
Extra yt-dlp arguments
[ --sleep-requests 1                                      ]

Extra ffmpeg arguments
[ -movflags +faststart                                    ]

[ ] Override global advanced arguments instead of appending

Effective command                                    [ Copy ]
```

Output template is per entry. The UI provides Restore default and a filename/path preview based on available metadata.

### 4.7 Context menu and yt-dlp output

Default row context menu:

```text
Start / Resume
Pause
────────────────────
Edit download…
Change format…
Refresh formats
────────────────────
Open destination
Copy URL
Copy output path
────────────────────
Show yt-dlp output…
Show effective command…
────────────────────
Remove
```

`Show yt-dlp output…` opens a modeless popup scoped to that entry/job:

```text
┌──────────────────── yt-dlp Output ─────────────────────────┐
│ Example Video                                              │
│ [✓ Follow output]                    [Copy] [Save…] [Clear]│
├────────────────────────────────────────────────────────────┤
│ [youtube] Extracting URL...                                │
│ [download] 64.2% of 1.42GiB at 7.6MiB/s ETA 03:42          │
│ ...                                                        │
└────────────────────────────────────────────────────────────┘
```

Each job has a separate in-memory output buffer. Opening the popup does not affect download execution.

### 4.8 Active downloads

The active panel auto-hides when no job is active.

Each card shows:

- title;
- current-file progress;
- size;
- speed;
- ETA;
- playlist item N/M where known;
- overall playlist progress where calculable;
- Pause/Stop control.

### 4.9 Settings

Pages:

**General**
- default directory;
- max concurrent downloads;
- general queue/startup behavior.

**Downloads**
- subtitles + languages;
- embed metadata;
- embed thumbnail;
- rate limit;
- concurrent fragments;
- cookies file / cookies-from-browser.

**Appearance**
- Theme: System / Light / Dark;
- row density (optional: Comfortable / Compact);
- restore default column layout.

**Advanced**
- yt-dlp path override;
- global extra yt-dlp arguments;
- global extra ffmpeg arguments;
- command preview/copy.

### 4.10 Empty states

- Empty queue: `No downloads yet — press Ctrl+N or click Add.`
- Search without matches: `No downloads match “<query>”.`
- All work completed: status bar shows `All downloads completed`.

---

## 5. Non-Functional Requirements

| ID | Requirement |
|---|---|
| NFR-1 | Qt GUI uses PySide6; core remains independent from Qt where practical. |
| NFR-2 | SQLite connection is used only by its owning/main thread. Workers signal results back to the GUI/main thread. |
| NFR-3 | Subprocess text is decoded UTF-8 with `errors="replace"`. |
| NFR-4 | `legacy\` remains byte-identical; `C:\bin\yt-dlp.exe` is untouched. |
| NFR-5 | Missing cookie file does not prevent startup/downloads; cookie flags are omitted. |
| NFR-6 | UI supports Windows high-DPI scaling and remains usable at common 100–200% scale factors. |
| NFR-7 | Custom-painted progress/status elements use antialiasing and text antialiasing. |
| NFR-8 | Theme switching is live and must not require process restart. |
| NFR-9 | Main UI remains responsive during metadata resolution, format resolution, downloads, and process termination. |
| NFR-10 | User-entered advanced arguments are never executed through an implicit shell command string; yt-dlp is launched with an argv list. |

---

## 6. Data Model

Existing columns remain. v3 adds new columns additively:

```sql
ALTER TABLE downloads ADD COLUMN format_selector    TEXT;
ALTER TABLE downloads ADD COLUMN format_label       TEXT;
ALTER TABLE downloads ADD COLUMN media_mode         TEXT NOT NULL DEFAULT 'video_audio';
ALTER TABLE downloads ADD COLUMN output_template    TEXT;
ALTER TABLE downloads ADD COLUMN extra_ytdlp_args   TEXT;
ALTER TABLE downloads ADD COLUMN extra_ffmpeg_args  TEXT;
```

`extra_ytdlp_args` and `extra_ffmpeg_args` are serialized JSON arrays or another explicitly versioned structured representation; they must not be lossy whitespace-split strings.

Legacy columns remain present:

```text
quality
audio_only
```

They may be used to derive an initial format rule for old rows but are not the authoritative model for newly edited v3 entries.

---

## 7. Configuration File (`config.json`)

Target v3 defaults:

```json
{
  "ytdlp_path": "",
  "default_directory": "",
  "cookies_file": "%USERPROFILE%/Downloads/cookies.txt",
  "cookies_from_browser": "",
  "write_subs": true,
  "sub_langs": "en.*,en-orig",
  "embed_metadata": true,
  "embed_thumbnail": false,
  "limit_rate": "",
  "concurrent_fragments": 4,
  "max_concurrent_downloads": 3,
  "extra_ytdlp_args": [],
  "extra_ffmpeg_args": [],
  "theme": "system",
  "window": "1100x720",
  "table_columns": {}
}
```

Config loading merges known defaults without deleting unrecognized legacy keys. Existing v2 `quality`, `audio_only`, and `extra_args` values may be read for migration compatibility, but the Qt settings UI writes the new keys.

---

## 8. yt-dlp Command Contract

Base behavior remains:

- `--remote-components ejs:github`;
- cookies flags when configured/available; every run gets a private copy of
  the cookie file so concurrent jobs never write back to the shared root
  `cookies.txt` (yt-dlp rewrites the jar while running, which races);
- `--download-archive <directory>/.downloaded.txt`;
- `--windows-filenames`;
- `--newline`;
- `--ignore-errors`;
- `--no-overwrites`;
- `--continue`.

Format behavior:

1. If entry has a saved `format_selector`, pass it with `-f`.
2. If no selector is saved, use an automatic best-available selector appropriate to media mode.
3. Playlist selectors use property/fallback rules, not first-item raw IDs; channel entries always use the fixed property selector `bv*[height<=720]+ba/b[height<=720]/best`.
4. Required merging/conversion is delegated to yt-dlp/ffmpeg.

Output behavior:

1. If entry has `output_template`, use it.
2. Otherwise video default is `%(title)s.%(ext)s`.
3. Otherwise the playlist/channel default is `%(playlist_title&{}|)s/%(playlist_index&{:03} - |)s%(title)s.%(ext)s`. The folder slash is literal (outside the field) so yt-dlp creates the directory; legacy `%(playlist_title&{}/|)s` rows are repaired at command-build time.
4. On Windows without `LongPathsEnabled`, `--trim-filenames` (default `230`, config `trim_filenames`, `0` disables) keeps long folder + title paths under the 260-character limit; it is skipped when the target directory alone is too long.

Advanced arguments:

1. Append global yt-dlp args unless entry is configured to override.
2. Append per-entry yt-dlp args.
3. Pass global/per-entry ffmpeg args through yt-dlp's ffmpeg/postprocessor argument mechanism; do not start a second independent ffmpeg workflow merely to support custom arguments.
4. Effective command preview must reflect the final ordered argument list.

Exit codes `0` and `101` remain success. Exit `1` is also success when every
reported error is ignorable: an unavailable-item skip (private, unavailable,
members-only, removed) or a thumbnail-embed failure that leaves the media
intact. Those problems are skipped and the rest of the playlist finishes.
Thumbnail embedding converts covers to jpg and clears zero-byte leftover
covers before a run.

---

## 9. Migration & Rollout

1. Keep current v2/Tkinter implementation usable until the Qt rewrite reaches acceptance.
2. Add PySide6 and Qt GUI modules without destructively modifying the database.
3. Apply v3 database columns idempotently on first Qt launch.
4. Preserve legacy `quality` / `audio_only` data; derive initial friendly format labels/selectors where feasible.
5. Keep existing launcher habits (`run.py`, GUI cmd shim, PATH shim).
6. Only retire/remove the Tkinter GUI after the Qt build passes the acceptance criteria and the user explicitly approves cutover.

---

## 10. Acceptance Criteria

- **AC-1** `python run.py` launches the Qt GUI and existing database rows appear without data loss.
- **AC-2** Light, Dark, and System modes render consistently and can be switched live.
- **AC-3** Main queue shows the required FDM-inspired columns and persists user column widths/order/visibility.
- **AC-4** Main window contains no permanent yt-dlp output pane.
- **AC-5** Right-click → Show yt-dlp output opens the selected job/entry output popup and live output updates while downloading.
- **AC-6** Visible Status cells use only `-`, `Downloading`, `Paused`, `Completed`; failed rows use `-` plus a distinct error indicator and remain retryable.
- **AC-7** Adding a resolvable single video populates Varia-style grouped Video + Audio / Video only / Audio only format choices using actual yt-dlp format metadata.
- **AC-8** Selecting a single-video resolved format causes the corresponding selector to appear in the effective yt-dlp command.
- **AC-9** Selecting a playlist quality/container stores a resilient property-based selector rather than reusing a raw first-item format ID.
- **AC-10** If format resolution fails, the entry can still be added/downloaded using Automatic / Best available.
- **AC-11** Per-download custom output template is persisted and appears in the effective command.
- **AC-12** Per-download extra yt-dlp args and extra ffmpeg args are persisted and appear in the effective command in the correct layer/order.
- **AC-13** Pausing/stopping a job terminates yt-dlp and ffmpeg child processes; status becomes Paused.
- **AC-14** Custom progress/status painting is antialiased at common Windows DPI scale factors.
- **AC-15** Existing retry/error tracking, archive/resume behavior, and old database migration remain functional.

---

## 11. Out of Scope for Initial Qt Rewrite

- Scheduled downloads / automatic playlist polling.
- Discord/webhook notifications.
- Media preview/player integration.
- Full download-history analytics dashboard.
- Cross-platform behavior guarantees beyond Windows.
- Replacing external yt-dlp with its Python API.
- Pixel-for-pixel cloning of FDM or Varia.
