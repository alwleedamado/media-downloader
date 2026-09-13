"""Entry point: wires config, yt-dlp, database, and launches the Qt GUI."""

from . import __version__


def main(argv=None):
    from PySide6.QtWidgets import QApplication, QMessageBox

    app = QApplication.instance() or QApplication([])
    app.setApplicationName("Media Downloader")

    from .config import Config
    from .constants import APP_NAME
    from .gui import theme as C

    app.setApplicationName(APP_NAME)
    config = Config()

    from .core.ytdlp import find_ytdlp

    try:
        ytdlp = find_ytdlp(config)
    except SystemExit as exc:
        C.theme.apply(app, "dark")
        QMessageBox.critical(None, APP_NAME, str(exc))
        return 1

    from .core import db as database

    try:
        conn = database.connect()
        database.recover_stuck(conn)
    except Exception as exc:
        C.theme.apply(app, "dark")
        QMessageBox.critical(
            None, APP_NAME,
            "The download database is locked or unreadable.\n\n"
            "Close any other running copy of Media Downloader "
            "(including the legacy tool) and try again.\n\n"
            f"{exc}")
        return 1

    from .gui.application import run as run_gui

    try:
        run_gui(config, ytdlp, conn)
    finally:
        conn.close()
    return 0
