"""Theme tokens, System/Light/Dark palettes, and the application style sheet."""

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPalette

DARK = {
    "window": "#101419",
    "surface": "#171C22",
    "raised": "#202731",
    "hover": "#262F3B",
    "border": "#2D3641",
    "text": "#E9EEF4",
    "text_dim": "#929EAA",
    "text_faint": "#5C6875",
    "accent": "#E8A33D",
    "accent_hover": "#F2B44E",
    "accent_press": "#C98D2E",
    "accent_dim": "#4A3A1F",
    "accent_text": "#171106",
    "ok": "#57AB5A",
    "paused": "#A78BFA",
    "error": "#F0645D",
    "pending": "#9AA7B4",
    "log_bg": "#0D1014",
}

LIGHT = {
    "window": "#F5F7FA",
    "surface": "#FFFFFF",
    "raised": "#EEF2F6",
    "hover": "#E3E9EF",
    "border": "#D9E0E7",
    "text": "#19222C",
    "text_dim": "#647281",
    "text_faint": "#9AA6B2",
    "accent": "#B7680A",
    "accent_hover": "#C97713",
    "accent_press": "#9C5A08",
    "accent_dim": "#F3E3C4",
    "accent_text": "#FFFFFF",
    "ok": "#25863C",
    "paused": "#7457C8",
    "error": "#C83C36",
    "pending": "#647281",
    "log_bg": "#FFFFFF",
}

FONT_FAMILY = "Segoe UI"
MONO_CANDIDATES = ("Cascadia Mono", "Consolas")
ROW_HEIGHT = 28
RADIUS = 6

PRIMARY_BUTTON = "primary-button"
DANGER_BUTTON = "danger-button"

QSS_TEMPLATE = """
QWidget { background: @window; color: @text; font-size: 9pt; }
QMainWindow, QDialog { background: @window; }
QLabel { background: transparent; }
QLabel[dim="true"] { color: @text_dim; }
QLabel[heading="true"] { color: @text_dim; font-weight: 600; }
QLabel[title="true"] { font-size: 11pt; font-weight: 600; }
QLabel[mono="true"] { font-family: "@mono"; }
QLabel[danger="true"] { color: @error; }

QPushButton {
    background: @raised; border: 1px solid @border; border-radius: @radius;
    padding: 5px 12px;
}
QPushButton:hover { background: @hover; }
QPushButton:pressed { background: @border; }
QPushButton:disabled { background: @surface; color: @text_faint; }
QPushButton:focus { border-color: @accent; }
QPushButton#[PRIMARY] {
    background: @accent; color: @accent_text; border-color: @accent;
    font-weight: 600;
}
QPushButton#[PRIMARY]:hover { background: @accent_hover; }
QPushButton#[PRIMARY]:pressed { background: @accent_press; }
QPushButton#[PRIMARY]:disabled { background: @surface; color: @text_faint; }
QPushButton#[DANGER] {
    background: @error; color: #FFFFFF; border-color: @error; font-weight: 600;
}
QPushButton#flat { border: none; background: transparent; }
QPushButton#chip {
    border-radius: @radius; padding: 3px 10px; color: @text_dim;
}
QPushButton#chip:checked {
    background: @accent_dim; color: @text; border-color: @accent;
    font-weight: 600;
}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox {
    background: @raised; border: 1px solid @border; border-radius: @radius;
    padding: 3px 6px; selection-background-color: @accent_dim;
}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus { border-color: @accent; }
QLineEdit[search="true"] { background: @surface; }

QComboBox {
    background: @raised; border: 1px solid @border; border-radius: @radius;
    padding: 3px 8px;
}
QComboBox:hover { background: @hover; }
QComboBox:focus { border-color: @accent; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background: @raised; color: @text; border: 1px solid @border;
    selection-background-color: @accent_dim; selection-color: @text;
    outline: none;
}

QCheckBox, QRadioButton { background: transparent; spacing: 6px; }
QCheckBox::indicator, QRadioButton::indicator { width: 15px; height: 15px; }

QTableView {
    background: @surface; alternate-background-color: @surface;
    border: 1px solid @border; gridline-color: transparent;
    selection-background-color: @accent_dim; selection-color: @text;
    outline: none;
}
QTableView::item { padding: 0px 6px; border: none; }
QHeaderView::section {
    background: @window; color: @text_dim; border: none;
    border-right: 1px solid @border; border-bottom: 1px solid @border;
    padding: 5px 6px; font-weight: 600;
}
QHeaderView::section:hover { color: @accent; }

QProgressBar {
    background: @raised; border: none; border-radius: 4px;
    text-align: center; color: transparent; height: 10px;
}
QProgressBar::chunk { background: @accent; border-radius: 4px; }
QProgressBar[thin="true"] { height: 3px; border-radius: 1px; background: @border; }
QProgressBar[thin="true"]::chunk { border-radius: 1px; }

QScrollBar:vertical { background: transparent; width: 11px; margin: 0; }
QScrollBar::handle:vertical { background: @border; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: @text_faint; }
QScrollBar:horizontal { background: transparent; height: 11px; margin: 0; }
QScrollBar::handle:horizontal { background: @border; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QMenu { background: @raised; border: 1px solid @border; padding: 4px; }
QMenu::item { padding: 5px 22px 5px 10px; border-radius: 4px; }
QMenu::item:selected { background: @hover; }
QMenu::item:disabled { color: @text_faint; }
QMenu::separator { height: 1px; background: @border; margin: 4px 6px; }

QListWidget {
    background: @surface; border: 1px solid @border; outline: none;
}
QListWidget::item { padding: 7px 10px; border-radius: @radius; }
QListWidget::item:selected { background: @accent_dim; color: @text; }

QToolTip {
    background: @raised; color: @text; border: 1px solid @border;
    padding: 4px 6px;
}
QStatusBar { background: @window; color: @text_dim; }
QStatusBar::item { border: none; }
QSplitter::handle { background: @border; }
"""


