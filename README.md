# Media Downloader v3

A queue-first Windows download console for playlists and single videos,
powered by `yt-dlp` and ffmpeg, built with **PySide6 / Qt Widgets**.

v3 replaces the v2 Tkinter front-end (kept recoverable in git history; the
original v1 scripts remain untouched under `legacy\`). The database,
launching habits, and proven downloader behavior carry over unchanged.

```
C:\bin\media-downloader\
├── run.py                     zero-install entry point
├── media_downloader_gui.cmd   launcher (uses .venv when present)
├── .venv\                     Python environment with PySide6
├── yt_playlists.db            your download list (additively migrated)
├── config.json                settings (theme, columns, args, …)
├── docs\                      SRS, SPEC, HANDOFF (authority for v3)
├── tools\smoke.py             offline test suite + fixtures
├── legacy\                    v1 scripts — untouched
└── src\media_downloader\      core (Qt-free) + gui (PySide6)
```

## Launch

- `media_downloader_gui.cmd`, or
- `python run.py` (preferably with `.venv\Scripts\python.exe`), or
- `media-downloader` from any shell (PATH shim in `C:\bin`).

Dependencies: `PySide6` (in `.venv`), `yt-dlp.exe` (discovered from config
override → app folder → `C:\bin` → PATH; NOT part of the app), `ffmpeg` on PATH.

## The console

- **Transfer table (hero)** — FDM-inspired columns:
  `Name · Status · Progress · Size · Speed · ETA · Format · Items · Added · Destination`.
  Sortable, resizable, reorderable; show/hide columns and persist layout via a
  right-click on the header. Status shows only `-`, `Downloading`, `Paused`,
  `Completed`; failed rows show `-` plus a red warning marker, a tooltip with
  the stored yt-dlp error, and stay retryable.
- **Filter chips** — `All / Active / Paused / Completed / Errors` plus search
  over title, URL, and folder.
- **Active downloads** — one card per running job: file progress, thin
  playlist-overall bar, size/speed/ETA, `video N/M`, Pause. Auto-hides when idle.
- **Status band** — totals left, `N active · speed` right.
- **No log pane.** Right-click a row → *Show yt-dlp output…* opens a modeless
  per-job popup (Follow / Copy / Save / Clear). *Show effective command…*
  reveals the exact argv list yt-dlp will receive.

Keyboard: `Ctrl+N` add · `Ctrl+F` search · `Enter` start/resume · `Del` remove ·
`F5` refresh · `Esc` clear search.

## Varia-style format picker

Add/Edit resolves the URL's real formats first (no network on the GUI thread;
fails soft to `Automatic / Best available` with Retry). Choices are grouped:

```
Automatic · Best available
Video + Audio   1080p · MP4 · H.264 · 60 fps · ~412 MB
Video only      2160p · WEBM · VP9 · 60 fps · ~1.5 GB
Audio only      M4A · AAC · 130 kbps · 11.6 MB
```

- Single videos may persist concrete selectors (`136+140`).
- Playlists persist a resilient property-based selector
  (`bv*[height<=1080][ext=mp4]+ba/b[height<=1080][ext=mp4]/…`) — never raw
  first-item IDs.
- Legacy v2 rows (`quality` / `audio_only`) keep working through derived
  selectors until edited.
- Per-entry output template with preview and per-entry yt-dlp/ffmpeg args are
  under the dialog's Advanced section, with an effective-command preview.

## Themes

System / Light / Dark — cycle with the ◐ button or pick in Settings →
Appearance. Switching is live and persists.

## Configuration

`config.json` (GUI Settings writes it): default directory, cookies file or
`cookies-from-browser`, subtitles + languages, metadata/thumbnail embedding,
rate limit, concurrent fragments, max parallel downloads, global extra yt-dlp
and ffmpeg args, yt-dlp path override, `theme`, `window`, `table_columns`.
Use **Import…** next to the cookie file setting to copy a cookie file into the
app folder — the stored path then points at that in-app copy (portable across
moves of the folder). Legacy v2 keys (`quality`, `audio_only`, `extra_args`)
are preserved and used only for compatibility.

## Development

- `python tools\smoke.py` — offline checks: config compatibility, additive DB
  migration (twice, on a copy), format resolution/labels/selectors against
  checked-in fixtures, command building (all layering rules), line
  classification, argument tokenizer, Qt imports. Never touches the real DB.
- Env overrides for tests: `MEDIA_DOWNLOADER_DB`, `MEDIA_DOWNLOADER_CONFIG`.
- Design authority: `docs\SRS.md`, `docs\SPEC.md`, `docs\HANDOFF.md`.
