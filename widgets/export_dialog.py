"""Export… — format, quality and size, with the exact resulting file size.

The full-resolution image is rendered once when the dialog opens (on a worker
thread); every settings change then re-encodes it in memory, also off the UI
thread, so the size shown is what the file will really be.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PyQt6.QtCore import Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtWidgets import (
    QComboBox, QDialog, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QPushButton,
    QSlider, QVBoxLayout, QWidget,
)

from widgets import theme

# (key, label, extension, lossy, note)
FORMATS = [
    ("jpg", "JPEG", ".jpg", True, "Best for photos. Smallest files; quality 90–95 looks lossless."),
    ("png", "PNG", ".png", False, "Lossless. Large files; good for graphics or further editing."),
    ("tif", "TIFF", ".tif", False, "Lossless, uncompressed. For print shops and archiving."),
    ("webp", "WebP", ".webp", True, "Smaller than JPEG at the same quality; for the web."),
]
SCALES = [(1.0, "Full resolution"), (0.75, "75 %"), (0.5, "50 %"), (0.25, "25 %")]


def human_size(n: int) -> str:
    if n >= 1_000_000:
        return f"{n / 1_000_000:.1f} MB"
    if n >= 1000:
        return f"{n / 1000:.0f} KB"
    return f"{n} B"


class _Job(QThread):
    done = pyqtSignal(int, object)          # request id, result

    def __init__(self, rid, fn):
        super().__init__()
        self.rid, self.fn = rid, fn

    def run(self):
        try:
            self.done.emit(self.rid, self.fn())
        except Exception:
            self.done.emit(self.rid, None)


class ExportDialog(QDialog):
    def __init__(self, parent, ctl, rendered: np.ndarray | None = None):
        super().__init__(parent)
        self.setWindowTitle("Export")
        self.setMinimumWidth(440)
        self.ctl = ctl
        self.full: np.ndarray | None = rendered
        self._jobs: list[_Job] = []
        self._rid = 0
        self.exported_path: str | None = None

        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 16)
        v.setSpacing(10)
        title = QLabel("Export image")
        title.setStyleSheet("font-size: 15px; font-weight: 600;")
        v.addWidget(title)

        form = QFormLayout()
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(10)
        self.fmt = QComboBox()
        for key, label, ext, _lossy, _note in FORMATS:
            self.fmt.addItem(f"{label}  ({ext})", key)
        keys = [f[0] for f in FORMATS]
        self.fmt.setCurrentIndex(keys.index(ctl.config.export_format)
                                 if ctl.config.export_format in keys else 0)
        form.addRow("Format", self.fmt)

        qrow = QWidget()
        qh = QHBoxLayout(qrow)
        qh.setContentsMargins(0, 0, 0, 0)
        self.quality = QSlider(Qt.Orientation.Horizontal)
        self.quality.setRange(50, 100)
        self.quality.setValue(int(ctl.config.jpeg_quality))
        self.lbl_quality = QLabel()
        self.lbl_quality.setMinimumWidth(28)
        qh.addWidget(self.quality, 1)
        qh.addWidget(self.lbl_quality)
        self.lbl_q_title = QLabel("Quality")
        form.addRow(self.lbl_q_title, qrow)

        self.scale = QComboBox()
        form.addRow("Size", self.scale)
        v.addLayout(form)

        self.lbl_note = QLabel()
        self.lbl_note.setWordWrap(True)
        self.lbl_note.setStyleSheet(f"color: {theme.MUTED};")
        v.addWidget(self.lbl_note)

        box = QWidget()
        box.setStyleSheet(f"background: {theme.BASE}; border: 1px solid {theme.BORDER}; "
                          "border-radius: 6px;")
        bh = QHBoxLayout(box)
        bh.setContentsMargins(12, 10, 12, 10)
        self.lbl_pixels = QLabel()
        self.lbl_pixels.setStyleSheet("border: none;")
        self.lbl_bytes = QLabel("Calculating…")
        self.lbl_bytes.setStyleSheet("border: none; font-size: 14px; font-weight: 600;")
        bh.addWidget(self.lbl_pixels, 1)
        bh.addWidget(self.lbl_bytes)
        v.addWidget(box)

        btns = QHBoxLayout()
        btns.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.btn_export = QPushButton("Export…")
        self.btn_export.setProperty("primary", True)
        self.btn_export.setDefault(True)
        self.btn_export.setEnabled(False)
        self.btn_export.clicked.connect(self._export)
        btns.addWidget(cancel)
        btns.addWidget(self.btn_export)
        v.addLayout(btns)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self._estimate)
        self.fmt.currentIndexChanged.connect(self._changed)
        self.quality.valueChanged.connect(self._changed)
        self.scale.currentIndexChanged.connect(self._changed)

        self._est_wh = ctl.doc.output_size()                     # exact, before rendering
        self._fill_scales()
        self._changed()
        if self.full is None:
            self._start(lambda: self.ctl.render(full=True), self._got_full)
        else:
            self._got_full(self.full)

    # --- settings ----------------------------------------------------------

    def _fmt(self):
        return FORMATS[self.fmt.currentIndex()]

    def _full_wh(self):
        if self.full is not None:
            return self.full.shape[1], self.full.shape[0]
        return self._est_wh

    def _fill_scales(self):
        w, h = self._full_wh()
        cur = self.scale.currentIndex()
        self.scale.blockSignals(True)
        self.scale.clear()
        for s, label in SCALES:
            sw, sh = max(1, round(w * s)), max(1, round(h * s))
            self.scale.addItem(f"{label} — {sw} × {sh} px", s)
        self.scale.setCurrentIndex(max(0, cur))
        self.scale.blockSignals(False)

    def _changed(self, *_):
        key, label, ext, lossy, note = self._fmt()
        self.quality.setVisible(lossy)
        self.lbl_quality.setVisible(lossy)
        self.lbl_q_title.setVisible(lossy)
        self.lbl_quality.setText(str(self.quality.value()))
        self.lbl_note.setText(note)
        w, h = self._full_wh()
        s = self.scale.currentData() or 1.0
        sw, sh = max(1, round(w * s)), max(1, round(h * s))
        full = "  ·  full resolution" if s >= 0.999 else ""
        self.lbl_pixels.setText(f"{sw} × {sh} px  ·  {sw * sh / 1e6:.1f} MP{full}")
        self.lbl_bytes.setText("Calculating…")
        self._timer.start()

    # --- background work ---------------------------------------------------

    def _start(self, fn, on_done):
        self._rid += 1
        job = _Job(self._rid, fn)
        job.done.connect(lambda rid, res: on_done(res) if rid == self._rid else None)
        # Drop only threads that have fully exited: `finished` fires just before
        # the thread ends, and destroying a still-running QThread aborts the app.
        self._jobs = [j for j in self._jobs if not j.isFinished()]
        self._jobs.append(job)
        job.start()

    def _got_full(self, img):
        if img is None:
            self.lbl_bytes.setText("Couldn't render")
            return
        self.full = img
        self._fill_scales()
        self.btn_export.setEnabled(True)
        self._changed()

    def _estimate(self):
        if self.full is None:
            return
        _key, _label, ext, _lossy, _note = self._fmt()
        q = self.quality.value()
        s = self.scale.currentData() or 1.0
        img = self.full
        self._start(lambda: self.ctl.encoded_size(img, ext, q, s),
                    lambda n: self.lbl_bytes.setText(human_size(n) if n else "—"))

    # --- export ------------------------------------------------------------

    def settings(self) -> dict:
        key, _label, ext, _lossy, _note = self._fmt()
        return {"format": key, "ext": ext, "quality": self.quality.value(),
                "scale": self.scale.currentData() or 1.0}

    def _export(self):
        st = self.settings()
        src = self.ctl.path
        folder = self.ctl.config.last_dir or (str(src.parent) if src else str(Path.home()))
        stem = (src.stem if src else "image") + "-edit"
        label = self._fmt()[1]
        path, _ = QFileDialog.getSaveFileName(
            self, "Export image", str(Path(folder) / f"{stem}{st['ext']}"),
            f"{label} (*{st['ext']} *{st['ext'].upper()})")
        if not path:
            return
        if Path(path).suffix.lower() not in (st["ext"], ".jpeg" if st["ext"] == ".jpg" else st["ext"]):
            path += st["ext"]
        if self.export_to(path):
            self.accept()

    def export_to(self, path: str) -> bool:
        st = self.settings()
        ok = self.ctl.save(path, quality=st["quality"], scale=st["scale"], rendered=self.full)
        if ok:
            self.exported_path = path
            self.ctl.config.export_format = st["format"]
            if self._fmt()[3]:
                self.ctl.config.jpeg_quality = st["quality"]
        return ok

    def done(self, r):
        for j in list(self._jobs):
            j.wait(10000)
        super().done(r)
