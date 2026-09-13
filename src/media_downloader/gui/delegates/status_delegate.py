"""Status cell painter with the approved four-value vocabulary."""

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QStyledItemDelegate

from ...constants import DONE, DOWNLOADING, ERROR, PAUSED
from .. import theme as C
from ..models.download_table_model import StatusRole

STATUS_COLORS = {
    DOWNLOADING: "accent",
    PAUSED: "paused",
    DONE: "ok",
}


class StatusDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        self.initStyleOption(option, index)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        background = option.palette.base()
        painter.fillRect(option.rect, background)

        status = index.data(StatusRole)
        rect = option.rect.adjusted(6, 0, -4, 0)

        if status == ERROR:
            self._paint_error(painter, rect)
        else:
            color_key = STATUS_COLORS.get(status)
            color = QColor(C.theme.tokens[color_key]) if color_key \
                else QColor(C.theme.tokens["text_dim"])
            if color_key == DOWNLOADING:
                color = QColor(C.theme.tokens["accent"])
            self._draw_dot(painter, rect, color)
            painter.setPen(color)
            text = index.data(Qt.ItemDataRole.DisplayRole) or ""
            text_rect = rect.adjusted(14, 0, 0, 0)
            painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignVCenter), text)
        painter.restore()

    def _draw_dot(self, painter, rect, color):
        center = QPointF(rect.x() + 5, rect.center().y())
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        painter.drawEllipse(center, 3.2, 3.2)

    def _paint_error(self, painter, rect):
        color = QColor(C.theme.tokens["error"])
        center_x = rect.x() + 6
        center_y = rect.center().y()
        size = 5.2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        path = QPainterPath()
        path.moveTo(center_x, center_y - size)
        path.lineTo(center_x + size * 0.95, center_y + size * 0.75)
        path.lineTo(center_x - size * 0.95, center_y + size * 0.75)
        path.closeSubpath()
        painter.drawPath(path)
        painter.setPen(QPen(QColor(C.theme.tokens["surface"]), 1.3))
        painter.drawLine(QPointF(center_x, center_y - size * 0.45),
                         QPointF(center_x, center_y + size * 0.05))
        painter.drawPoint(QPointF(center_x, center_y + size * 0.4))
        painter.setPen(QColor(C.theme.tokens["text_dim"]))
        text_rect = rect.adjusted(size * 2 + 4, 0, 0, 0)
        painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignVCenter), "-")
