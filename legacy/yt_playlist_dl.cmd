@echo off
rem Launcher shim: runs the Python downloader from any shell (cmd or PowerShell).
python -x "%~f0\..\yt_playlist_dl.py" %*
