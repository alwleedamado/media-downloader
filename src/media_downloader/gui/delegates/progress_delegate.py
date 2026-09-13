"""Antialiased progress bar cell painter."""

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QStyledItemDelegate

from .. import theme as C
from ..models.download_table_model import ProgressRole


class ProgressDelegate(QStyledItemDelegate):
    def paint(self, painter, option, index):
        self.initStyleOption(option, index)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        background = option.palette.base()
        painter.fillRect(option.rect, background)

        rect = option.rect.adjusted(6, 0, -6, 0)
        bar_height = 8
        bar_rect = QRectF(rect.x(), rect.center().y() - bar_height - 2,
                          rect.width(), bar_height)
        radius = bar_height / 2

        trough = QColor(C.theme.tokens["raised"])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(trough)
        painter.drawRoundedRect(bar_rect, radius, radius)

        pct = index.data(ProgressRole)
        if pct is not None:
            fill = QColor(C.theme.tokens["accent"])
            painter.setBrush(fill)
            width = max(bar_height,
                        bar_rect.width() * max(0.0, min(pct, 100.0)) / 100.0)
            painter.drawRoundedRect(
                bar_rect.adjusted(0, 0, -(bar_rect.width() - width), 0),
                radius, radius)

        text = index.data(Qt.ItemDataRole.DisplayRole) or ""
        painter.setPen(QColor(C.theme.tokens["text_dim"]))
        font = painter.font()
        font.setPointSizeF(max(7.0, font.pointSizeF() - 0.5))
        painter.setFont(font)
        text_rect = QRectF(rect.x(), bar_rect.bottom() + 1, rect.width(),
                           max(rect.height() - bar_height, 10))
        painter.drawText(text_rect, int(Qt.AlignmentFlag.AlignCenter), text)
        painter.restore()
