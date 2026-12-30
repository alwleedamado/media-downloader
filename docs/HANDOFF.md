# Handoff Document — Media Downloader v3.0 Qt Rewrite

**Audience:** AI agents or humans continuing development.  
**Written:** 2026-09-12  
**Project root:** `C:\bin\media-downloader`  
**Current implementation:** v2.0 Tkinter, complete and previously verified.  
**Approved target:** v3.0 PySide6 / Qt Widgets rewrite, specified in the updated `SRS.md` and `SPEC.md`, not yet implemented in the source tree represented by the previous handoff.

---

## 1. What this project is

Media Downloader is a GUI-only Windows desktop application that manages playlist and single-video downloads through an external `yt-dlp` executable and ffmpeg.

The deployed v2 application uses Tkinter with a dark graphite/amber theme. The user has now approved a **Qt rewrite** whose purpose is to modernize the interface while keeping the proven downloader/database behavior.

The legacy v1 scripts remain under `legacy\` and must remain untouched. Do not edit, move, or clean up `legacy\`, and do not modify `C:\bin\yt-dlp.exe`.

### Design authority for the Qt rewrite

When documents disagree about the v3 target, use this precedence:

1. `SRS.md` — approved requirements and UI behavior.
2. `SPEC.md` — technical contracts and implementation details.
3. This handoff — current state, migration context, and next work.
4. Older `docs\PLAN.md` / README material — useful for v2 history only until updated for v3.

The previous v2 SRS/SPEC constraints that required Tkinter and no pip dependencies are superseded for the Qt rewrite. **PySide6 is now an approved runtime dependency.**

---

## 2. Current live state (v2 baseline)

The last recorded v2 live state before the rewrite was approved:

- The application was not running at handoff time.
- `yt_playlists.db` contained 3 rows:
  - id 1: playlist, status `done`, no title;
  - id 2: playlist `AI & Agentic Software Engineering`, internal status `downloading`, attempts=1;
  - id 3: playlist `ASP.NET Core Authentication and Authorization`, internal status `downloading`, legacy quality `720p`, attempts=1.
- On the next launch of the existing v2 app, `recover_stuck()` is expected to move stale `downloading` rows to `paused`.
- Default output folder was `C:\Users\Amado\Documents\waleed\Tutorials`.
- Existing `.downloaded.txt` archive files are important for resume/no-redownload behavior and must not be deleted casually.
- `.part` files from interrupted downloads are normal and should remain resumable through yt-dlp's continue behavior.

Do not manually rewrite live DB statuses merely to make the database look tidy. Let the application's recovery path handle stale active rows.

---

## 3. What has been approved for v3

The Qt design is approved with the following non-negotiable UI/behavior changes.

### 3.1 Qt / appearance

- Use **PySide6 / Qt Widgets**.
- Modern desktop UI; queue remains the primary workspace.
- Support `System`, `Light`, and `Dark` themes.
- Theme changes apply live and persist.
- Custom progress/status painting uses Qt antialiasing/text antialiasing.
- High-DPI behavior is required for normal Windows scaling levels.

### 3.2 Download table — FDM-inspired

Replace the old four-column queue with a denser transfer table.

Required default columns:

```text
Name
Status
Progress
Size
Speed
ETA
Format
Items
Added
Destination
```

Columns should be sortable where meaningful, resizable, reorderable, and optionally show/hide through a header context menu. Width/order/visibility persist.

The table should use `QTableView` + `QAbstractTableModel` + `QSortFilterProxyModel`, not one widget per row.

### 3.3 Visible download status vocabulary

Internal DB status values remain:

```text
pending
downloading
paused
done
error
```

But the visible **Status** column must show only:

```text
-
Downloading
Paused
Completed
```

Mapping:

```text
pending      → -
downloading  → Downloading
paused       → Paused
done         → Completed
error        → - + red error/warning indicator
```

Do not delete the internal `error` state. It is still needed for Retry Failed, `last_error`, and attempts.

### 3.4 yt-dlp output

The old main-window log/output section is removed entirely.

Right-clicking a row exposes:

```text
Show yt-dlp output…
```

This opens a modeless output window scoped to that job/entry. Each job has its own in-memory output buffer so logs do not mix.

Suggested popup controls:

```text
Follow output
Copy
Save…
Clear
Close
```

### 3.5 Format and quality handling — Varia style

This is now the authoritative UX. Do **not** rebuild the old fixed quality chip row (`480p`, `720p`, `1080p`, etc.).

Workflow:

```text
URL entered
    ↓
