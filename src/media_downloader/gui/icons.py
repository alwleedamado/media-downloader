"""Vector-painted icons; no raster asset set required."""

from PySide6.QtCore import QPoint, QPointF, QRectF, Qt
from PySide6.QtGui import QBrush, QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _pixmap_icon(size, draw):
    pixmap = _make_pixmap(size)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    draw(painter, pixmap)
    painter.end()
    return pixmap


def _make_pixmap(size):
    from PySide6.QtGui import QGuiApplication

    ratio = QGuiApplication.primaryScreen().devicePixelRatio() \
        if QGuiApplication.primaryScreen() else 2
    pixmap = QPixmap(int(size * ratio), int(size * ratio))
    pixmap.setDevicePixelRatio(ratio)
    pixmap.fill(Qt.GlobalColor.transparent)
    return pixmap


def warning_icon(size=16, color=None):
    from . import theme as C

    fill = QColor(color or C.theme.tokens["error"])

    def draw(painter, pixmap):
        w, h = pixmap.width() / pixmap.devicePixelRatio(), \
            pixmap.height() / pixmap.devicePixelRatio()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(fill))
        path = QPainterPath()
        cx, cy = w / 2, h / 2
        r = min(w, h) / 2 - 1
        path.moveTo(cx, cy - r)
        path.lineTo(cx + r, cy + r * 0.85)
        path.lineTo(cx - r, cy + r * 0.85)
        path.closeSubpath()
        painter.drawPath(path)
        painter.setBrush(QBrush(QColor(C.theme.tokens["surface"])))
        dot_r = max(1.0, r * 0.12)
        painter.drawEllipse(QPointF(cx, cy + r * 0.25), dot_r, dot_r)
        pen = QPen(QColor(C.theme.tokens["surface"]))
        pen.setWidthF(max(1.2, r * 0.18))
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(pen)
        painter.drawLine(QPointF(cx, cy - r * 0.45), QPointF(cx, cy + r * 0.02))

    return QIcon(_pixmap_icon(size, draw))


def play_icon(size=16, color=None):
    from . import theme as C

    fill = QColor(color or C.theme.tokens["accent"])

    def draw(painter, pixmap):
        w, h = pixmap.width() / pixmap.devicePixelRatio(), \
            pixmap.height() / pixmap.devicePixelRatio()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(fill))
        r = min(w, h) / 2 - 1
        cx, cy = w / 2, h / 2
        path = QPainterPath()
        path.moveTo(cx - r * 0.55, cy - r)
        path.lineTo(cx + r * 0.75, cy)
        path.lineTo(cx - r * 0.55, cy + r)
        path.closeSubpath()
        painter.drawPath(path)

    return QIcon(_pixmap_icon(size, draw))


def pause_icon(size=16, color=None):
    from . import theme as C

    fill = QColor(color or C.theme.tokens["text"])

    def draw(painter, pixmap):
        w, h = pixmap.width() / pixmap.devicePixelRatio(), \
            pixmap.height() / pixmap.devicePixelRatio()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(fill))
        r = min(w, h) / 2 - 1
        bar = max(1.5, r * 0.42)
        painter.drawRect(QRectF(w / 2 - r * 0.55, h / 2 - r, bar, 2 * r))
        painter.drawRect(QRectF(w / 2 + r * 0.55 - bar, h / 2 - r, bar, 2 * r))

    return QIcon(_pixmap_icon(size, draw))


def led_pixmap(state, size=12, color=None):
    from . import theme as C

    def draw(painter, pixmap):
        w, h = pixmap.width() / pixmap.devicePixelRatio(), \
            pixmap.height() / pixmap.devicePixelRatio()
        r = min(w, h) / 2 - 1
        if state == "off":
            painter.setPen(QPen(QColor(color or C.theme.tokens["text_dim"]), 1.4))
            painter.setBrush(Qt.BrushStyle.NoBrush)
        else:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(color or C.theme.tokens["accent"])))
        painter.drawEllipse(QPointF(w / 2, h / 2), r, r)

    return _pixmap_icon(size, draw)


def kind_glyph(kind):
    return "\u25b8" if kind in ("playlist", "channel") else "\u25b9"
