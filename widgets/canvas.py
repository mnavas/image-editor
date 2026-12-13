"""Canvas — the image view and every on-image tool.

Zoom / pan, plus the tools: hand (pan), zoom, rectangle / ellipse marquee,
lasso, selection brush, heal brush, crop and reshape. Everything is reported
to the window in NORMALISED image coordinates (x, y in [0, 1]) so it survives
zoom / pan and the proxy → full-resolution export.

Modifier keys follow Photoshop: while drawing a selection, Shift adds, Alt
subtracts and Shift+Alt intersects. Hold Space for the hand tool, drag with the
middle mouse button to pan with any tool, double-click to fit.
"""
from __future__ import annotations

import cv2
import numpy as np
from PyQt6.QtCore import QPointF, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPixmap, QPolygonF
from PyQt6.QtWidgets import QWidget

from widgets import theme


def ndarray_to_pixmap(img: np.ndarray) -> QPixmap:
    rgb = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
    rgb = np.ascontiguousarray(rgb)
    h, w, ch = rgb.shape
    qi = QImage(rgb.data, w, h, ch * w, QImage.Format.Format_RGB888)
    return QPixmap.fromImage(qi.copy())


SELECT_TOOLS = ("rect", "ellipse", "lasso")
BRUSH_TOOLS = ("brush", "heal", "warp")
_MIN_ZOOM, _MAX_ZOOM = 0.05, 32.0


def modifier_mode(mods) -> str | None:
    """Selection mode from the held modifier keys (None = use the options bar)."""
    shift = bool(mods & Qt.KeyboardModifier.ShiftModifier)
    alt = bool(mods & Qt.KeyboardModifier.AltModifier)
    if shift and alt:
        return "intersect"
    if shift:
        return "add"
    if alt:
        return "subtract"
    return None


