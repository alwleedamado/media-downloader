#!/usr/bin/env python3
"""
yt_playlist_dl.py - Interactive YouTube playlist downloader.

Features:
  * SQLite database storing the download list (URL + target directory).
  * Keyboard-navigable list showing playlist titles with colored statuses.
  * Live progress bar: percent, downloaded amount, speed and ETA.
  * Hotkeys for download operations (download, resume all, mark done, ...).
  * Uses cookies.txt from the user's Downloads folder (if present).
  * Format selection: prefer 720p -> fall back to 1080p -> fall back to best.
  * Downloads English subtitles (manual and auto-generated) when available.
  * Enables yt-dlp remote components (EJS from GitHub) for YouTube JS solving.

Controls:
  Up/Down, Home/End   navigate the list
  Enter / s           download the selected playlist now
  r                   resume all pending & paused playlists
  a                   add a new playlist
  p                   mark selected as pending (re-download)
  d                   mark selected as done (skip)
  Delete              remove selected from the list (press twice to confirm)
  q / Esc             quit
  Ctrl+C (while downloading)  pause and return to the list

Requirements (assumed already installed):
  * yt-dlp on PATH (or yt-dlp.exe next to this script)
  * ffmpeg on PATH (for merging video/audio and converting subtitles)
  * Windows (keyboard input uses msvcrt)
"""

import os
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
from pathlib import Path

os.system("")  # enable ANSI escape sequences in the Windows console

SCRIPT_DIR = Path(__file__).resolve().parent
DB_PATH = SCRIPT_DIR / "yt_playlists.db"
COOKIES_FILE = Path.home() / "Downloads" / "cookies.txt"

# Prefer 720p; if not available prefer 1080p; otherwise take the best available.
FORMAT_SELECTOR = (
    "bestvideo[height=720]+bestaudio/"
    "best[height=720]/"
    "bestvideo[height=1080]+bestaudio/"
    "best[height=1080]/"
    "bestvideo+bestaudio/"
    "best"
)

# Patterns for parsing yt-dlp --newline output (live progress bar).
PROGRESS_RE = re.compile(
    r"\[download\]\s+(?P<pct>\d+(?:\.\d+)?)% of\s+(?:~\s+)?(?P<size>\S+)"
    r"(?:\s+at\s+(?P<speed>\S+))?(?:\s+ETA\s+(?P<eta>[^\s\]]+))?"
)
ITEM_RE = re.compile(r"\[download\] Downloading item (\d+) of (\d+)")

SCHEMA = """
CREATE TABLE IF NOT EXISTS downloads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    url         TEXT NOT NULL UNIQUE,
    directory   TEXT NOT NULL,
    title       TEXT,
    status      TEXT NOT NULL DEFAULT 'pending',
    added_at    TEXT NOT NULL,
    finished_at TEXT
);
"""

YTDLP = ""

# ANSI escape helpers / colors.
CLEAR = "\x1b[2K\r"
REV = "\x1b[7m"
DIM = "\x1b[2m"
BOLD = "\x1b[1m"
GREEN = "\x1b[32m"
RESET = "\x1b[0m"
STATUS_COLORS = {
    "pending": "\x1b[33m",      # yellow
    "downloading": "\x1b[36m",  # cyan
    "paused": "\x1b[35m",       # magenta
    "done": "\x1b[32m",         # green
}


def find_ytdlp() -> str:
    """Locate the yt-dlp executable (next to script first, then PATH)."""
    local = SCRIPT_DIR / "yt-dlp.exe"
    if local.exists():
        return str(local)
    found = shutil.which("yt-dlp") or shutil.which("yt-dlp.exe")
    if not found:
        sys.exit("ERROR: yt-dlp not found. Install it or place yt-dlp.exe next to this script.")
    return found


def db_connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute(SCHEMA)
    # Migrate older databases: add the 'title' column if it is missing.
    cols = {row[1] for row in conn.execute("PRAGMA table_info(downloads)")}
    if "title" not in cols:
        conn.execute("ALTER TABLE downloads ADD COLUMN title TEXT")
        conn.commit()
    return conn


def get_playlist_title(url: str) -> str:
    """Ask yt-dlp for the playlist title (fast flat extraction, no downloads)."""
    cmd = [YTDLP, "--flat-playlist", "--playlist-items", "1", "--no-warnings",
           "--print", "%(playlist_title)s"]
    if COOKIES_FILE.exists():
        cmd += ["--cookies", str(COOKIES_FILE)]
    cmd.append(url)
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True,
                              encoding="utf-8", errors="replace", timeout=120)
        lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
        if proc.returncode == 0 and lines and lines[-1] not in ("NA", ""):
            return lines[-1][:80]
    except Exception:
        pass
    return url  # fall back to the URL if the title cannot be fetched


