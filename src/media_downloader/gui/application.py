"""Qt application bootstrap."""

from PySide6.QtWidgets import QApplication, QMessageBox

from . import theme as C
from ..constants import APP_NAME
from .main_window import MainWindow


def run(config, ytdlp, conn):
    app = QApplication.instance() or QApplication([])
    app.setApplicationName(APP_NAME)
    C.theme.apply(app, str(config.get("theme") or "system"))

    try:
        conn = _ensure_connection(config)
        window = MainWindow(config, ytdlp, conn)
    except Exception as exc:
        QMessageBox.critical(
            None, APP_NAME,
            f"The application could not start.\n\n{exc}")
        raise

    window.show()
    return app.exec()


def _ensure_connection(config):
    from ..core import db

    return db.connect()


def report_missing_ytdlp(message):
    app = QApplication.instance() or QApplication([])
    C.theme.apply(app, "dark")
    QMessageBox.critical(None, APP_NAME, message)
