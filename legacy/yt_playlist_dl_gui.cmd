@echo off
rem Launcher shim: runs the Tkinter GUI downloader from any shell.
python -x "%~f0\..\yt_playlist_dl_gui.py" %*