def add_download(conn: sqlite3.Connection) -> None:
    print(f"\n{BOLD}Add playlist{RESET}  (empty URL cancels)")
    url = input("Playlist URL: ").strip()
    if not url:
        print("Cancelled.")
        return
    directory = input("Target directory: ").strip()
    if not directory:
        print("Cancelled.")
        return
    directory = str(Path(os.path.expandvars(directory)).expanduser().resolve())
    try:
        Path(directory).mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        print(f"Cannot create directory '{directory}': {exc}")
        input("Press Enter to continue...")
        return
    print("Fetching playlist title...", flush=True)
    title = get_playlist_title(url)
    try:
        conn.execute(
            "INSERT INTO downloads (url, directory, title, status, added_at) "
            "VALUES (?, ?, ?, 'pending', ?)",
            (url, directory, title, datetime.now().isoformat(timespec="seconds")),
        )
        conn.commit()
        print(f"Added: {title}")
    except sqlite3.IntegrityError:
        print("That URL is already in the download list.")
    input("Press Enter to continue...")


def set_status(conn: sqlite3.Connection, entry_id: int, status: str) -> None:
    finished = datetime.now().isoformat(timespec="seconds") if status == "done" else None
    conn.execute("UPDATE downloads SET status = ?, finished_at = ? WHERE id = ?",
                 (status, finished, entry_id))
    conn.commit()


def display_title(row) -> str:
    return (row["title"] or row["url"]).replace("\n", " ")


def read_key() -> str:
    """Read a single key press (Windows console)."""
    import msvcrt
    ch = msvcrt.getwch()
    if ch in ("\x00", "\xe0"):  # special keys arrive as a two-char sequence
        ch2 = msvcrt.getwch()
        return {"H": "up", "P": "down", "G": "home", "O": "end", "S": "delete"}.get(ch2, "")
    if ch in ("\r", "\n"):
        return "enter"
    if ch == "\x1b":
        return "esc"
    return ch.lower()


def draw_list(rows, sel: int, message: str = "") -> None:
    print("\x1b[H\x1b[2J", end="")  # clear screen, cursor home
    cols = shutil.get_terminal_size().columns
    width = max(20, cols - 20)
    print(f"{BOLD}YouTube Playlist Downloader{RESET}  {DIM}{DB_PATH}{RESET}\n")
    if not rows:
        print(f"{DIM}  List is empty - press 'a' to add a playlist.{RESET}\n")
    for i, row in enumerate(rows):
        color = STATUS_COLORS.get(row["status"], "")
        title = display_title(row)[:width]
        marker = f"{REV} > {RESET}" if i == sel else "   "
        print(f"{marker}{title:<{width}} {color}{row['status']:<11}{RESET}")
    if rows:
        row = rows[sel]
        print(f"\n{DIM}  {row['directory']}\n  {row['url']}{RESET}")
    print()
    if message:
        print(f"{message}\n")
    print(f"{DIM} [Up/Down] navigate  [Enter/s] download  [r] resume all  [a] add  "
          f"[p] pending  [d] done  [Del] remove  [q] quit{RESET}")


def build_cmd(url: str, directory: str) -> list:
    """Build the yt-dlp command line for one playlist."""
    cmd = [
        YTDLP,
        "--remote-components", "ejs:github",           # external JS from yt-dlp/ejs on GitHub
        "--cookies", str(COOKIES_FILE),                # cookies.txt in the Downloads folder
        "-f", FORMAT_SELECTOR,                         # 720p -> 1080p -> best
        "--merge-output-format", "mp4",
        "--sub-langs", "en.*,en-orig",                 # English subtitles
        "--write-subs",
        "--write-auto-subs",
        "--sub-format", "srt/best",
        "--convert-subs", "srt",
        "--download-archive", str(Path(directory) / ".downloaded.txt"),
        "-o", str(Path(directory) / "%(playlist_title)s/%(playlist_index)s - %(title)s.%(ext)s"),
        "--windows-filenames",
        "--newline",
        "--ignore-errors",
        "--no-overwrites",
        "--continue",
        "--concurrent-fragments", "4",
        url,
    ]
    if not COOKIES_FILE.exists():
        idx = cmd.index("--cookies")                   # drop cookies if file missing
        del cmd[idx:idx + 2]
    return cmd


def draw_progress(state: dict) -> None:
    """Redraw a single-line progress bar: [bar] pct of size at speed ETA."""
    cols = shutil.get_terminal_size().columns - 1
    pct = state.get("pct")
    info = ""
    if state.get("size"):
        info += f" {state['size']}"
    if state.get("speed"):
        info += f" at {state['speed']}"
    if state.get("eta"):
        info += f" ETA {state['eta']}"
    if state.get("total"):
        info += f"  [video {state['item']}/{state['total']}]"
    if pct is None:  # size not known yet - just show what we have
        text = (state.get("file", "") + info)[:cols]
        sys.stdout.write(CLEAR + text)
        sys.stdout.flush()
        return
    info = f" {pct:5.1f}% of{info}"
    bar_w = max(10, cols - len(info) - 4)
    filled = int(bar_w * min(pct, 100.0) / 100)
    bar = "#" * filled + "-" * (bar_w - filled)
    sys.stdout.write(CLEAR + f"[{bar}]{info}"[:cols])
    sys.stdout.flush()


