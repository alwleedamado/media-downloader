#!/usr/bin/env python3
"""
yt_playlist_dl_gui.py - Tkinter GUI for the YouTube playlist downloader.

Features:
  * SQLite database storing the download list (URL + target directory).
    Shares the same yt_playlists.db as the console version.
  * Playlist table showing titles with colored statuses.
  * Live progress bar: percent, downloaded amount, speed, ETA, video x/y.
  * Buttons: add, download selected (multi-select), resume all, pause all,
    mark pending/done, remove - plus a scrolling yt-dlp log pane.
  * Simultaneous downloads: each playlist runs in its own background thread
    (up to MAX_CONCURRENT yt-dlp processes in parallel), each with its own
    progress row and Stop button.
  * Uses cookies.txt from the user's Downloads folder (if present).
  * Format selection: prefer 720p -> fall back to 1080p -> fall back to best.
  * Downloads English subtitles (manual and auto-generated) when available.
  * Enables yt-dlp remote components (EJS from GitHub) for YouTube JS solving.
  * Output template: %(playlist_title)s/%(playlist_index)s - %(title)s.%(ext)s

Requirements (assumed already installed):
  * yt-dlp on PATH (or yt-dlp.exe next to this script)
  * ffmpeg on PATH (merging + subtitle conversion)
  * tkinter (included in the standard Python Windows installer)

Usage:
  python yt_playlist_dl_gui.py     (or: yt_playlist_dl_gui)
"""

import queue
import re
import shutil
import sqlite3
import subprocess
import threading
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, simpledialog, ttk
from tkinter.scrolledtext import ScrolledText
import tkinter as tk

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

# Patterns for parsing yt-dlp --newline output (live progress).
PROGRESS_RE = re.compile(
    r"\[download\]\s+(?P<pct>\d+(?:\.\d+)?)% of\s+(?:~\s+)?(?P<size>\S+)"
    r"(?:\s+at\s+(?P<speed>\S+))?(?:\s+ETA\s+(?P<eta>[^\s\]]+))?"
)
ITEM_RE = re.compile(r"\[download\] Downloading item (\d+) of (\d+)")

# Maximum number of yt-dlp processes downloading at the same time.
MAX_CONCURRENT = 3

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


def find_ytdlp() -> str:
    """Locate the yt-dlp executable (next to script first, then PATH)."""
    local = SCRIPT_DIR / "yt-dlp.exe"
    if local.exists():
        return str(local)
    found = shutil.which("yt-dlp") or shutil.which("yt-dlp.exe")
    if not found:
        raise SystemExit("ERROR: yt-dlp not found. Place yt-dlp.exe next to this script.")
    return found


YTDLP = find_ytdlp()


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


