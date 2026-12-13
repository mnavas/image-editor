"""Slow steps keep the window responsive: they run on a worker thread while the
event loop keeps going (no "not responding"), with a spinner and busy cursor.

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
from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import QApplication

from config import Config
from widgets.main_window import MainWindow


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def win(app):
    w = MainWindow(Config())
    w.resize(1000, 700)
    w.show()
    path = os.path.join(tempfile.mkdtemp(), "b.png")
    cv2.imwrite(path, np.full((200, 300, 3), 100, np.uint8))
    assert w.open_path(path)
    yield w
    w.close()


def _ticker(app):
    """Counts how often the main thread's event loop gets to run."""
    ticks = {"n": 0}
    t = QTimer()
    t.setInterval(20)
    t.timeout.connect(lambda: ticks.__setitem__("n", ticks["n"] + 1))
    t.start()
    return t, ticks


def test_event_loop_keeps_running_during_a_slow_step(app, win):
    timer, ticks = _ticker(app)
    seen = {}

    def slow():
        time.sleep(1.0)
        return "done"

    QTimer.singleShot(500, lambda: seen.update(overlay=win._busy_overlay.isVisible(),
                                               text=win._busy_overlay.text(),
                                               cursor=QApplication.overrideCursor() is not None))
    assert win._await(slow, "Testing…") == "done"
    timer.stop()
    assert ticks["n"] >= 25                  # ~50 possible in 1 s; a frozen loop gives 0
    assert seen == {"overlay": True, "text": "Testing…", "cursor": True}
    assert not win._busy_overlay.isVisible()
    assert QApplication.overrideCursor() is None


def test_quick_steps_show_no_spinner(app, win):
    shown = []
    QTimer.singleShot(0, lambda: shown.append(win._busy_overlay.isVisible()))
    win._await(lambda: 1, "Quick")
    app.processEvents()
    assert shown in ([], [False]) and not win._busy_overlay.isVisible()


def test_errors_reach_the_caller_and_the_spinner_goes_away(app, win):
    def boom():
        time.sleep(0.3)
        raise ValueError("bad")
    with pytest.raises(ValueError):
        win._await(boom, "x", delay_ms=0)
    assert not win._busy_overlay.isVisible() and QApplication.overrideCursor() is None
    assert not win._busy


def test_slow_render_after_crop_does_not_freeze(app, win, monkeypatch):
    real = win.ctl.render

    def slow_render(*a, **k):
        time.sleep(0.6)
        return real(*a, **k)

    monkeypatch.setattr(win.ctl, "render", slow_render)
    timer, ticks = _ticker(app)
    win._set_tool("crop")
    win.canvas._crop_rect = (0.0, 0.0, 0.5, 0.5)
    win._apply_crop()
    timer.stop()
    assert ticks["n"] >= 12
    assert win.lbl_size.text() == "150 × 100 px"


def test_job_failure_is_reported_not_crashed(app, win):
    def work():
        raise RuntimeError("model missing")
    got = []
    win._run_job(work, got.append, "Trying…")
    assert got == [(False, None)]
    assert "model missing" in win.status.text()


def test_previews_wait_for_the_slow_step(app, win):
    """A preview requested mid-step is retried after it, not run re-entrantly."""
    calls = []
    orig = win._display
    win._display = lambda img, **k: (calls.append(img.shape), orig(img, **k))

    def slow():
        QTimer.singleShot(50, win._render_preview)   # fires while busy
        time.sleep(0.5)
        return None

    win._await(slow, "x")
    assert calls == []                                 # nothing ran during the step
    deadline = time.time() + 2
    while not calls and time.time() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert calls                                       # …and it ran right after
