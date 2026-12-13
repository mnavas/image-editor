"""Histogram panel — R, G, B and luminance of the current preview, with
clipping warnings (how much is pure black / pure white)."""
from __future__ import annotations

import cv2
import numpy as np
from PyQt6.QtCore import QPointF, Qt
from PyQt6.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import QWidget

from widgets import theme

_CHANNELS = ((2, QColor(235, 80, 80, 110)), (1, QColor(80, 210, 100, 110)),
             (0, QColor(90, 140, 245, 110)))


def compute(img: np.ndarray) -> dict:
    """Histograms (256 bins, normalised) + clipped fractions. Samples the image
    sparsely so it stays cheap on every preview update."""
    step = max(1, int((img.shape[0] * img.shape[1] / 250_000) ** 0.5))
    sm = np.ascontiguousarray(img[::step, ::step])
    out = {"bgr": [cv2.calcHist([sm], [c], None, [256], [0, 256]).ravel() for c in range(3)]}
    lum = cv2.cvtColor(sm, cv2.COLOR_BGR2GRAY)
    out["lum"] = cv2.calcHist([lum], [0], None, [256], [0, 256]).ravel()
    n = lum.size
    out["black"] = float((lum <= 1).sum()) / n
    out["white"] = float((lum >= 254).sum()) / n
    return out


class Histogram(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(96)
        self._data: dict | None = None
        self.setToolTip("Histogram: shadows on the left, highlights on the right.\n"
                        "A red corner means part of the photo is clipped to pure black / white.")

    def set_image(self, img: np.ndarray | None) -> None:
        self._data = compute(img) if img is not None else None
        self.update()

    def data(self) -> dict | None:
        return self._data

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = self.rect().adjusted(1, 1, -1, -1)
        p.fillRect(r, QColor(theme.BASE))
        p.setPen(QPen(QColor(theme.BORDER), 1))
        for i in (1, 2, 3):                              # quarter guides
            x = r.x() + r.width() * i / 4
            p.drawLine(QPointF(x, r.y()), QPointF(x, r.bottom()))
        p.drawRect(r)
        if not self._data:
            return
        lum = self._data["lum"]
        allv = np.concatenate([lum, *self._data["bgr"]])
        # scale to a high percentile so one spike doesn't flatten everything
        top = max(1.0, float(np.percentile(allv, 99.5)))

        def path(hist):
            pp = QPainterPath(QPointF(r.x(), r.bottom()))
            for i, v in enumerate(hist):
                x = r.x() + r.width() * i / 255
                y = r.bottom() - min(1.0, v / top) * (r.height() - 4)
                pp.lineTo(QPointF(x, y))
            pp.lineTo(QPointF(r.right(), r.bottom()))
            pp.closeSubpath()
            return pp

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(200, 200, 200, 70))
        p.drawPath(path(lum))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        for c, col in _CHANNELS:
            p.setBrush(col)
            p.drawPath(path(self._data["bgr"][c]))
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_SourceOver)
        # clipping warnings (more than 0.5 % of the photo at pure black / white)
        warn = QColor(235, 70, 70)
        p.setBrush(warn)
        if self._data["black"] > 0.005:
            p.drawPolygon([QPointF(r.x() + 1, r.y() + 1), QPointF(r.x() + 11, r.y() + 1),
                           QPointF(r.x() + 1, r.y() + 11)])
        if self._data["white"] > 0.005:
            p.drawPolygon([QPointF(r.right(), r.y() + 1), QPointF(r.right() - 10, r.y() + 1),
                           QPointF(r.right(), r.y() + 11)])