metadata resolved
    ↓
yt-dlp structured format metadata resolved
    ↓
Varia-style grouped format menu populated
    ↓
user selects a real available format/quality
```

Required groups:

```text
Automatic
Video + Audio
Video only
Audio only
```

Friendly labels should use actual available metadata where present, e.g.:

```text
2160p · MP4  · AV1   · 60 fps · ~1.84 GB
1080p · MP4  · H.264 · 30 fps · ~412 MB
M4A   · AAC  · 129 kbps · ~11 MB
WEBM  · Opus · 145 kbps · ~12 MB
```

Rules:

- Resolution/container/codec/FPS/filesize/bitrate are user-facing when available.
- Do not fabricate missing size/bitrate data.
- Raw `format_id` should not be the primary label; it may appear in tooltip/details.
- High-quality sites often expose video-only streams; synthesize practical `Video + Audio` choices with a preferred audio stream rather than forcing users to manually pair IDs.
- Do not generate every possible audio/video combination.

Single-video behavior:

- Concrete selector combinations such as `137+140` may be stored directly.

Playlist behavior:

- The first resolvable item may populate the format menu.
- **Never assume that the first item's raw format IDs are valid for every playlist item.**
- Persist a property-based fallback selector representing the chosen height/container/media mode instead.

This distinction is important and is explicitly specified in `SPEC.md`.

### 3.6 Per-download advanced controls

Each entry supports:

```text
format_selector
format_label
media_mode
output_template
extra_ytdlp_args
extra_ffmpeg_args
```

Output template is directly editable per download and has a preview.

Extra yt-dlp and ffmpeg arguments are available under Advanced options. They normally append to global advanced args.

An effective-command viewer/copy action should make troubleshooting transparent.

---

## 4. v3 target repository/module map

The current deployed source may still match the v2 layout until implementation begins. The target Qt structure is:

```text
C:\bin\media-downloader\
├── run.py
├── media_downloader_gui.cmd
├── pyproject.toml
├── config.json
├── yt_playlists.db
├── SRS.md
├── docs\SPEC.md              # or SPEC.md in the provided doc set
├── docs\PLAN.md              # v2 plan until rewritten for v3
├── README.md
├── tools\
│   └── smoke.py
├── legacy\                   # UNTOUCHABLE
└── src\media_downloader\
    ├── constants.py
    ├── config.py
    ├── app.py
    ├── __main__.py
    ├── core\
    │   ├── models.py
    │   ├── db.py
    │   ├── ytdlp.py
    │   ├── formats.py        # NEW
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

Do not assume these Qt files exist until you verify the actual source tree.

---

## 5. Data migration requirements

The existing database must remain backward compatible through additive migrations only.

Existing v2 columns such as:

```text
quality
audio_only
last_error
attempts
```

must remain present.

Add:

```sql
ALTER TABLE downloads ADD COLUMN format_selector    TEXT;
ALTER TABLE downloads ADD COLUMN format_label       TEXT;
ALTER TABLE downloads ADD COLUMN media_mode         TEXT NOT NULL DEFAULT 'video_audio';
ALTER TABLE downloads ADD COLUMN output_template    TEXT;
ALTER TABLE downloads ADD COLUMN extra_ytdlp_args   TEXT;
ALTER TABLE downloads ADD COLUMN extra_ffmpeg_args  TEXT;
```

The advanced argument columns should store structured list data (JSON arrays), not lossy whitespace-split text.

