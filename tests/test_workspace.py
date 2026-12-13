"""The Photoshop-style workspace: tools driven by real mouse events on the canvas.

Run: QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests
"""
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2
import numpy as np
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtCore import QEvent, QPointF, Qt
from PyQt6.QtGui import QMouseEvent
from PyQt6.QtWidgets import QApplication

from config import Config
from core.layers import Layer
from widgets.main_window import TOOLS, MainWindow

L = Qt.MouseButton.LeftButton
NO = Qt.KeyboardModifier.NoModifier
SHIFT = Qt.KeyboardModifier.ShiftModifier
ALT = Qt.KeyboardModifier.AltModifier


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app):
    w = MainWindow(Config())
    w.resize(1200, 800)
    w.show()
    path = os.path.join(tempfile.mkdtemp(), "w.png")
    cv2.imwrite(path, np.full((400, 600, 3), 120, np.uint8))
    assert w.open_path(path)
    _pump(app)
    yield w
    w.close()


def _pump(app):
    for _ in range(5):
        app.processEvents()


def _pt(win, nx, ny) -> QPointF:
    r = win.canvas._draw_rect()
    return QPointF(r.x() + nx * r.width(), r.y() + ny * r.height())


def _send(win, kind, pos, buttons=L, mods=NO):
    btn = L if kind != QEvent.Type.MouseMove else Qt.MouseButton.NoButton
    ev = QMouseEvent(kind, pos, win.canvas.mapToGlobal(pos), btn, buttons, mods)
    QApplication.sendEvent(win.canvas, ev)


def _drag(win, a, b, mods=NO, steps=6):
    p0, p1 = _pt(win, *a), _pt(win, *b)
    _send(win, QEvent.Type.MouseButtonPress, p0, mods=mods)
    for i in range(1, steps + 1):
        t = i / steps
        _send(win, QEvent.Type.MouseMove, p0 + (p1 - p0) * t, mods=mods)
    _send(win, QEvent.Type.MouseButtonRelease, p1, buttons=Qt.MouseButton.NoButton, mods=mods)


def _sel(win):
    return win.ctl.pending_mask.resolve(400, 600) if win.ctl.has_selection() else None


def test_every_tool_has_a_unique_shortcut(win):
    keys = [t[2] for t in TOOLS if t]
    assert len(keys) == len(set(keys))
    for tid, act in win._tool_actions.items():
        assert act.shortcut().toString()


def test_tool_switch_changes_canvas_and_options(win):
    for tid in ("rect", "crop", "warp", "heal", "hand"):
        win._tool_actions[tid].trigger()
        assert win.canvas.tool() == tid
        assert win.lbl_opt_tool.text() == win._tool_actions[tid].text()


def test_rect_select_then_shift_add_and_alt_subtract(win):
    win._set_tool("rect")
    _drag(win, (0.0, 0.0), (0.5, 1.0))
    m = _sel(win)
    assert abs(m.mean() - 0.5) < 0.02
    _drag(win, (0.5, 0.0), (0.75, 1.0), mods=SHIFT)              # add
    assert abs(_sel(win).mean() - 0.75) < 0.02
    _drag(win, (0.0, 0.0), (0.25, 1.0), mods=ALT)                # subtract
    assert abs(_sel(win).mean() - 0.5) < 0.02
    # a plain click deselects
    p = _pt(win, 0.9, 0.9)
    _send(win, QEvent.Type.MouseButtonPress, p)
    _send(win, QEvent.Type.MouseButtonRelease, p, buttons=Qt.MouseButton.NoButton)
    assert not win.ctl.has_selection()


def test_options_bar_mode_is_used_without_modifiers(win):
    win._set_tool("ellipse")
    _drag(win, (0.0, 0.0), (1.0, 1.0))
    win._set_sel_mode("intersect")
    win._set_tool("rect")
    _drag(win, (0.0, 0.0), (0.5, 1.0))
    m = _sel(win)
    assert m[:, 320:].max() == 0 and m[200, 150] == 1.0


