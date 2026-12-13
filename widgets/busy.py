"""Busy overlay — a spinning ring and a short message over the canvas while a
slow step (AI erase, a full-resolution render, …) runs in the background."""
from __future__ import annotations

from PyQt6.QtCore import QRectF, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPen
from PyQt6.QtWidgets import QWidget

from widgets import theme


class BusyOverlay(QWidget):
    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)
        self._angle = 0
        self._text = ""
        self._timer = QTimer(self)
        self._timer.setInterval(30)
        self._timer.timeout.connect(self._tick)
        self.hide()

    def start(self, text: str) -> None:
        self._text = text
        self.setGeometry(self.parentWidget().rect())
        self.raise_()
        self.show()
        self._timer.start()

    def set_text(self, text: str) -> None:
        self._text = text
        self.update()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def text(self) -> str:
        return self._text

    def _tick(self):
        self._angle = (self._angle + 9) % 360
        self.setGeometry(self.parentWidget().rect())   # follow canvas resizes
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.fillRect(self.rect(), QColor(0, 0, 0, 70))       # dim the image a little
        f = QFont(self.font())
        f.setPixelSize(13)
        p.setFont(f)
        lines = self._text.split("\n")
        tw = max(p.fontMetrics().horizontalAdvance(t) for t in lines)
        w, h = max(220, tw + 90), 44 + 20 * len(lines)
        box = QRectF((self.width() - w) / 2, (self.height() - h) / 2, w, h)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor(35, 35, 35, 235))
        p.drawRoundedRect(box, 12, 12)
        ring = QRectF(box.x() + 20, box.center().y() - 13, 26, 26)
        p.setPen(QPen(QColor(80, 80, 80), 3))
        p.drawEllipse(ring)
        pen = QPen(QColor(theme.ACCENT), 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        p.setPen(pen)
        p.drawArc(ring, -self._angle * 16, 100 * 16)
        p.setPen(QColor(theme.TEXT))
        p.drawText(QRectF(ring.right() + 14, box.y(), box.right() - ring.right() - 20, h),
                   Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, self._text)