def _detect_system_dark():
    try:
        scheme = QGuiApplication_styleHints_colorScheme()
    except Exception:
        return True
    return scheme != Qt.ColorScheme.Light


def QGuiApplication_styleHints_colorScheme():
    from PySide6.QtGui import QGuiApplication

    return QGuiApplication.styleHints().colorScheme()


def mono_family(app):
    from PySide6.QtGui import QFontDatabase

    families = set(QFontDatabase.families())
    for name in MONO_CANDIDATES:
        if name in families:
            return name
    return "Consolas"


class ThemeManager(QObject):
    themeChanged = Signal(str)

    def __init__(self):
        super().__init__()
        self.requested = "system"
        self.effective = "dark"
        self.tokens = dict(DARK)
        self.mono = "Consolas"

    def effective_mode(self, requested):
        if requested == "light":
            return "light"
        if requested == "dark":
            return "dark"
        return "dark" if _detect_system_dark() else "light"

    def apply(self, app, mode):
        self.requested = mode if mode in ("system", "light", "dark") else "system"
        self.effective = self.effective_mode(self.requested)
        self.tokens = dict(DARK if self.effective == "dark" else LIGHT)
        self.mono = mono_family(app)

        app.setStyle("Fusion")
        palette = self._palette()
        app.setPalette(palette)
        font = QFont(FONT_FAMILY, 9)
        app.setFont(font)
        app.setStyleSheet(self._stylesheet())
        self.themeChanged.emit(self.effective)

    def _palette(self):
        palette = QPalette()
        tokens = self.tokens
        palette.setColor(QPalette.Window, QColor(tokens["window"]))
        palette.setColor(QPalette.WindowText, QColor(tokens["text"]))
        palette.setColor(QPalette.Base, QColor(tokens["surface"]))
        palette.setColor(QPalette.AlternateBase, QColor(tokens["raised"]))
        palette.setColor(QPalette.Text, QColor(tokens["text"]))
        palette.setColor(QPalette.Button, QColor(tokens["raised"]))
        palette.setColor(QPalette.ButtonText, QColor(tokens["text"]))
        palette.setColor(QPalette.Highlight, QColor(tokens["accent_dim"]))
        palette.setColor(QPalette.HighlightedText, QColor(tokens["text"]))
        palette.setColor(QPalette.ToolTipBase, QColor(tokens["raised"]))
        palette.setColor(QPalette.ToolTipText, QColor(tokens["text"]))
        palette.setColor(QPalette.PlaceholderText, QColor(tokens["text_faint"]))
        return palette

    def _stylesheet(self):
        tokens = self.tokens
        qss = QSS_TEMPLATE
        replacements = {
            "@window": tokens["window"], "@surface": tokens["surface"],
            "@raised": tokens["raised"], "@hover": tokens["hover"],
            "@border": tokens["border"], "@text": tokens["text"],
            "@text_dim": tokens["text_dim"], "@text_faint": tokens["text_faint"],
            "@accent": tokens["accent"], "@accent_hover": tokens["accent_hover"],
            "@accent_press": tokens["accent_press"],
            "@accent_dim": tokens["accent_dim"],
            "@accent_text": tokens["accent_text"], "@ok": tokens["ok"],
            "@paused": tokens["paused"], "@error": tokens["error"],
            "@pending": tokens["pending"], "@log_bg": tokens["log_bg"],
            "@radius": f"{RADIUS}px", "@mono": self.mono,
            "@PRIMARY": PRIMARY_BUTTON, "@DANGER": DANGER_BUTTON,
        }
        for key, value in sorted(replacements.items(),
                                 key=lambda item: len(item[0]), reverse=True):
            qss = qss.replace(key, value)
        return qss

    def qcolor(self, key):
        return QColor(self.tokens.get(key, self.tokens["text"]))


theme = ThemeManager()