def test_lasso_selects_inside_the_drawn_shape(win):
    win._set_tool("lasso")
    pts = [(0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)]
    p = [_pt(win, *q) for q in pts]
    _send(win, QEvent.Type.MouseButtonPress, p[0])
    for q in p[1:]:
        _send(win, QEvent.Type.MouseMove, q)
    _send(win, QEvent.Type.MouseButtonRelease, p[-1], buttons=Qt.MouseButton.NoButton)
    m = _sel(win)
    assert m[200, 300] == 1.0 and m[10, 10] == 0.0
    assert 0.55 < m.mean() < 0.7


def test_brush_paints_and_alt_removes(win):
    win._set_tool("brush")
    _drag(win, (0.2, 0.5), (0.8, 0.5))
    m = _sel(win)
    assert m[200, 300] == 1.0
    _drag(win, (0.5, 0.3), (0.5, 0.7), mods=ALT)                 # carve a gap
    assert _sel(win)[200, 300] < 0.5 and _sel(win)[200, 150] == 1.0


def test_select_menu_actions(win):
    win._select_all()
    assert _sel(win).min() == 1.0
    win._set_tool("rect")
    _drag(win, (0.0, 0.0), (0.5, 1.0))
    win._invert_selection()
    m = _sel(win)
    assert m[:, :290].max() == 0 and m[:, 310:].min() == 1.0
    win._clear_sel()
    assert not win.ctl.has_selection()


def test_heal_brush_erases_on_release(win, monkeypatch):
    called = {}

    def fake_erase():
        called["sources"] = list(win.ctl.pending_mask.sources)
        win.ctl.clear_selection()
        return True

    monkeypatch.setattr(win.ctl, "erase_selection", fake_erase)
    monkeypatch.setattr(win.ctl, "lama_available", lambda: False)
    win._set_tool("rect")
    _drag(win, (0.0, 0.0), (0.3, 0.3))                            # an unrelated selection
    win._set_tool("heal")
    win.heal_slider.setValue(5)
    _drag(win, (0.4, 0.4), (0.6, 0.6))
    assert called, "heal ran"
    srcs = called["sources"]
    assert len(srcs) == 1 and abs(srcs[0].radius - 0.05) < 1e-9   # only the heal stroke
    assert win.ctl.brush_radius == 0.03                           # selection brush size kept


def test_crop_with_enter_and_escape(win):
    win._set_tool("crop")
    _drag(win, (0.1, 0.1), (0.6, 0.6))
    win._on_escape()
    assert win.canvas.get_crop_rect() is None
    _drag(win, (0.0, 0.0), (0.5, 0.5))
    win._on_enter()
    assert win.ctl.render(full=True).shape[:2] == (200, 300)
    assert win.lbl_size.text() == "300 × 200 px"


def test_zoom_actual_pixels_and_fit(win):
    win.canvas.actual_pixels()
    assert abs(win.canvas.zoom_percent() - 100) < 0.5
    assert win.lbl_zoom.text() == "100%"
    win.canvas.fit()
    assert win.canvas._zoom == 1.0 and win.canvas._pan.isNull()
    w0 = win.canvas.zoom_percent()
    win.canvas.zoom_by(2.0)
    assert abs(win.canvas.zoom_percent() - 2 * w0) < 0.01


def test_bracket_keys_resize_the_brush(win):
    win._set_tool("brush")
    v = win.brush_slider.value()
    win._nudge_size(+1)
    assert win.brush_slider.value() == v + 1
    assert abs(win.canvas.brush_frac - (v + 1) / 100) < 1e-9


def test_layers_list_shows_top_layer_first(win):
    doc = win.ctl.doc
    doc.add_layer(Layer(kind="adjust_set", name="First", params={"recipe": []}))
    doc.add_layer(Layer(kind="adjust_set", name="Second", params={"recipe": []}))
    win._refresh_layers()
    assert win.layer_list.item(0).text().startswith("Second")
    win.layer_list.setCurrentRow(0)
    win.layer_opacity.setValue(40)
    assert abs(doc.layers[1].opacity - 0.4) < 1e-6 and doc.layers[0].opacity == 1.0


def test_selection_mode_hint_follows_selection(win):
    win._set_mode("selection")
    assert "Make a selection" in win.lbl_mode_hint.text()
    win._select_all()
    assert "only the selection" in win.lbl_mode_hint.text()
