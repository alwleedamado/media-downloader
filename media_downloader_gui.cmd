@echo off
rem Launcher: runs the media-downloader Qt GUI via the project venv when present.
set "PY=%~dp0.venv\Scripts\pythonw.exe"
if not exist "%PY%" set "PY=%~dp0.venv\Scripts\python.exe"
if not exist "%PY%" set "PY=python"
start "" "%PY%" "%~dp0run.py" %*
