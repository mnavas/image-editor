"""Export dialog, History panel, sharp close-up zoom, histogram and Open Recent.

Run: QT_QPA_PLATFORM=offscreen .venv/bin/python -m pytest tests
"""
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import cv2
import numpy as np
import pytest

pytest.importorskip("PyQt6")
from PyQt6.QtWidgets import QApplication

import config as config_mod
from config import Config
from core.layers import Layer
from widgets import histogram
from widgets.export_dialog import ExportDialog
from widgets.main_window import MainWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def _image(w=1200, h=800):
    path = os.path.join(tempfile.mkdtemp(), "photo.png")
    img = np.zeros((h, w, 3), np.uint8)
    img[:, :, 1] = np.linspace(0, 255, w, dtype=np.uint8)[None, :]
    img[::7, :, 2] = 255                                   # fine detail
    cv2.imwrite(path, img)
    return path


@pytest.fixture
def win(app):
    cfg = Config()
    cfg.proxy_max_side = 400                               # preview is 400 px wide
    w = MainWindow(cfg)
    w.resize(1200, 800)
    w.show()
    assert w.open_path(_image())
    app.processEvents()
    yield w
    w._wait_for_detail()
    w.close()


# --- export ---------------------------------------------------------------

def _dialog(app, win):
    dlg = ExportDialog(win, win.ctl)
    for j in list(dlg._jobs):
        j.wait(20000)
    app.processEvents()
    assert dlg.full is not None and dlg.btn_export.isEnabled()
    return dlg


def test_export_jpeg_half_size_with_quality(app, win):
    dlg = _dialog(app, win)
    dlg.fmt.setCurrentIndex(0)                              # JPEG
    dlg.quality.setValue(80)
    dlg.scale.setCurrentIndex(2)                            # 50 %
    out = os.path.join(tempfile.mkdtemp(), "out.jpg")
    assert dlg.export_to(out)
    img = cv2.imread(out)
    assert img.shape[:2] == (400, 600)
    assert os.path.getsize(out) == win.ctl.encoded_size(dlg.full, ".jpg", 80, 0.5)
    assert win.ctl.config.export_format == "jpg" and win.ctl.config.jpeg_quality == 80
    dlg.reject()


def test_export_full_resolution_png_and_webp(app, win):
    dlg = _dialog(app, win)
    assert "1200 × 800 px" in dlg.scale.itemText(0)
    for idx, ext in ((1, ".png"), (3, ".webp")):
        dlg.fmt.setCurrentIndex(idx)
        assert dlg.quality.isHidden() == (ext == ".png")
        out = os.path.join(tempfile.mkdtemp(), "out" + ext)
        assert dlg.export_to(out)
        assert cv2.imread(out).shape[:2] == (800, 1200)     # full resolution
    dlg.reject()


def test_quality_changes_the_estimated_size(app, win):
    full = win.ctl.render(full=True)
    lo = win.ctl.encoded_size(full, ".jpg", 50)
    hi = win.ctl.encoded_size(full, ".jpg", 100)
    assert 0 < lo < hi


# --- history --------------------------------------------------------------

def test_history_lists_steps_and_jumps_back(app, win):
    doc = win.ctl.doc
    doc.add_layer(Layer(kind="adjust_set", name="Local adjust", params={"recipe": []}))
    win.ctl.apply_crop((0.0, 0.0, 0.5, 0.5))
    doc.add_layer(Layer(kind="adjust_set", name="Second", params={"recipe": []}))
    win.refresh_from_engine()
    items = [win.history_list.item(i).text() for i in range(win.history_list.count())]
    assert items == ["Open — photo.png", "Local adjust", "Crop", "Second"]
    assert win.history_list.currentRow() == 3
    win._on_history_clicked(win.history_list.item(1))       # back to after "Local adjust"
    assert len(doc.layers) == 1 and doc.crop_rect is None
    assert win.history_list.currentRow() == 1 and win.history_list.count() == 4
    win._on_history_clicked(win.history_list.item(3))       # and forward again
    assert len(doc.layers) == 2 and doc.crop_rect is not None


