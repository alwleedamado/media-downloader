"""Theme tokens, System/Light/Dark palettes, and the application style sheet."""

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor, QFont, QPalette

DARK = {
    "window": "#1B1E20",
    "surface": "#232629",
    "raised": "#31363B",
    "hover": "#3A4046",
    "border": "#454A4F",
    "text": "#EFF0F1",
    "text_dim": "#BDC3C7",
    "text_faint": "#7F8C98",
    "accent": "#3DAEE9",
    "accent_hover": "#58BCEF",
    "accent_press": "#2980B9",
    "accent_dim": "#1E4C62",
    "accent_text": "#FFFFFF",
    "ok": "#27AE60",
    "paused": "#F6C342",
    "error": "#DA4453",
    "pending": "#BDC3C7",
    "log_bg": "#171A1C",
}

LIGHT = {
    "window": "#EFF0F1",
    "surface": "#FCFDFD",
    "raised": "#FCFDFD",
    "hover": "#E8F3F8",
    "border": "#CBD0D3",
    "text": "#232629",
    "text_dim": "#4D4D4D",
    "text_faint": "#8A9297",
    "accent": "#3DAEE9",
    "accent_hover": "#58BCEF",
    "accent_press": "#2980B9",
    "accent_dim": "#DDF3FC",
    "accent_text": "#FFFFFF",
    "ok": "#27AE60",
    "paused": "#C58A00",
    "error": "#DA4453",
    "pending": "#5F6A70",
    "log_bg": "#FFFFFF",
}

FONT_FAMILY = "Noto Sans"
MONO_CANDIDATES = ("JetBrains Mono", "Cascadia Mono", "Consolas")
ROW_HEIGHT = 42
RADIUS = 4

PRIMARY_BUTTON = "primary-button"
DANGER_BUTTON = "danger-button"

QSS_TEMPLATE = """
QWidget { background: @window; color: @text; font-size: 9.5pt; }
QMainWindow, QDialog { background: @window; }
QLabel { background: transparent; }
QLabel[dim="true"] { color: @text_dim; }
QLabel[heading="true"] { color: @text_dim; font-weight: 600; }
QLabel[title="true"] { font-size: 14pt; font-weight: 600; letter-spacing: 0px; }
QLabel[mono="true"] { font-family: "@mono"; }
QLabel[danger="true"] { color: @error; }

QPushButton {
    background: @raised; border: 1px solid @border; border-radius: @radius;
    padding: 6px 13px; min-height: 22px;
}
QPushButton:hover { background: @hover; border-color: @accent; }
QPushButton:pressed { background: @accent_dim; }
QPushButton:disabled { background: @surface; color: @text_faint; border-color: @border; }
QPushButton:focus { border-color: @accent; }
QPushButton#primary-button {
    background: @accent; color: @accent_text; border-color: @accent;
    font-weight: 600;
}
QPushButton#primary-button:hover { background: @accent_hover; }
QPushButton#primary-button:pressed { background: @accent_press; }
QPushButton#primary-button:disabled { background: @surface; color: @text_faint; }
QPushButton#danger-button {
    background: @error; color: #FFFFFF; border-color: @error; font-weight: 600;
}
QPushButton#flat { border: none; background: transparent; padding: 4px; }
QPushButton#flat:hover { background: @hover; }
QPushButton#chip {
    border: none; border-bottom: 2px solid transparent; border-radius: 0;
    padding: 7px 12px 6px 12px; color: @text_dim; background: transparent;
}
QPushButton#chip:hover { color: @text; background: @hover; }
QPushButton#chip:checked {
    color: @accent; border-bottom-color: @accent; background: transparent;
    font-weight: 600;
}

QLineEdit, QPlainTextEdit, QTextEdit, QSpinBox {
    background: @surface; border: 1px solid @border; border-radius: @radius;
    padding: 5px 7px; selection-background-color: @accent_dim;
}
QLineEdit:focus, QPlainTextEdit:focus, QSpinBox:focus { border-color: @accent; }
QLineEdit[search="true"] { background: @surface; min-height: 26px; }

QComboBox {
    background: @raised; border: 1px solid @border; border-radius: @radius;
    padding: 5px 8px;
}
QComboBox:hover { background: @hover; }
QComboBox:focus { border-color: @accent; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView {
    background: @raised; color: @text; border: 1px solid @border;
    selection-background-color: @accent_dim; selection-color: @text; outline: none;
}

QCheckBox, QRadioButton { background: transparent; spacing: 6px; }
QCheckBox::indicator, QRadioButton::indicator { width: 16px; height: 16px; }

QTableView {
    background: @surface; alternate-background-color: @surface;
    border: 1px solid @border; border-radius: @radius;
    gridline-color: transparent; selection-background-color: @accent_dim;
    selection-color: @text; outline: none;
}
QTableView::item { padding: 0px 8px; border: none; }
QTableView::item:selected { background: @accent_dim; }
QHeaderView::section {
    background: @window; color: @text_dim; border: none;
    border-right: 1px solid @border; border-bottom: 1px solid @border;
    padding: 8px 8px; font-weight: 600;
}
QHeaderView::section:hover { color: @accent; }

QProgressBar {
    background: @raised; border: none; border-radius: 3px;
    text-align: center; color: transparent; height: 8px;
}
QProgressBar::chunk { background: @accent; border-radius: 3px; }
QProgressBar[thin="true"] { height: 3px; border-radius: 1px; background: @border; }
QProgressBar[thin="true"]::chunk { border-radius: 1px; }

QScrollBar:vertical { background: transparent; width: 10px; margin: 0; }
QScrollBar::handle:vertical { background: @border; border-radius: 4px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: @text_faint; }
QScrollBar:horizontal { background: transparent; height: 10px; margin: 0; }
QScrollBar::handle:horizontal { background: @border; border-radius: 4px; min-width: 30px; }
QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }

QMenu { background: @raised; border: 1px solid @border; padding: 5px; border-radius: @radius; }
QMenu::item { padding: 6px 24px 6px 12px; border-radius: 3px; }
QMenu::item:selected { background: @hover; }
QMenu::item:disabled { color: @text_faint; }
QMenu::separator { height: 1px; background: @border; margin: 4px 6px; }

QListWidget { background: @surface; border: 1px solid @border; outline: none; }
QListWidget::item { padding: 8px 10px; border-radius: @radius; }
QListWidget::item:selected { background: @accent_dim; color: @text; }

QToolTip { background: @raised; color: @text; border: 1px solid @accent; padding: 5px 7px; }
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
