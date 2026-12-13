"""Marquee / lasso / invert / select-all selections (controller + mask core)."""
import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2
import numpy as np

from app_controller import AppController
from config import Config
from core import project
from core.mask import Mask, PolygonShape, RectShape


def _ctl(w=200, h=100):
    ctl = AppController(Config())
    path = os.path.join(tempfile.mkdtemp(), "s.png")
    cv2.imwrite(path, np.full((h, w, 3), 128, np.uint8))
    assert ctl.open(path)
    return ctl


def _mask(ctl):
    m = ctl.pending_mask
    return m.resolve(100, 200)


def test_rect_shape_covers_exact_area():
    m = RectShape(0.25, 0.5, 0.5, 0.5).render(100, 200)
    assert m[50:, 50:150].min() == 1.0 and m.sum() == 50 * 100


def test_polygon_shape_fills_triangle():
    m = PolygonShape([(0, 0), (1, 0), (0, 1)]).render(100, 100)
    assert m[5, 5] == 1.0 and m[95, 95] == 0.0
    assert 4000 < m.sum() < 6000            # about half the square


def test_new_add_subtract_intersect():
    ctl = _ctl()
    assert ctl.select_shape("rect", (0, 0, 0.5, 1))           # left half
    assert abs(_mask(ctl).mean() - 0.5) < 0.01
    ctl.select_shape("rect", (0.5, 0, 0.25, 1), "add")         # + next quarter
    assert abs(_mask(ctl).mean() - 0.75) < 0.01
    ctl.select_shape("rect", (0, 0, 0.25, 1), "subtract")      # − first quarter
    assert abs(_mask(ctl).mean() - 0.5) < 0.01
    ctl.select_shape("rect", (0, 0, 1, 0.5), "intersect")      # ∩ top half
    assert abs(_mask(ctl).mean() - 0.25) < 0.01
    ctl.select_shape("ellipse", (0, 0, 1, 1), "new")           # replaces
    assert abs(_mask(ctl).mean() - np.pi / 4) < 0.02


def test_subtract_without_selection_does_nothing():
    ctl = _ctl()
    assert not ctl.select_shape("rect", (0, 0, 0.5, 0.5), "subtract")
    assert ctl.pending_mask is None


def test_select_all_and_invert():
    ctl = _ctl()
    assert not ctl.invert_selection()                          # nothing to invert
    ctl.select_all()
    assert _mask(ctl).min() == 1.0
    ctl.select_shape("rect", (0, 0, 0.5, 1))
    assert ctl.invert_selection()
    m = _mask(ctl)
    assert m[:, :100].max() == 0.0 and m[:, 100:].min() == 1.0
    # adding to an inverted selection combines with what is visible
    ctl.select_shape("rect", (0, 0, 0.25, 1), "add")
    m = ctl.pending_mask.resolve(100, 200)
    assert m[:, :50].min() > 0.99 and m[:, 60:100].max() < 0.01 and m[:, 110:].min() > 0.99


def test_invert_reaches_committed_local_edit():
    ctl = _ctl()
    ctl.select_shape("rect", (0, 0, 0.5, 1))
    ctl.invert_selection()
    ctl.set_mode("selection")
    ctl.set_local("exposure", 1.5)
    assert ctl.commit_local()
    out = ctl.render(full=True)
    assert out[:, 150].mean() > out[:, 20].mean() + 20         # only the right half brightened


def test_brush_subtract_needs_existing_selection():
    ctl = _ctl()
    ctl.brush_start(0.5, 0.5, op="subtract")
    ctl.brush_end()
    assert ctl.pending_mask is None
    ctl.select_all()
    ctl.brush_start(0.5, 0.5, op="subtract")
    ctl.brush_end()
    assert _mask(ctl)[50, 100] < 0.5 and _mask(ctl)[5, 5] == 1.0


def test_shapes_survive_project_roundtrip():
    m = Mask(sources=[RectShape(0.1, 0.2, 0.3, 0.4), PolygonShape([(0, 0), (1, 0), (0, 1)], op="subtract")],
             invert=True)
    back = project._dict_to_mask(project._mask_to_dict(m))
    assert np.allclose(back.resolve(50, 80), m.resolve(50, 80))