Legacy v2 entries with only `quality` / `audio_only` must still build valid commands. The v3 command builder should derive a compatible automatic selector until those entries are edited/resolved under the new model.

Never drop or rename live columns during the rewrite.

---

## 6. Threading and DB contracts that remain binding

These v2 safety rules remain valid and should survive the Qt rewrite:

- SQLite live connection is owned/used by the GUI/main thread only.
- Worker code never writes directly to live SQLite.
- Worker events return through Qt signals (or an equivalent main-thread handoff), not direct widget access.
- One active yt-dlp process per entry.
- Concurrency remains capped by `max_concurrent_downloads`.
- Pause/stop terminates the full process tree using Windows `taskkill /T /F` semantics with fallback kill handling.
- Success exit codes remain `0` and `101`; exit `1` is also success when all
  reported errors are ignorable (`only_ignorable_errors`): unavailable-item
  skips (private/members-only/removed) or thumbnail-embed failures. Current
  yt-dlp exits `1` for ignored errors.
- Thumbnail embedding uses `--convert-thumbnails jpg` (mp4 cannot carry webp)
  and zero-byte leftover covers are removed before a run, since yt-dlp would
  otherwise reuse the empty file and fail forever.
- Finished jobs move their output into `<directory>/Completed`
  (`core/organize.py`, `move_completed`, config `move_completed` /
  `completed_subdir`); the archive is merged across and the entry directory
  is repointed on the main thread via the `moved` signal, so later runs write
  into the subfolder and the step is idempotent.
- The row context menu's *Move downloaded files…* reuses
  `detect_output_items` / `move_items` to relocate an entry to a chosen
  folder (worker thread + `MoveSignals.done`), then repoints `entry.directory`
  and stores `last_move_destination`. Cross-volume moves go through
  `_safe_move`: copy, verify file-for-file, only then delete the source.
- On Windows with `LongPathsEnabled` off, `build_cmd` adds `--trim-filenames`
  (default `230`, config `trim_filenames`, `0` disables) so long channel
  folders plus long titles stay under the 260-character path limit.
- Concurrent yt-dlp jobs never share the root `cookies.txt`: every download
  and every metadata call gets a private copy (`copy_cookies`), deleted when
  the run ends. yt-dlp writes the jar back, so sharing it races and corrupts.
- Cookie/login failures are detected (`ytdlp.login_hint`) and surfaced as an
  actionable message in the job flash and the Add/Edit dialog; a stale jar is
  a user re-export, not an app bug.
- yt-dlp's PyInstaller `_MEI*` extraction dirs are pruned from `%TEMP%` at
  startup (`prune_stale_extraction_dirs`), because killing the process tree
  skips its cleanup; otherwise a full disk makes the next run fail with
  `Failed to extract ... _chacha20.pyd`. Jobs warn below 200 MB free.
- Console subprocesses (`yt-dlp`, `taskkill`) are spawned with
  `CREATE_NO_WINDOW` on Windows; the GUI runs under `pythonw.exe`, so without
  it every process would flash its own terminal window.
- yt-dlp discovery order remains config override → app folder → parent `C:\bin` → PATH.
- Database migrations remain additive and idempotent.

---

## 7. Command-building rules for v3

Keep existing base flags and archive/resume semantics.

New precedence:

```text
resolved/per-entry format selector
    ↓
subtitles/metadata/rate/etc.
    ↓
per-entry or default output template
    ↓
global extra yt-dlp args
    ↓
per-entry extra yt-dlp args
    ↓
global/per-entry ffmpeg postprocessor args
    ↓
URL
```

If no resolved selector exists, use an Automatic / Best available selector appropriate to the media mode.

For playlists, use a property-based selector rather than first-item raw IDs.

Per-entry output template wins over kind defaults:

```text
video default:
%(title)s.%(ext)s

playlist / channel default:
%(playlist_title&{}|)s/%(playlist_index&{:03} - |)s%(title)s.%(ext)s
```

