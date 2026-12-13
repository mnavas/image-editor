"""Tool icons, drawn with QPainter so they're crisp at any scale and need no
icon theme or image files."""
from __future__ import annotations

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap

_SIZE = 48          # drawn at 2× and shown at 24 px


def _pen(p: QPainter, color, width=3.0, dash=None):
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    if dash:
        pen.setDashPattern(dash)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)


def _draw(name: str, p: QPainter, c: str):
    s = _SIZE
    if name == "hand":                       # four-way move arrows
        _pen(p, c)
        m = s / 2
        p.drawLine(QPointF(m, 8), QPointF(m, s - 8))
        p.drawLine(QPointF(8, m), QPointF(s - 8, m))
        for (x, y, dx, dy) in ((m, 8, 1, 1), (m, s - 8, 1, -1), (8, m, 1, 1), (s - 8, m, -1, 1)):
            if x == m:
                p.drawLine(QPointF(x, y), QPointF(x - 6, y + 6 * dy))
                p.drawLine(QPointF(x, y), QPointF(x + 6, y + 6 * dy))
            else:
                p.drawLine(QPointF(x, y), QPointF(x + 6 * dx, y - 6))
                p.drawLine(QPointF(x, y), QPointF(x + 6 * dx, y + 6))
    elif name == "rect":
        _pen(p, c, 2.6, [2.2, 1.8])
        p.drawRect(QRectF(9, 12, s - 18, s - 24))
    elif name == "ellipse":
        _pen(p, c, 2.6, [2.2, 1.8])
        p.drawEllipse(QRectF(8, 12, s - 16, s - 24))
    elif name == "lasso":
        _pen(p, c, 2.8)
        path = QPainterPath(QPointF(16, 34))
        path.cubicTo(2, 26, 10, 8, 28, 9)
        path.cubicTo(44, 10, 46, 28, 30, 31)
        path.cubicTo(22, 33, 17, 31, 16, 34)
        p.drawPath(path)
        p.drawLine(QPointF(16, 34), QPointF(14, 42))
        p.drawEllipse(QPointF(14, 43), 2.5, 2.5)
    elif name == "brush":                    # selection brush: dashed circle + dot
        _pen(p, c, 2.6, [2.2, 1.8])
        p.drawEllipse(QPointF(s / 2, s / 2), 15, 15)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c))
        p.drawEllipse(QPointF(s / 2, s / 2), 4, 4)
    elif name == "heal":                     # sticking plaster
        p.translate(s / 2, s / 2)
        p.rotate(-45)
        _pen(p, c, 2.6)
        p.drawRoundedRect(QRectF(-18, -8, 36, 16), 8, 8)
        p.drawRect(QRectF(-6, -8, 12, 16))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c))
        for dx, dy in ((-2.5, -3), (2.5, -3), (-2.5, 3), (2.5, 3)):
            p.drawEllipse(QPointF(dx, dy), 1.2, 1.2)
        p.resetTransform()
    elif name == "crop":
        _pen(p, c, 3.0)
        p.drawPolyline([QPointF(14, 6), QPointF(14, 34), QPointF(42, 34)])
        p.drawPolyline([QPointF(6, 14), QPointF(34, 14), QPointF(34, 42)])
    elif name == "warp":                     # liquify: bent grid lines
        _pen(p, c, 2.6)
        for i in range(3):
            y = 13 + i * 11
            path = QPainterPath(QPointF(7, y))
            path.cubicTo(18, y - 7, 28, y + 7, 41, y)
            p.drawPath(path)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(c))
        p.drawEllipse(QPointF(24, 24), 3, 3)
    elif name == "zoom":
        _pen(p, c, 3.0)
        p.drawEllipse(QPointF(20, 20), 11, 11)
        p.drawLine(QPointF(28, 28), QPointF(41, 41))
    elif name == "place":                    # image with a plus
        _pen(p, c, 2.6)
        p.drawRoundedRect(QRectF(6, 10, 30, 26), 3, 3)
        path = QPainterPath(QPointF(9, 32))
        path.lineTo(17, 22); path.lineTo(23, 28); path.lineTo(27, 24); path.lineTo(33, 32)
        p.drawPath(path)
        p.drawLine(QPointF(38, 4), QPointF(38, 16))
        p.drawLine(QPointF(32, 10), QPointF(44, 10))
    else:
        raise KeyError(name)


def icon(name: str, color: str = "#dcdcdc") -> QIcon:
    ic = QIcon()
    for col, mode in ((color, QIcon.Mode.Normal), ("#ffffff", QIcon.Mode.Active),
                      ("#ffffff", QIcon.Mode.Selected), ("#5c5c5c", QIcon.Mode.Disabled)):
        pm = QPixmap(_SIZE, _SIZE)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        _draw(name, p, col)
        p.end()
        pm.setDevicePixelRatio(2.0)
        for state in (QIcon.State.Off, QIcon.State.On):
            ic.addPixmap(pm, mode, state)
    return ic


ALL = ("hand", "rect", "ellipse", "lasso", "brush", "heal", "crop", "warp", "zoom", "place")
