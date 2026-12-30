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

    from .core.ytdlp import prune_stale_extraction_dirs

    # yt-dlp is a PyInstaller one-file exe; killed runs leave _MEI* dirs that
    # pile up in %TEMP% until extraction fails with a full disk.
    try:
        prune_stale_extraction_dirs()
    except Exception:
        pass

    try:
        import yt_dlp  # noqa: F401
    except ImportError:
        C.theme.apply(app, "dark")
        QMessageBox.critical(
            None, APP_NAME,
            "yt-dlp is not installed. Install project dependencies and try again.")
        return 1

    ytdlp = "python"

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