class Canvas(QWidget):
    # brush strokes (selection brush, heal): normalised (x, y) + op for the start
    brush_started = pyqtSignal(float, float, str)      # op: "add" | "subtract"
    brush_moved = pyqtSignal(float, float)
    brush_ended = pyqtSignal()
    warp_dragged = pyqtSignal(float, float, float, float)   # x0,y0 -> x1,y1
    shape_drawn = pyqtSignal(str, object, object)       # kind, geom, mode or None
    zoom_changed = pyqtSignal(float)                    # percent of FULL resolution
    detail_wanted = pyqtSignal(int)                     # zoomed past the preview: render full res
    file_dropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(400, 300)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setAcceptDrops(True)
        self._pixmap: QPixmap | None = None
        self._detail: QPixmap | None = None    # full-resolution copy for close-up zoom
        self._gen = 0                          # bumps on every new preview image
        self._full_w = 0                       # full-resolution width, for zoom %
        self._overlay: QPixmap | None = None   # faint tint, only while brushing
        self._sel_contours: list = []          # selection outline, normalised coords
        self._zoom = 1.0                       # relative to "fit"
        self._pan = QPointF(0.0, 0.0)
        self._tool = "hand"
        self._space_held = False
        self._mouse: QPointF | None = None     # last cursor position (for brush ring)
        self.brush_frac = 0.03                 # brush radius, fraction of image diagonal
        self._crop_rect = None                 # normalised (x, y, w, h)
        self._crop_start = None
        self._drag_start = None                # pan drag origin
        self._shape_start = None               # marquee origin (normalised, unclamped)
        self._shape_end = None
        self._lasso: list | None = None
        self._warp_last = None
        self._stroking = False
        self.empty_text = "Open an image  ·  Ctrl+O\nor drop one here"

    # --- image / overlay ---------------------------------------------------

    def set_array(self, img: np.ndarray, reset: bool = False, full_w: int | None = None) -> None:
        self._pixmap = ndarray_to_pixmap(img)
        self._detail = None                    # stale: the image changed
        self._gen += 1
        if full_w:
            self._full_w = full_w
        if reset:
            self.fit()
        else:
            self.update()
            self._emit_zoom()

    # --- full-resolution detail (sharp close-up zoom) ------------------------

    def generation(self) -> int:
        return self._gen

    def needs_detail(self) -> bool:
        """Zoomed in past the preview's own resolution, so it would look soft."""
        if self._pixmap is None or self._detail is not None:
            return False
        if (self._full_w or 0) <= self._pixmap.width() * 1.02:
            return False                       # the preview already is full resolution
        return self._draw_rect().width() > self._pixmap.width() * 1.05

    def set_detail(self, img: np.ndarray, gen: int) -> bool:
        """Install a full-resolution render, if it still matches the preview."""
        if gen != self._gen or self._pixmap is None:
            return False
        self._detail = ndarray_to_pixmap(img)
        self.update()
        return True

    def has_detail(self) -> bool:
        return self._detail is not None

    def clear_image(self) -> None:
        self._pixmap = None
        self._detail = None
        self._overlay = None
        self._sel_contours = []
        self.update()

    def has_image(self) -> bool:
        return self._pixmap is not None

    def set_overlay(self, mask: np.ndarray | None, filled: bool = False) -> None:
        """Show the selection: a marching-ants outline, plus a faint tint while
        the user is actively brushing (`filled`). mask: float32 HxW in [0, 1]."""
        if mask is None:
            self._overlay = None
            self._sel_contours = []
            self.update()
            return
        h, w = mask.shape
        binary = (mask > 0.5).astype(np.uint8)
        contours, _ = cv2.findContours(binary, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
        self._sel_contours = [c.reshape(-1, 2).astype(np.float32) / (w, h)
                              for c in contours if len(c) >= 2]
        if filled:
            rgba = np.zeros((h, w, 4), np.uint8)
            rgba[:, :, 2] = 255
            rgba[:, :, 1] = 140
            rgba[:, :, 3] = (mask * 70).astype(np.uint8)
            rgba = np.ascontiguousarray(rgba)
            qi = QImage(rgba.data, w, h, 4 * w, QImage.Format.Format_RGBA8888)
            self._overlay = QPixmap.fromImage(qi.copy())
        else:
            self._overlay = None
        self.update()

    # --- tools -------------------------------------------------------------

    def set_tool(self, tool: str) -> None:
        self._tool = tool
        if tool != "crop":
            self._crop_rect = None
        self._update_cursor()
        self.update()

    def tool(self) -> str:
        return self._tool

    def _active_tool(self) -> str:
        return "hand" if self._space_held else self._tool

    def _update_cursor(self):
        t = self._active_tool()
        if t == "hand":
            shape = (Qt.CursorShape.ClosedHandCursor if self._drag_start is not None
                     else Qt.CursorShape.OpenHandCursor)
        elif t in BRUSH_TOOLS:
            shape = Qt.CursorShape.BlankCursor if self._pixmap is not None else Qt.CursorShape.ArrowCursor
        elif t == "zoom":
            shape = Qt.CursorShape.PointingHandCursor
        else:
            shape = Qt.CursorShape.CrossCursor
        self.setCursor(shape)

    def get_crop_rect(self):
        return self._crop_rect

    def cancel_crop(self):
        self._crop_rect = None
        self.update()

    # --- zoom --------------------------------------------------------------

    def _fit_scale(self) -> float:
        pw, ph = self._pixmap.width(), self._pixmap.height()
        return min(self.width() / pw, self.height() / ph)

    def zoom_percent(self) -> float:
        if self._pixmap is None:
            return 0.0
        shown_w = self._pixmap.width() * self._fit_scale() * self._zoom
        full = self._full_w or self._pixmap.width()
        return 100.0 * shown_w / full

    def _emit_zoom(self):
        if self._pixmap is not None:
            self.zoom_changed.emit(self.zoom_percent())
            if self.needs_detail():
                self.detail_wanted.emit(self._gen)

    def fit(self) -> None:
        self._zoom = 1.0
        self._pan = QPointF(0.0, 0.0)
        self.update()
        self._emit_zoom()

    def actual_pixels(self) -> None:
        """100 %: one screen pixel per full-resolution image pixel."""
        if self._pixmap is None:
            return
        full = self._full_w or self._pixmap.width()
        target = full / (self._pixmap.width() * self._fit_scale())
        self.zoom_by(target / self._zoom)

    def zoom_by(self, factor: float, at: QPointF | None = None) -> None:
        if self._pixmap is None:
            return
        new_zoom = max(_MIN_ZOOM, min(_MAX_ZOOM, self._zoom * factor))
        if new_zoom == self._zoom:
            return
        pos = at if at is not None else QPointF(self.width() / 2, self.height() / 2)
        rect = self._draw_rect()
        rx = (pos.x() - rect.x()) / rect.width()
        ry = (pos.y() - rect.y()) / rect.height()
        self._zoom = new_zoom
        pw, ph = self._pixmap.width(), self._pixmap.height()
        fit = self._fit_scale()
        dw, dh = pw * fit * self._zoom, ph * fit * self._zoom
        self._pan = QPointF(pos.x() - rx * dw - (self.width() - dw) / 2,
                            pos.y() - ry * dh - (self.height() - dh) / 2)
        self.update()
        self._emit_zoom()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._emit_zoom()

    # --- geometry helpers --------------------------------------------------

    def _draw_rect(self) -> QRectF:
        pw, ph = self._pixmap.width(), self._pixmap.height()
        fit = self._fit_scale()
        dw, dh = pw * fit * self._zoom, ph * fit * self._zoom
        cx = (self.width() - dw) / 2 + self._pan.x()
        cy = (self.height() - dh) / 2 + self._pan.y()
        return QRectF(cx, cy, dw, dh)

    def _norm_raw(self, pos: QPointF):
        rect = self._draw_rect()
        if rect.width() == 0 or rect.height() == 0:
            return None
        return ((pos.x() - rect.x()) / rect.width(), (pos.y() - rect.y()) / rect.height())

    def _to_norm(self, pos: QPointF):
        """Normalised point, or None outside the image."""
        n = self._norm_raw(pos)
        if n and 0 <= n[0] <= 1 and 0 <= n[1] <= 1:
            return n
        return None

    def _clamped(self, pos: QPointF):
        n = self._norm_raw(pos)
        if n is None:
            return None
        return (min(1.0, max(0.0, n[0])), min(1.0, max(0.0, n[1])))

    def _view(self, n, rect: QRectF) -> QPointF:
        return QPointF(rect.x() + n[0] * rect.width(), rect.y() + n[1] * rect.height())

    def _shape_rect(self):
        if self._shape_start is None or self._shape_end is None:
            return None
        (x0, y0), (x1, y1) = self._shape_start, self._shape_end
        x0, x1 = sorted((min(1, max(0, x0)), min(1, max(0, x1))))
        y0, y1 = sorted((min(1, max(0, y0)), min(1, max(0, y1))))
        return (x0, y0, x1 - x0, y1 - y0)

    # --- painting ----------------------------------------------------------

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(theme.CANVAS))
        if self._pixmap is None:
            p.setPen(QColor("#7a7a7a"))
            f = QFont(p.font())
            f.setPixelSize(17)
            p.setFont(f)
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.empty_text)
            return
        rect = self._draw_rect()
        src = self._detail if self._detail is not None else self._pixmap
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform,
                        rect.width() < src.width() * 2.5)
        # draw only the visible part: scaling a whole full-res pixmap is slow
        vis = rect.intersected(QRectF(self.rect()))
        if not vis.isEmpty():
            sx, sy = src.width() / rect.width(), src.height() / rect.height()
            p.drawPixmap(vis, src, QRectF((vis.x() - rect.x()) * sx, (vis.y() - rect.y()) * sy,
                                          vis.width() * sx, vis.height() * sy))
        if self._overlay is not None:
            p.drawPixmap(rect, self._overlay, QRectF(self._overlay.rect()))
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

        if self._tool == "crop" and self._crop_rect is not None:
            cx, cy, cw, ch = self._crop_rect
            cr = QRectF(rect.x() + cx * rect.width(), rect.y() + cy * rect.height(),
                        cw * rect.width(), ch * rect.height())
            dark = QColor(0, 0, 0, 150)
            p.fillRect(QRectF(rect.x(), rect.y(), rect.width(), cr.y() - rect.y()), dark)
            p.fillRect(QRectF(rect.x(), cr.bottom(), rect.width(), rect.bottom() - cr.bottom()), dark)
            p.fillRect(QRectF(rect.x(), cr.y(), cr.x() - rect.x(), cr.height()), dark)
            p.fillRect(QRectF(cr.right(), cr.y(), rect.right() - cr.right(), cr.height()), dark)
            p.setPen(QPen(QColor(255, 255, 255, 90), 1))
            for i in (1, 2):                               # rule of thirds
                p.drawLine(QPointF(cr.x() + cr.width() * i / 3, cr.y()),
                           QPointF(cr.x() + cr.width() * i / 3, cr.bottom()))
                p.drawLine(QPointF(cr.x(), cr.y() + cr.height() * i / 3),
                           QPointF(cr.right(), cr.y() + cr.height() * i / 3))
            p.setPen(QPen(QColor(255, 255, 255, 235), 1.5))
            p.drawRect(cr)

        self._ants(p, [[self._view(pt, rect) for pt in c] for c in self._sel_contours])

        # in-progress marquee / lasso
        r = self._shape_rect()
        if r is not None and self._tool in ("rect", "ellipse"):
            vr = QRectF(self._view((r[0], r[1]), rect), self._view((r[0] + r[2], r[1] + r[3]), rect))
            self._ants(p, [], rect=vr, ellipse=self._tool == "ellipse")
        if self._lasso:
            self._ants(p, [[self._view(pt, rect) for pt in self._lasso]], closed=False)

        # brush ring
        if (self._active_tool() in BRUSH_TOOLS and self._mouse is not None
                and self.underMouse()):
            diag = (rect.width() ** 2 + rect.height() ** 2) ** 0.5
            rad = max(2.0, self.brush_frac * diag)
            for col, wdt in ((QColor(0, 0, 0, 170), 2.5), (QColor(255, 255, 255, 230), 1.2)):
                p.setPen(QPen(col, wdt))
                p.setBrush(Qt.BrushStyle.NoBrush)
                p.drawEllipse(self._mouse, rad, rad)
            p.drawPoint(self._mouse)

    def _ants(self, p: QPainter, polys, rect: QRectF | None = None,
              ellipse: bool = False, closed: bool = True):
        for color, width in ((QColor(0, 0, 0, 210), 2.4), (QColor(255, 255, 255, 235), 1.2)):
            pen = QPen(color, width)
            pen.setDashPattern([4, 4])
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            if rect is not None:
                (p.drawEllipse if ellipse else p.drawRect)(rect)
            for poly in polys:
                if len(poly) < 2:
                    continue
                qp = QPolygonF(poly)
                (p.drawPolygon if closed else p.drawPolyline)(qp)

    # --- events ------------------------------------------------------------

    def wheelEvent(self, event) -> None:
        if self._pixmap is None:
            return
        factor = 1.2 if event.angleDelta().y() > 0 else 1 / 1.2
        self.zoom_by(factor, QPointF(event.position()))

    def mouseDoubleClickEvent(self, event) -> None:
        if self._active_tool() in ("hand", "zoom"):
            self.fit()

    def mousePressEvent(self, event) -> None:
        pos = QPointF(event.position())
        if event.button() == Qt.MouseButton.MiddleButton or (
                event.button() == Qt.MouseButton.LeftButton and self._active_tool() == "hand"):
            self._drag_start = pos
            self._drag_pan = QPointF(self._pan)
            self._update_cursor()
            return
        if event.button() != Qt.MouseButton.LeftButton or self._pixmap is None:
            return
        tool = self._active_tool()
        mods = event.modifiers()
        if tool == "zoom":
            self.zoom_by(1 / 1.6 if mods & Qt.KeyboardModifier.AltModifier else 1.6, pos)
        elif tool in ("brush", "heal"):
            n = self._to_norm(pos)
            if n:
                op = "subtract" if (tool == "brush" and mods & Qt.KeyboardModifier.AltModifier) else "add"
                self._stroking = True
                self.brush_started.emit(n[0], n[1], op)
        elif tool == "crop":
            n = self._clamped(pos)
            self._crop_start = n
            if n:
                self._crop_rect = (n[0], n[1], 0.0, 0.0)
                self.update()
        elif tool in ("rect", "ellipse"):
            self._shape_start = self._norm_raw(pos)
            self._shape_end = self._shape_start
        elif tool == "lasso":
            n = self._clamped(pos)
            self._lasso = [n] if n else None
        elif tool == "warp":
            self._warp_last = self._to_norm(pos)

    def mouseMoveEvent(self, event) -> None:
        pos = QPointF(event.position())
        self._mouse = pos
        if self._drag_start is not None:
            self._pan = self._drag_pan + (pos - self._drag_start)
            self.update()
            return
        tool = self._active_tool()
        if not (event.buttons() & Qt.MouseButton.LeftButton):
            if tool in BRUSH_TOOLS:
                self.update()                      # move the brush ring
            return
        if tool in ("brush", "heal") and self._stroking:
            n = self._to_norm(pos)
            if n:
                self.brush_moved.emit(*n)
        elif tool == "crop" and self._crop_start is not None:
            n = self._clamped(pos)
            if n:
                x0, y0 = self._crop_start
                self._crop_rect = (min(x0, n[0]), min(y0, n[1]), abs(n[0] - x0), abs(n[1] - y0))
        elif tool in ("rect", "ellipse") and self._shape_start is not None:
            self._shape_end = self._norm_raw(pos)
        elif tool == "lasso" and self._lasso is not None:
            n = self._clamped(pos)
            if n:
                self._lasso.append(n)
        elif tool == "warp" and self._warp_last is not None:
            n = self._to_norm(pos)
            if n:
                self.warp_dragged.emit(self._warp_last[0], self._warp_last[1], n[0], n[1])
                self._warp_last = n
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._drag_start is not None and event.button() in (
                Qt.MouseButton.MiddleButton, Qt.MouseButton.LeftButton):
            self._drag_start = None
            self._update_cursor()
            return
        if event.button() != Qt.MouseButton.LeftButton:
            return
        tool = self._active_tool()
        mode = modifier_mode(event.modifiers())
        if tool in ("brush", "heal") and self._stroking:
            self._stroking = False
            self.brush_ended.emit()
        elif tool == "crop":
            self._crop_start = None
        elif tool in ("rect", "ellipse") and self._shape_start is not None:
            r = self._shape_rect()
            self._shape_start = self._shape_end = None
            if r is not None and r[2] * r[3] > 1e-6:
                self.shape_drawn.emit(tool, r, mode)
            else:                                   # a plain click deselects (new mode)
                self.shape_drawn.emit("click", None, mode)
        elif tool == "lasso" and self._lasso is not None:
            pts, self._lasso = self._lasso, None
            if len(pts) >= 3:
                self.shape_drawn.emit("lasso", pts, mode)
            else:
                self.shape_drawn.emit("click", None, mode)
        elif tool == "warp":
            self._warp_last = None
        self.update()

    def leaveEvent(self, event) -> None:
        self._mouse = None
        self.update()

    def enterEvent(self, event) -> None:
        self.setFocus(Qt.FocusReason.MouseFocusReason)   # so Space works right away
        self._update_cursor()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = True
            self._update_cursor()
            self.update()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self._space_held = False
            self._drag_start = None
            self._update_cursor()
            self.update()
            return
        super().keyReleaseEvent(event)

    # --- drag & drop an image file to open it ------------------------------

    def dragEnterEvent(self, event) -> None:
        if any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event) -> None:
        for u in event.mimeData().urls():
            if u.isLocalFile():
                self.file_dropped.emit(u.toLocalFile())
                break