def test_new_edit_after_going_back_drops_the_redo_steps(app, win):
    doc = win.ctl.doc
    doc.add_layer(Layer(kind="adjust_set", name="A", params={"recipe": []}))
    doc.add_layer(Layer(kind="adjust_set", name="B", params={"recipe": []}))
    win.refresh_from_engine()
    win._on_history_clicked(win.history_list.item(1))
    doc.add_layer(Layer(kind="adjust_set", name="C", params={"recipe": []}))
    win.refresh_from_engine()
    items = [win.history_list.item(i).text() for i in range(win.history_list.count())]
    assert items == ["Open — photo.png", "A", "C"]


# --- sharp zoom -----------------------------------------------------------

def _wait_for_sharp_view(app, win, seconds=20):
    """On a slow machine a queued preview refresh can drop the first full-resolution
    render; the window then asks for it again by itself, so wait for the result."""
    end = time.monotonic() + seconds
    while not win.canvas.has_detail() and time.monotonic() < end:
        app.processEvents()
        time.sleep(0.01)


def test_zooming_past_the_preview_loads_full_resolution(app, win):
    win.config.proxy_max_side = 1000                        # wider than the canvas
    assert win.open_path(win.ctl.path)
    assert win.canvas._pixmap.width() == 1000
    assert win.canvas.width() < 1000
    assert not win.canvas.needs_detail()                    # fit: preview is enough
    win.canvas.actual_pixels()                              # 100 % of the 1200 px photo
    assert win.canvas.needs_detail()
    win._render_detail()
    _wait_for_sharp_view(app, win)
    assert win.canvas.has_detail() and win.canvas._detail.width() == 1200
    # an edit replaces the preview → the detail is stale and is dropped
    win.sliders["exposure"].setValue(30)
    win._render_preview()
    assert not win.canvas.has_detail()
    win._render_detail()
    _wait_for_sharp_view(app, win)
    assert win.canvas.has_detail()


def test_stale_detail_is_ignored(app, win):
    win.canvas.actual_pixels()
    gen = win.canvas.generation()
    win._render_preview()                                   # preview changes meanwhile
    assert not win.canvas.set_detail(win.ctl.render(full=True), gen)


# --- histogram ------------------------------------------------------------

def test_histogram_flags_clipping():
    black = histogram.compute(np.zeros((50, 50, 3), np.uint8))
    assert black["black"] == 1.0 and black["white"] == 0.0
    mid = histogram.compute(np.full((50, 50, 3), 128, np.uint8))
    assert mid["black"] == 0.0 and mid["lum"].argmax() == 128


def test_histogram_follows_the_preview(app, win):
    before = win.histogram.data()["lum"].copy()
    win.sliders["exposure"].setValue(60)
    win._render_preview()
    after = win.histogram.data()["lum"]
    assert (np.arange(256) * after).sum() / after.sum() > (np.arange(256) * before).sum() / before.sum()


# --- recent files ---------------------------------------------------------

def test_recent_files_newest_first_without_duplicates(app, win, monkeypatch, tmp_path):
    cfg = win.config
    a, b = _image(40, 30), _image(40, 30)
    win.open_path(a)
    win.open_path(b)
    win.open_path(a)
    assert cfg.recent[:2] == [str(os.path.realpath(a)), str(os.path.realpath(b))]
    for i in range(15):
        cfg.add_recent(f"/tmp/x{i}.jpg")
    assert len(cfg.recent) == config_mod.MAX_RECENT
    win._fill_recent_menu()
    acts = [x for x in win.recent_menu.actions() if x.text()]
    assert acts[-1].text() == "Clear Recent"
    assert not acts[0].isEnabled()                          # /tmp/x14.jpg doesn't exist
    # config round-trip
    monkeypatch.setattr(config_mod, "CONFIG_PATH", tmp_path / "c.json")
    cfg.save()
    back = Config.load()
    assert back.recent == cfg.recent and back.export_format == cfg.export_format


def test_opening_a_missing_recent_file_removes_it(app, win):
    win.config.recent = ["/nonexistent/photo.jpg"]
    win._open_recent("/nonexistent/photo.jpg")
    assert win.config.recent == []


def test_output_size_matches_the_real_render(app, win):
    doc = win.ctl.doc
    for crop in (None, (0.1, 0.13, 0.37, 0.71)):
        for _ in range(4):
            win.ctl.rotate(True)
            doc.crop_rect = crop
            h, w = doc.render(1.0).shape[:2]
            assert doc.output_size() == (w, h)