def run_download(entry, conn: sqlite3.Connection) -> bool:
    """Run yt-dlp for one entry with a live progress bar.
    Returns True on success, False if paused or failed."""
    print(f"\n{BOLD}Downloading:{RESET} {display_title(entry)}")
    print(f"{DIM}->{entry['directory']}{RESET}  (Ctrl+C to pause)\n")
    cmd = build_cmd(entry["url"], entry["directory"])
    set_status(conn, entry["id"], "downloading")
    state = {"pct": None, "size": "", "speed": "", "eta": "",
             "item": None, "total": None, "file": ""}
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                            text=True, encoding="utf-8", errors="replace", bufsize=1)
    try:
        for line in proc.stdout:
            line = line.rstrip()
            if not line:
                continue
            m = ITEM_RE.search(line)
            if m:
                state["item"], state["total"] = m.group(1), m.group(2)
                continue
            m = PROGRESS_RE.search(line)
            if m:
                state["pct"] = float(m.group("pct"))
                state["size"] = m.group("size")
                state["speed"] = m.group("speed") or ""
                state["eta"] = m.group("eta") or ""
                draw_progress(state)
                continue
            if "Destination:" in line:
                state["file"] = "... " + line.split("Destination:", 1)[1].strip()[-60:]
                state["pct"] = None
                draw_progress(state)
                continue
            sys.stdout.write(CLEAR + line + "\n")      # other yt-dlp messages
            sys.stdout.flush()
    except KeyboardInterrupt:
        try:
            proc.kill()
            proc.wait()
        except OSError:
            pass
        sys.stdout.write(CLEAR)
        set_status(conn, entry["id"], "paused")
        print(f"\n** Paused: {display_title(entry)} **")
        input("Press Enter to return to the list...")
        return False
    proc.wait()
    sys.stdout.write(CLEAR)
    if proc.returncode in (0, 101):  # 101 = finished with ignored errors
        set_status(conn, entry["id"], "done")
        print(f"{GREEN}Finished: {display_title(entry)}{RESET}")
        input("Press Enter to continue...")
        return True
    set_status(conn, entry["id"], "paused")
    print(f"yt-dlp exited with code {proc.returncode}; entry marked as paused.")
    input("Press Enter to continue...")
    return False


def resume_all(conn: sqlite3.Connection) -> str:
    rows = conn.execute(
        "SELECT * FROM downloads WHERE status != 'done' ORDER BY id"
    ).fetchall()
    if not rows:
        return "Nothing to resume - all downloads are complete."
    for entry in rows:
        if not run_download(entry, conn):
            break  # user paused or error; back to the list
    return ""


def tui(conn: sqlite3.Connection) -> None:
    sel = 0
    message = ""
    confirm_delete = False
    while True:
        rows = conn.execute("SELECT * FROM downloads ORDER BY id").fetchall()
        if sel >= len(rows):
            sel = max(0, len(rows) - 1)
        draw_list(rows, sel, message)
        message = ""
        key = read_key()
        if key in ("q", "esc"):
            break
        elif key == "up":
            sel = max(0, sel - 1)
        elif key == "down":
            sel = min(max(0, len(rows) - 1), sel + 1)
        elif key == "home":
            sel = 0
        elif key == "end":
            sel = max(0, len(rows) - 1)
        elif key in ("enter", "s"):
            if rows:
                run_download(rows[sel], conn)
        elif key == "r":
            message = resume_all(conn)
        elif key == "a":
            add_download(conn)
        elif key == "p":
            if rows:
                set_status(conn, rows[sel]["id"], "pending")
        elif key == "d":
            if rows:
                set_status(conn, rows[sel]["id"], "done")
        elif key == "delete":
            if rows:
                if confirm_delete:
                    conn.execute("DELETE FROM downloads WHERE id = ?",
                                 (rows[sel]["id"],))
                    conn.commit()
                    message = "Removed."
                    confirm_delete = False
                else:
                    confirm_delete = True
                    message = (f"Press Delete again to remove "
                               f"'{display_title(rows[sel])}'")
            continue
        if key != "delete":
            confirm_delete = False


def main() -> None:
    global YTDLP
    YTDLP = find_ytdlp()
    conn = db_connect()
    # Recover entries left in 'downloading' state by an earlier hard exit.
    conn.execute("UPDATE downloads SET status = 'paused' WHERE status = 'downloading'")
    conn.commit()
    try:
        tui(conn)
    except (KeyboardInterrupt, EOFError):
        pass
    finally:
        conn.close()
        print("\nBye!")


if __name__ == "__main__":
    main()