def build_cmd(url: str, directory: str) -> list:
    """Build the yt-dlp command line for one playlist."""
    cmd = [
        YTDLP,
        "--remote-components", "ejs:github",           # external JS from yt-dlp/ejs
        "--cookies", str(COOKIES_FILE),                # cookies.txt in Downloads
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
        idx = cmd.index("--cookies")                   # drop cookies if missing
        del cmd[idx:idx + 2]
    return cmd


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
    return url


def display_title(row) -> str:
    return (row["title"] or row["url"])


class App:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title("YouTube Playlist Downloader")
        root.geometry("920x680")
        self.conn = db_connect()
        # Recover entries left in 'downloading' state by an earlier hard exit.
        self.conn.execute("UPDATE downloads SET status = 'paused' WHERE status = 'downloading'")
        self.conn.commit()
        self.q = queue.Queue()
        self.jobs = {}        # entry_id -> {"proc": Popen | None, "stop": bool}
        self.job_rows = {}    # entry_id -> per-download progress-row widgets
        self.sem = threading.Semaphore(MAX_CONCURRENT)
        self._build_ui()
        self.refresh_tree()
        self.root.after(100, self._poll)
        root.protocol("WM_DELETE_WINDOW", self._on_close)

    # ---------- UI construction ----------

    def _build_ui(self) -> None:
        pad = {"padx": 6, "pady": 4}

        toolbar = ttk.Frame(self.root)
        toolbar.pack(fill="x", padx=6, pady=(6, 2))
        self.btn_add = ttk.Button(toolbar, text="Add playlist", command=self.add_playlist)
        self.btn_download = ttk.Button(toolbar, text="Download selected", command=self.download_selected)
        self.btn_resume = ttk.Button(toolbar, text="Resume all", command=self.resume_all)
        self.btn_pause = ttk.Button(toolbar, text="Pause all", command=self.pause_all, state="disabled")
        self.btn_pending = ttk.Button(toolbar, text="Mark pending", command=lambda: self.set_selected_status("pending"))
        self.btn_done = ttk.Button(toolbar, text="Mark done", command=lambda: self.set_selected_status("done"))
        self.btn_remove = ttk.Button(toolbar, text="Remove", command=self.remove_selected)
        for b in (self.btn_add, self.btn_download, self.btn_resume, self.btn_pause,
                  self.btn_pending, self.btn_done, self.btn_remove):
            b.pack(side="left", padx=3)

        frame = ttk.Frame(self.root)
        frame.pack(fill="both", expand=True, padx=6, pady=4)
        self.tree = ttk.Treeview(frame, columns=("title", "status", "directory"),
                                 show="headings", selectmode="extended")
        vsb = ttk.Scrollbar(frame, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=vsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)
        self.tree.heading("title", text="Playlist")
        self.tree.heading("status", text="Status")
        self.tree.heading("directory", text="Directory")
        self.tree.column("title", width=280, stretch=True)
        self.tree.column("status", width=100, anchor="w", stretch=False)
        self.tree.column("directory", width=420, stretch=True)
        self.tree.tag_configure("done", foreground="green")
        self.tree.tag_configure("paused", foreground="#b05bab")
        self.tree.tag_configure("pending", foreground="#a06a00")
        self.tree.tag_configure("downloading", foreground="#0078d7")

        self.pframe = ttk.LabelFrame(self.root, text="Active downloads")
        self.pframe.pack(fill="x", padx=6, pady=2)
        self.lbl_idle = ttk.Label(self.pframe, text="No active downloads", foreground="#666666")
        self.lbl_idle.pack(anchor="w", padx=6, pady=2)

        self.log = ScrolledText(self.root, height=8, state="disabled",
                                font=("Consolas", 9), background="#111111",
                                foreground="#dddddd")
        self.log.pack(fill="both", padx=6, pady=4)

        self.lbl_state = ttk.Label(self.root, text="Idle", relief="sunken", anchor="w")
        self.lbl_state.pack(fill="x", side="bottom")

    # ---------- tree / db helpers ----------

    def refresh_tree(self) -> None:
        selected = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for row in self.conn.execute("SELECT * FROM downloads ORDER BY id"):
            self.tree.insert("", "end", iid=str(row["id"]),
                             values=(display_title(row), row["status"], row["directory"]),
                             tags=(row["status"],))
        for iid in selected:
            if self.tree.exists(iid):
                self.tree.selection_set(iid)
                self.tree.see(iid)
                break

    def _selected_row(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("No selection", "Select a playlist in the list first.",
                                parent=self.root)
            return None
        return self.conn.execute("SELECT * FROM downloads WHERE id = ?",
                                 (int(sel[0]),)).fetchone()

    def set_db_status(self, entry_id: int, status: str) -> None:
        finished = datetime.now().isoformat(timespec="seconds") if status == "done" else None
        self.conn.execute("UPDATE downloads SET status = ?, finished_at = ? WHERE id = ?",
                          (status, finished, entry_id))
        self.conn.commit()

    def _update_buttons(self) -> None:
        running = len(self.jobs)
        self.btn_pause["state"] = "normal" if running else "disabled"

    # ---------- download jobs (one background thread per playlist) ----------

    def _make_job_row(self, entry_id: int, title: str) -> None:
        self.lbl_idle.pack_forget()
        row = ttk.Frame(self.pframe)
        row.pack(fill="x", padx=6, pady=2)
        lbl_title = ttk.Label(row, text=title[:36], width=30, anchor="w")
        bar = ttk.Progressbar(row, mode="determinate", maximum=100)
        lbl_info = ttk.Label(row, text="-")
        btn = ttk.Button(row, text="Stop", width=6,
                         command=lambda: self.stop_job(entry_id))
        lbl_title.grid(row=0, column=0, sticky="w")
        bar.grid(row=0, column=1, sticky="ew", padx=4)
        lbl_info.grid(row=0, column=2, sticky="w")
        btn.grid(row=0, column=3, padx=4)
        row.columnconfigure(1, weight=1)
        self.job_rows[entry_id] = {"frame": row, "bar": bar, "info": lbl_info}

    def _remove_job_row(self, entry_id: int) -> None:
        widgets = self.job_rows.pop(entry_id, None)
        if widgets is not None:
            widgets["frame"].destroy()
        if not self.job_rows:
            self.lbl_idle.pack(anchor="w", padx=6, pady=2)

    def _update_job_row(self, entry_id: int, d: dict) -> None:
        widgets = self.job_rows.get(entry_id)
        if not widgets:
            return
        if d["pct"] is not None:
            widgets["bar"]["value"] = d["pct"]
        txt = (f"{d['pct']:.1f}% of {d['size']}"
               if d["pct"] is not None else d["size"])
        if d["speed"]:
            txt += f" at {d['speed']}"
        if d["eta"]:
            txt += f"  ETA {d['eta']}"
        if d["total"]:
            txt += f"   [video {d['item']}/{d['total']}]"
        widgets["info"].config(text=txt)

    def _start_jobs(self, entries: list) -> None:
        started = False
        for entry in entries:
            if entry["id"] in self.jobs or entry["status"] == "done":
                continue                                    # already running or finished
            self.jobs[entry["id"]] = {"proc": None, "stop": False}
            threading.Thread(target=self._job_main, args=(entry,), daemon=True).start()
            self.q.put(("rowstatus", entry["id"], "downloading"))
            started = True
        if started:
            self.lbl_state.config(text=f"{len(self.jobs)} download(s) running")
            self._update_buttons()

    def _job_main(self, entry) -> None:
        entry_id = entry["id"]
        with self.sem:                                      # cap parallel processes
            if self.jobs.get(entry_id, {}).get("stop"):
                self.q.put(("jobdone", entry_id, "paused"))
                return
            rc = self._run_one(entry)
        if rc in (0, 101):                                  # 101 = finished w/ ignored errors
            status = "done"
        else:
            status = "paused"
            self.q.put(("log", f"'{display_title(entry)}': yt-dlp exited with "
                              f"code {rc}; marked as paused", None))
        self.q.put(("jobdone", entry_id, status))

    def _run_one(self, entry) -> int:
        """Run yt-dlp for one entry, streaming parsed progress to the UI queue."""
        entry_id = entry["id"]
        self.q.put(("jobstart", entry_id, display_title(entry)))
        try:
            proc = subprocess.Popen(build_cmd(entry["url"], entry["directory"]),
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                    text=True, encoding="utf-8", errors="replace",
                                    bufsize=1)
        except OSError as exc:
            self.q.put(("log", f"ERROR starting yt-dlp: {exc}", None))
            return 1
        self.jobs[entry_id]["proc"] = proc
        state = {"pct": None, "size": "", "speed": "", "eta": "",
                 "item": None, "total": None}
        for line in proc.stdout:
            line = line.rstrip()
            if not line:
                continue
            m = ITEM_RE.search(line)
            if m:
                state["item"], state["total"] = int(m.group(1)), int(m.group(2))
                continue
            m = PROGRESS_RE.search(line)
            if m:
                state["pct"] = float(m.group("pct"))
                state["size"] = m.group("size")
                state["speed"] = m.group("speed") or ""
                state["eta"] = m.group("eta") or ""
                self.q.put(("progress", entry_id, dict(state)))
                continue
            if "Destination:" in line:
                state["pct"] = None
                self.q.put(("jobfile", entry_id,
                            "... " + line.split("Destination:", 1)[1].strip()[-80:]))
                continue
            self.q.put(("log", line, None))
        rc = proc.wait()
        self.jobs[entry_id]["proc"] = None
        return rc

    def stop_job(self, entry_id: int) -> None:
        job = self.jobs.get(entry_id)
        if job is not None:
            job["stop"] = True
            proc = job["proc"]
            if proc is not None:
                try:
                    proc.kill()
                except OSError:
                    pass

    def pause_all(self) -> None:
        for entry_id in list(self.jobs):
            self.stop_job(entry_id)
        self.lbl_state.config(text="Pausing...")

    # ---------- queue polling (main thread) ----------

    def _poll(self) -> None:
        try:
            while True:
                kind, a, b = self.q.get_nowait()
                if kind == "jobstart":
                    self._make_job_row(a, b)
                elif kind == "progress":
                    self._update_job_row(a, b)
                elif kind == "jobfile":
                    widgets = self.job_rows.get(a)
                    if widgets:
                        widgets["bar"]["value"] = 0
                        widgets["info"].config(text=b)
                elif kind == "log":
                    self._append_log(a)
                elif kind == "rowstatus" or kind == "jobdone":
                    self._apply_status(a, b)
                    if kind == "jobdone":
                        self._remove_job_row(a)
                        self.jobs.pop(a, None)
                elif kind == "title":
                    self.conn.execute("UPDATE downloads SET title = ? WHERE id = ?",
                                      (a, b))
                    self.conn.commit()
                    self.refresh_tree()
                elif kind == "refresh":
                    self.refresh_tree()
        except queue.Empty:
            pass
        if self.jobs or self.job_rows:
            self.lbl_state.config(text=f"{len(self.jobs) or len(self.job_rows)} download(s) running")
        elif self.lbl_state.cget("text") != "Idle":
            self.lbl_state.config(text="Idle")
            self._update_buttons()
            self.refresh_tree()
        self.root.after(100, self._poll)

    def _apply_status(self, entry_id: int, status: str) -> None:
        self.set_db_status(entry_id, status)
        if self.tree.exists(str(entry_id)):
            row = self.conn.execute("SELECT * FROM downloads WHERE id = ?",
                                    (entry_id,)).fetchone()
            self.tree.item(str(entry_id),
                           values=(display_title(row), status, row["directory"]),
                           tags=(status,))

    def _append_log(self, text: str) -> None:
        self.log.config(state="normal")
        self.log.insert("end", text + "\n")
        if int(self.log.index("end-1c").split(".")[0]) > 800:
            self.log.delete("1.0", "200.0")
        self.log.see("end")
        self.log.config(state="disabled")

    # ---------- button actions ----------

    def add_playlist(self) -> None:
        url = simpledialog.askstring("Add playlist", "Playlist URL:", parent=self.root)
        if not url or not url.strip():
            return
        url = url.strip()
        directory = filedialog.askdirectory(title="Target directory", parent=self.root)
        if not directory:
            return
        directory = str(Path(directory).resolve())
        Path(directory).mkdir(parents=True, exist_ok=True)
        cur = self.conn.execute(
            "INSERT INTO downloads (url, directory, title, status, added_at) "
            "VALUES (?, ?, NULL, 'pending', ?)",
            (url, directory, datetime.now().isoformat(timespec="seconds")),
        )
        self.conn.commit()
        new_id = cur.lastrowid
        self.refresh_tree()

        def fetch_title():
            title = get_playlist_title(url)
            if title != url:
                self.q.put(("title", title, new_id))

        threading.Thread(target=fetch_title, daemon=True).start()

    def download_selected(self) -> None:
        sel = self.tree.selection()
        if not sel:
            messagebox.showinfo("No selection", "Select one or more playlists first.",
                                parent=self.root)
            return
        entries = [self.conn.execute("SELECT * FROM downloads WHERE id = ?",
                                     (int(iid),)).fetchone() for iid in sel]
        self._start_jobs(entries)

    def resume_all(self) -> None:
        rows = self.conn.execute(
            "SELECT * FROM downloads WHERE status != 'done' ORDER BY id").fetchall()
        if not rows:
            messagebox.showinfo("Nothing to do", "All downloads are complete.",
                                parent=self.root)
            return
        self._start_jobs(rows)

    def set_selected_status(self, status: str) -> None:
        row = self._selected_row()
        if row is None:
            return
        if row["id"] in self.jobs:
            messagebox.showwarning("Busy", f"'{display_title(row)}' is currently "
                                   "downloading; pause it first.", parent=self.root)
            return
        self.set_db_status(row["id"], status)
        self.refresh_tree()

    def remove_selected(self) -> None:
        row = self._selected_row()
        if row is None:
            return
        if row["id"] in self.jobs:
            messagebox.showwarning("Busy", f"'{display_title(row)}' is currently "
                                   "downloading; pause it first.", parent=self.root)
            return
        if not messagebox.askyesno("Remove", f"Remove '{display_title(row)}' from the list?",
                                   parent=self.root):
            return
        self.conn.execute("DELETE FROM downloads WHERE id = ?", (row["id"],))
        self.conn.commit()
        self.refresh_tree()

    def _on_close(self) -> None:
        for job in self.jobs.values():
            job["stop"] = True
            if job["proc"] is not None:
                try:
                    job["proc"].kill()
                except OSError:
                    pass
        self.conn.close()
        self.root.destroy()


def main() -> None:
    root = tk.Tk()
    try:
        ttk.Style().theme_use("vista")
    except tk.TclError:
        pass
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