A channel URL (`@handle`, `/channel/…`, `/c/…`, `/user/…`) is recognized by
`core/channels.py`, pinned to `/videos` when no tab is given, and always uses
the property selector `bv*[height<=720]+ba/b[height<=720]/best` — never a
first-item raw id.

Do not invoke arbitrary user advanced arguments through a shell-concatenated command. Preserve argv-list execution and verify Windows quoting in tests.

---

## 8. Configuration changes

v3 target config adds/replaces:

```json
{
  "extra_ytdlp_args": [],
  "extra_ffmpeg_args": [],
  "theme": "system",
  "window": "1100x720",
  "table_columns": {}
}
```

Other existing download/cookie/subtitle/concurrency settings remain.

Compatibility:

- Old `extra_args` may seed `extra_ytdlp_args` if the new key is missing.
- Old `quality` and `audio_only` config values may be read for migration/default compatibility but should not drive the new Varia-style selector UI.
- Do not silently delete old config keys merely because they are no longer authoritative.

---

## 9. Implementation order recommended from here

The previous v2 plan is complete. For v3, use this order:

1. **Inspect actual source tree and protect baseline.** Confirm the current Tkinter app still matches the old handoff before editing.
2. **Add PySide6 dependency and v3-compatible config/model/DB fields.** Migrations first; no UI cutover yet.
3. **Implement `core/formats.py`.** Use offline JSON fixtures to normalize/group/label formats and build playlist-safe selectors.
4. **Extend command builder.** Support resolved selectors, custom templates, yt-dlp args, ffmpeg args, and v2 fallback.
5. **Build Qt application shell/theme.** System/Light/Dark, DPI-safe metrics, antialiased delegates.
6. **Build QTableView model/delegates.** Required columns, sorting/filtering, saved column state.
7. **Build Add/Edit format-resolution flow.** Varia-style grouped selector and output-template/advanced sections.
8. **Build workers/signals, active jobs, and per-job output buffers/dialog.** Do not embed the old log pane.
9. **Run smoke tests and real yt-dlp acceptance tests.** Verify process-tree kill, playlists, single video, audio, retry/error, custom templates/args.
10. **Only after AC pass, switch launchers to Qt.** Keep the Tkinter implementation recoverable until the user approves final cutover.

---

## 10. Verification commands / expectations

From project root:

```text
python -m compileall src run.py
python tools\smoke.py
python run.py
```

The smoke suite must be expanded for v3. It should operate on temp paths/copies and must never mutate the real DB during automated tests.

Required new coverage:

- v3 DB migrations run twice safely;
- resolved-format fixture parsing;
- Varia-style labels/groups;
- synthetic video+audio choices;
- playlist selector does not persist representative raw IDs;
- custom output template;
- global + per-entry yt-dlp args;
- ffmpeg args;
- legacy `quality` / `audio_only` fallback;
- config theme/table state roundtrip;
- Qt imports without launching a window.

Manual acceptance is defined in SRS AC-1 through AC-15.

---

## 11. Ground rules

- Do not edit/delete `legacy\`.
- Do not replace/delete `C:\bin\yt-dlp.exe`.
- Do not perform destructive DB migration.
- Do not manually clean `.downloaded.txt` archive files unless the user explicitly wants re-download behavior.
- Do not move SQLite work to worker threads.
- Do not use raw first-item format IDs as a playlist-wide guarantee.
- Do not reintroduce fixed quality chips as the main format UI.
- Do not reintroduce a permanent main-window yt-dlp log pane.
- Do not expose five visible status words; use the approved four-value display mapping plus separate error indication.
- Do not retire the working Tkinter UI until the Qt implementation passes the v3 acceptance criteria.

---

## 12. Documentation state

As of this handoff:

- `SRS.md` has been rewritten for the approved Qt v3 target.
- `SPEC.md` has been rewritten for the approved Qt v3 target.
- This handoff has been rewritten to distinguish the v2 deployed baseline from the v3 target.
- Older README/PLAN material may still describe v2/Tkinter and should be updated when those files are provided/available for the v3 implementation pass.
