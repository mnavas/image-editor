"""MainWindow — a Photoshop-style workspace over the full-resolution engine.

Layout: tool bar on the left (one key per tool), a tool options bar on top that
changes with the tool, the canvas in the middle, panels on the right (Adjust /
Curves / Color / Place, with Layers always visible underneath) and a status bar
with the zoom level and image size.

The live preview renders a proxy on a 60 ms debounce; saving always renders full
resolution; the heavy AI jobs (LaMa erase, SAM subject) run on a worker thread.
"""
from __future__ import annotations

import os
from pathlib import Path

from PyQt6.QtCore import QEventLoop, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QActionGroup, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup, QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox,
    QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QMainWindow, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
    QMenu, QSlider, QSpinBox, QSplitter, QStackedWidget, QTabWidget, QToolBar, QToolButton,
    QVBoxLayout, QWidget,
)

from app_controller import GLOBAL_ADJUST_KEYS, AppController
from config import Config
from core import commands
from core.film_luts import FILM_SIMS
from widgets import theme, tool_icons
from widgets.agent_toast import AgentToast
from widgets.busy import BusyOverlay
from widgets.canvas import Canvas
from widgets.command_palette import CommandPalette
from widgets.curve_editor import CurveEditor
from widgets.export_dialog import ExportDialog
from widgets.histogram import Histogram

# The native OS file dialog matches globs case-sensitively, so plain "*.jpg" hides
# ".JPG" and folders look empty. List both cases.
_IMG_EXTS = ("jpg", "jpeg", "jpe", "jfif", "png", "tif", "tiff", "bmp", "webp")
_PATTERNS = " ".join(f"*.{e} *.{e.upper()}" for e in _IMG_EXTS)
_OPEN_FILTER = f"Images ({_PATTERNS});;All files (*)"

# (id, name, shortcut, how to use it). None = separator.
TOOLS = [
    ("hand", "Move / pan", "H", "Drag to pan, wheel to zoom, double-click to fit. "
                                "Hold Space for it in any tool."),
    ("zoom", "Zoom", "Z", "Click to zoom in, Alt+click to zoom out, double-click to fit."),
    None,
    ("rect", "Rectangle select", "M", "Drag a rectangle. Shift adds, Alt subtracts, "
                                      "Shift+Alt intersects; a click deselects."),
    ("ellipse", "Ellipse select", "Shift+M", "Drag an ellipse. Shift adds, Alt subtracts, "
                                             "Shift+Alt intersects."),
    ("lasso", "Lasso select", "L", "Draw around an area freehand; it closes when you let go. "
                                   "Shift adds, Alt subtracts."),
    ("brush", "Selection brush", "B", "Paint to select. Alt+paint removes from the selection. "
                                      "[ and ] change the size."),
    None,
    ("crop", "Crop", "C", "Drag the crop, then Enter to apply or Esc to cancel."),
    ("heal", "Heal / remove", "J", "Paint over a spot or object; it's filled in from its "
                                   "surroundings when you let go. [ and ] change the size."),
    ("warp", "Reshape (liquify)", "R", "Drag to push pixels, then Apply. [ and ] change the size."),
]
_TOOL_NAMES = {t[0]: t[1] for t in TOOLS if t}
_TOOL_TIPS = {t[0]: t[3] for t in TOOLS if t}
_SEL_MODES = (("new", "New"), ("add", "Add"), ("subtract", "Subtract"), ("intersect", "Intersect"))
_LABELS = {"exposure": "Exposure", "brightness": "Brightness", "contrast": "Contrast",
           "highlights": "Highlights", "shadows": "Shadows", "saturation": "Saturation",
           "vibrance": "Vibrance", "temperature": "Temperature", "tint": "Tint",
           "clarity": "Clarity", "texture": "Texture", "sharpen": "Sharpen", "dehaze": "Dehaze"}


class _RenderWorker(QThread):
    """Runs a pure (Qt-free) render callable off the main thread."""
    done = pyqtSignal(object)

    def __init__(self, fn):
        super().__init__()
        self._fn = fn

    def run(self):
        try:
            self.done.emit(self._fn())
        except Exception:
            self.done.emit(None)


class _Task(QThread):
    """Runs a callable off the main thread and keeps its result or exception."""

    def __init__(self, fn):
        super().__init__()
        self._fn = fn
        self.result = None
        self.error: BaseException | None = None

    def run(self):
        try:
            self.result = self._fn()
        except BaseException as e:                     # re-raised on the main thread
            self.error = e


class _Slider(QSlider):
    """Horizontal slider that snaps back to its default on double-click."""

    def __init__(self, lo, hi, val, default=None):
        super().__init__(Qt.Orientation.Horizontal)
        self.setRange(lo, hi)
        self.setValue(val)
        self.default = val if default is None else default
        self.setToolTip("Double-click to reset")

    def mouseDoubleClickEvent(self, event):
        self.setValue(self.default)

    def set_quiet(self, v):
        """Set without notifying the engine, but keep the value label in sync."""
        self.blockSignals(True)
        self.setValue(v)
        self.blockSignals(False)
        refresh = getattr(self, "_refresh_label", None)
        if refresh:
            refresh(self.value())


def _slider_row(label: str, slider: QSlider, fmt=str) -> QWidget:
    """Label on the left, live value on the right, slider underneath."""
    w = QWidget()
    v = QVBoxLayout(w)
    v.setContentsMargins(0, 2, 0, 2)
    v.setSpacing(2)
    top = QHBoxLayout()
    name = QLabel(label)
    val = QLabel(fmt(slider.value()))
    val.setAlignment(Qt.AlignmentFlag.AlignRight)
    val.setMinimumWidth(40)

    def show(x):
        val.setText(fmt(x))
        changed = x != getattr(slider, "default", x)
        val.setStyleSheet(f"color: {theme.ACCENT if changed else theme.MUTED};")
    slider.valueChanged.connect(show)
    slider._refresh_label = show
    show(slider.value())
    top.addWidget(name)
    top.addStretch(1)
    top.addWidget(val)
    v.addLayout(top)
    v.addWidget(slider)
    return w


def _section(text: str) -> QLabel:
    lbl = QLabel(text.upper())
    lbl.setStyleSheet(f"color: {theme.MUTED}; font-size: 11px; font-weight: 600; "
                      "letter-spacing: 1px; margin-top: 10px;")
    return lbl


def _hint(text: str, wrap: bool = True) -> QLabel:
    lbl = QLabel(text)
    lbl.setWordWrap(wrap)
    lbl.setStyleSheet(f"color: {theme.MUTED};")
    return lbl


def _primary(btn: QPushButton) -> QPushButton:
    btn.setProperty("primary", True)
    return btn


def _segmented(names, on_pick, checked: str) -> tuple[QWidget, dict]:
    w = QWidget()
    h = QHBoxLayout(w)
    h.setContentsMargins(0, 0, 0, 0)
    h.setSpacing(0)
    group = QButtonGroup(w)
    group.setExclusive(True)
    btns = {}
    for key, text in names:
        b = QPushButton(text)
        b.setCheckable(True)
        b.setProperty("seg", True)
        b.setChecked(key == checked)
        b.clicked.connect(lambda _c, k=key: on_pick(k))
        group.addButton(b)
        h.addWidget(b)
        btns[key] = b
    return w, btns


class MainWindow(QMainWindow):
    def __init__(self, config: Config):
        super().__init__()
        self.config = config
        self.ctl = AppController(config)
        self.setWindowTitle("image-editor")
        self.resize(1440, 900)

        self._show_selection = True
        self._sel_mode = "new"
        self._heal_frac = 0.02
        self._doc_widgets: list = []        # enabled only while an image is open

        self.canvas = Canvas()
        self.canvas.brush_started.connect(self._brush_started)
        self.canvas.brush_moved.connect(self._brush_moved)
        self.canvas.brush_ended.connect(self._brush_ended)
        self.canvas.warp_dragged.connect(self._warp_dragged)
        self.canvas.shape_drawn.connect(self._shape_drawn)
        self.canvas.zoom_changed.connect(self._on_zoom_changed)
        self.canvas.file_dropped.connect(self._open_dropped)
        self.canvas.detail_wanted.connect(lambda _g: self._detail_timer.start())
        self._detail_worker = None
        self._detail_again = False
        self._full_cache = None                 # (canvas generation, full-res render)
        self._detail_timer = QTimer(self)
        self._detail_timer.setSingleShot(True)
        self._detail_timer.setInterval(350)     # wait for zooming / editing to pause
        self._detail_timer.timeout.connect(self._render_detail)

        split = QSplitter(Qt.Orientation.Horizontal)
        split.setChildrenCollapsible(False)
        split.addWidget(self.canvas)
        split.addWidget(self._build_panels())
        split.setStretchFactor(0, 1)
        split.setSizes([1100, 330])
        self.setCentralWidget(split)

        self._preview_timer = QTimer(self)
        self._preview_timer.setSingleShot(True)
        self._preview_timer.setInterval(60)
        self._preview_timer.timeout.connect(self._render_preview)

        self._worker = None
        self._busy = False                      # a slow step is running (see _await)
        self._ai_warm = False                   # an AI model has run this session
        self._busy_overlay = BusyOverlay(self.canvas)
        self._build_status_bar()
        self._build_tool_bar()
        self._build_options_bar()
        self._build_menubar()
        self._build_shortcuts()
        self._toast = AgentToast(self)
        self._control = None
        self._maybe_start_control_server()
        self._set_tool("hand")
        self._set_enabled(False)

    # --- command palette (Ctrl+K) -----------------------------------------

    def _open_command_palette(self):
        doc = self.ctl.doc
        if doc is None:
            return
        entries = commands.command_list(doc)
        CommandPalette(
            self, entries,
            on_choose=lambda cid: self._run_menu_command(commands.REGISTRY[cid]),
        ).exec()

    def note_agent_action(self, text: str):
        """Flash a toast when the agent bridge changes the live document."""
        self._toast.show_message(text)

    # --- agent bridge (opt-in) --------------------------------------------

    def _maybe_start_control_server(self):
        """Start the loopback control server if IMAGE_EDITOR_CONTROL is set.

        Value "1" picks a free port; a number binds that port. The port+token are
        written to ~/.cache/image-editor/control.json for `mcp_server.py --bridge`.
        """
        val = os.environ.get("IMAGE_EDITOR_CONTROL")
        if not val:
            return
        try:
            from control_server import ControlServer
            port = int(val) if val.isdigit() else 0
            self._control = ControlServer(self, port=port)
            print(f"[image-editor] control server on 127.0.0.1:{self._control.port}")
        except Exception as e:                           # never block app launch
            print(f"[image-editor] control server failed to start: {e}")

    def closeEvent(self, event):
        if self._control is not None:
            self._control.close()
        # let background renders finish: Qt aborts if a running thread is destroyed
        self._detail_timer.stop()
        self._preview_timer.stop()
        for w in (self._detail_worker, self._worker):
            if w is not None and w.isRunning():
                w.wait()
        super().closeEvent(event)

    # ======================================================================
    # UI construction
    # ======================================================================

    def _build_status_bar(self):
        sb = self.statusBar()
        sb.setSizeGripEnabled(False)
        self.status = QLabel("")
        self.status.setStyleSheet(f"color: {theme.TEXT};")
        sb.addWidget(self.status, 1)
        self.lbl_tool = QLabel("")
        self.lbl_size = QLabel("")
        self.lbl_zoom = QLabel("")
        for w in (self.lbl_tool, self.lbl_size, self.lbl_zoom):
            sb.addPermanentWidget(w)

    def _build_tool_bar(self):
        tb = QToolBar("Tools")
        tb.setObjectName("tools")
        tb.setMovable(False)
        tb.setOrientation(Qt.Orientation.Vertical)
        tb.setIconSize(QSize(24, 24))
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(Qt.ToolBarArea.LeftToolBarArea, tb)
        group = QActionGroup(self)
        group.setExclusive(True)
        self._tool_actions = {}
        for t in TOOLS:
            if t is None:
                tb.addSeparator()
                continue
            tid, name, key, tip = t
            act = QAction(tool_icons.icon(tid), name, self)
            act.setCheckable(True)
            act.setShortcut(QKeySequence(key))
            act.setToolTip(f"<b>{name}</b> &nbsp;({key})<br>{tip}")
            act.triggered.connect(lambda _c, i=tid: self._set_tool(i))
            group.addAction(act)
            tb.addAction(act)
            self._tool_actions[tid] = act
            self._doc_widgets.append(act)
        tb.addSeparator()
        self.act_place = QAction(tool_icons.icon("place"), "Place image…", self)
        self.act_place.setShortcut(QKeySequence("Ctrl+Shift+P"))
        self.act_place.setToolTip("<b>Place image…</b> &nbsp;(Ctrl+Shift+P)<br>"
                                  "Blend another image in seamlessly, colour-matched.")
        self.act_place.triggered.connect(self._insert_image)
        tb.addAction(self.act_place)
        self._doc_widgets.append(self.act_place)

    # --- tool options bar --------------------------------------------------

    def _build_options_bar(self):
        tb = QToolBar("Tool options")
        tb.setObjectName("options")
        tb.setMovable(False)
        self.addToolBar(Qt.ToolBarArea.TopToolBarArea, tb)
        self.lbl_opt_tool = QLabel("")
        self.lbl_opt_tool.setStyleSheet("font-weight: 600; padding-right: 10px;")
        self.lbl_opt_tool.setMinimumWidth(130)
        tb.addWidget(self.lbl_opt_tool)
        self.opt_stack = QStackedWidget()
        self.opt_stack.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        tb.addWidget(self.opt_stack)
        self._opt_pages = {}
        for name, build in (("nav", self._opt_nav), ("select", self._opt_select),
                            ("crop", self._opt_crop), ("heal", self._opt_heal),
                            ("warp", self._opt_warp)):
            page = QWidget()
            h = QHBoxLayout(page)
            h.setContentsMargins(0, 0, 0, 0)
            h.setSpacing(6)
            build(h)
            h.addStretch(1)
            self.opt_stack.addWidget(page)
            self._opt_pages[name] = page
            self._doc_widgets.append(page)

    def _size_control(self, h, lo, hi, val, on_change) -> QSlider:
        h.addWidget(QLabel("Size"))
        s = _Slider(lo, hi, val)
        s.setFixedWidth(130)
        lbl = QLabel(str(val))
        lbl.setMinimumWidth(24)
        lbl.setStyleSheet(f"color: {theme.MUTED};")
        s.valueChanged.connect(lambda x: (lbl.setText(str(x)), on_change(x)))
        h.addWidget(s)
        h.addWidget(lbl)
        return s

    def _vsep(self, h):
        line = QLabel("")
        line.setFixedWidth(1)
        line.setFixedHeight(22)
        line.setStyleSheet(f"background: {theme.BORDER};")
        h.addSpacing(4)
        h.addWidget(line)
        h.addSpacing(4)

    def _opt_nav(self, h):
        for text, tip, fn in (("−", "Zoom out (Ctrl+−)", lambda: self.canvas.zoom_by(1 / 1.25)),
                              ("+", "Zoom in (Ctrl++)", lambda: self.canvas.zoom_by(1.25)),
                              ("Fit", "Fit on screen (Ctrl+0)", self.canvas.fit),
                              ("100%", "Actual pixels (Ctrl+1)", self.canvas.actual_pixels)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            h.addWidget(b)
        self._vsep(h)
        self.lbl_nav_hint = _hint("", wrap=False)
        h.addWidget(self.lbl_nav_hint)

    def _opt_select(self, h):
        seg, self.sel_mode_btns = _segmented(_SEL_MODES, self._set_sel_mode, "new")
        seg.setToolTip("How a new selection combines with the current one.\n"
                       "Or hold Shift (add), Alt (subtract), Shift+Alt (intersect) while drawing.")
        h.addWidget(seg)
        self.sel_size_box = QWidget()
        sh = QHBoxLayout(self.sel_size_box)
        sh.setContentsMargins(8, 0, 0, 0)
        self.brush_slider = self._size_control(sh, 1, 20, 3, self._on_brush_size)
        h.addWidget(self.sel_size_box)
        self._vsep(h)
        for text, tip, fn, attr in (
            ("Select subject", "Find the object inside the rough selection (AI)", self._select_subject, "btn_subject"),
            ("Invert", "Select everything else (Ctrl+Shift+I)", self._invert_selection, "btn_invert"),
            ("Deselect", "Drop the selection (Ctrl+D)", self._clear_sel, "btn_clear"),
        ):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(fn)
            setattr(self, attr, b)
            h.addWidget(b)
        self._vsep(h)
        self.btn_erase = QPushButton("Erase selection")
        self.btn_erase.setToolTip("Remove what's selected and fill it in from its surroundings (Delete)")
        self.btn_erase.clicked.connect(self._erase)
        self.btn_person = QPushButton("Remove person")
        self.btn_person.setToolTip("Brush roughly over a person, then this finds and removes them (AI)")
        self.btn_person.clicked.connect(self._remove_person)
        h.addWidget(self.btn_erase)
        h.addWidget(self.btn_person)

    def _opt_crop(self, h):
        self.btn_apply_crop = _primary(QPushButton("✓ Apply crop"))
        self.btn_apply_crop.setToolTip("Enter")
        self.btn_apply_crop.clicked.connect(self._apply_crop)
        b_cancel = QPushButton("Cancel")
        b_cancel.setToolTip("Esc")
        b_cancel.clicked.connect(self._cancel_crop)
        b_clear = QPushButton("Undo all cropping")
        b_clear.setToolTip("Back to the full original frame")
        b_clear.clicked.connect(self._reset_crop)
        for b in (self.btn_apply_crop, b_cancel, b_clear):
            h.addWidget(b)
        self._vsep(h)
        for text, tip, cw in (("⟲ 90°", "Rotate left", False), ("⟳ 90°", "Rotate right", True)):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _c, c=cw: self._rotate(c))
            h.addWidget(b)
        self._vsep(h)
        h.addWidget(_hint("Drag on the image to set the crop.", wrap=False))

    def _opt_heal(self, h):
        self.heal_slider = self._size_control(h, 1, 20, 2, self._on_heal_size)
        self._vsep(h)
        h.addWidget(_hint("Paint over a spot or object — it's filled in when you let go. "
                          "For people: select roughly, then Remove person.", wrap=False))

    def _opt_warp(self, h):
        self.warp_size = self._size_control(h, 3, 50, 12, lambda x: self.ctl.set_warp_radius(x / 100.0))
        h.addWidget(QLabel("Strength"))
        self.warp_strength = _Slider(5, 100, 50)
        self.warp_strength.setFixedWidth(110)
        self.warp_strength.valueChanged.connect(lambda x: self.ctl.set_warp_strength(x / 100.0))
        h.addWidget(self.warp_strength)
        self._vsep(h)
        self.btn_apply_warp = _primary(QPushButton("✓ Apply reshape"))
        self.btn_apply_warp.clicked.connect(self._apply_warp)
        self.btn_reset_warp = QPushButton("Reset")
        self.btn_reset_warp.clicked.connect(self._reset_warp)
        h.addWidget(self.btn_apply_warp)
        h.addWidget(self.btn_reset_warp)

    # --- right panels ------------------------------------------------------

    def _build_panels(self) -> QWidget:
        split = QSplitter(Qt.Orientation.Vertical)
        split.setChildrenCollapsible(False)
        split.setMinimumWidth(300)
        split.setMaximumWidth(420)
        top = QWidget()
        tv = QVBoxLayout(top)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(0)
        hw = QWidget()
        hl = QVBoxLayout(hw)
        hl.setContentsMargins(10, 8, 10, 6)
        self.histogram = Histogram()
        hl.addWidget(self.histogram)
        tv.addWidget(hw)
        self.tabs = QTabWidget()
        tv.addWidget(self.tabs, 1)
        self.tabs.addTab(self._adjust_tab(), "Adjust")
        self.tabs.addTab(self._curves_tab(), "Curves")
        self.tabs.addTab(self._color_tab(), "Color")
        self.tabs.addTab(self._paste_tab(), "Place")
        split.addWidget(top)
        self.bottom_tabs = QTabWidget()
        self.bottom_tabs.addTab(self._layers_panel(), "Layers")
        self.bottom_tabs.addTab(self._history_panel(), "History")
        split.addWidget(self.bottom_tabs)
        split.setStretchFactor(0, 3)
        split.setStretchFactor(1, 1)
        split.setSizes([600, 260])
        return split

    def _scroll(self, w) -> QScrollArea:
        s = QScrollArea()
        s.setWidgetResizable(True)
        s.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        s.setWidget(w)
        return s

    def _panel(self) -> tuple[QWidget, QVBoxLayout]:
        w = QWidget()
        v = QVBoxLayout(w)
        v.setContentsMargins(12, 6, 12, 12)
        v.setSpacing(4)
        self._doc_widgets.append(w)
        return w, v

    def _adjust_tab(self) -> QWidget:
        rail, v = self._panel()
        v.addWidget(_section("Apply to"))
        seg, self.mode_btns = _segmented((("global", "Whole image"), ("selection", "Selection")),
                                         self._set_mode, "global")
        v.addWidget(seg)
        self.lbl_mode_hint = _hint("")
        v.addWidget(self.lbl_mode_hint)

        v.addWidget(_section("Auto"))
        auto_row = QHBoxLayout()
        auto_row.setSpacing(4)
        for cid, text, tip in (
            ("image.autoTone",         "Tone",   "Auto Tone — fix exposure, keep colour (Ctrl+Shift+L)"),
            ("image.autoLevels",       "Levels", "Auto Levels — per-channel contrast + colour"),
            ("image.autoWhiteBalance", "WB",     "Auto White Balance — remove a colour cast (Ctrl+Shift+B)"),
            ("image.normalize",        "CLAHE",  "Normalize — local contrast / CLAHE"),
        ):
            b = QPushButton(text)
            b.setToolTip(tip)
            b.clicked.connect(lambda _checked, i=cid: self._run_menu_command(commands.REGISTRY[i]))
            auto_row.addWidget(b)
        v.addLayout(auto_row)

        hdr = QHBoxLayout()
        hdr.addWidget(_section("Adjustments"))
        hdr.addStretch(1)
        b_reset = QPushButton("Reset all")
        b_reset.setFlat(True)
        b_reset.setStyleSheet(f"color: {theme.ACCENT}; border: none; background: transparent; "
                              "margin-top: 10px; padding: 0;")
        b_reset.clicked.connect(self._reset_sliders)
        hdr.addWidget(b_reset)
        v.addLayout(hdr)
        self.sliders = {}
        for key in GLOBAL_ADJUST_KEYS:
            s = _Slider(-100, 100, 0)
            s.valueChanged.connect(lambda val, k=key: self._on_slider(k, val))
            self.sliders[key] = s
            v.addWidget(_slider_row(_LABELS.get(key, key.capitalize()), s,
                                    fmt=(lambda x: f"{x * 0.03:+.2f}") if key == "exposure"
                                    else (lambda x: f"{x:+d}" if x else "0")))

        self.sel_box = QWidget()
        sv = QVBoxLayout(self.sel_box)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.addWidget(_section("Selection edge"))
        self.feather_slider = _Slider(0, 100, 13)
        self.feather_slider.valueChanged.connect(self._on_feather)
        sv.addWidget(_slider_row("Feather", self.feather_slider))
        self.chk_edge = QCheckBox("Snap the edge to the image (edge-aware)")
        self.chk_edge.setChecked(True)
        self.chk_edge.toggled.connect(self._on_edge_aware)
        sv.addWidget(self.chk_edge)
        self.btn_apply_sel = _primary(QPushButton("✓ Apply to selection"))
        self.btn_apply_sel.clicked.connect(self._commit_local)
        sv.addWidget(self.btn_apply_sel)
        v.addWidget(self.sel_box)

        v.addWidget(_section("Film look (whole image)"))
        self.film_box = QComboBox()
        self.film_box.addItem("original")
        for name in FILM_SIMS:
            self.film_box.addItem(name)
        self.film_box.currentTextChanged.connect(self._on_film)
        v.addWidget(self.film_box)
        v.addStretch(1)
        return self._scroll(rail)

    def _curves_tab(self) -> QWidget:
        rail, v = self._panel()
        v.addWidget(_section("Tone / colour curves"))
        self.curve_target_lbl = _hint("Editing: whole image")
        v.addWidget(self.curve_target_lbl)
        self.curve_channel = QComboBox()
        self.curve_channel.addItems(["master", "r", "g", "b"])
        self.curve_channel.currentTextChanged.connect(
            lambda ch: self.curve_editor.set_channel(ch))
        v.addWidget(self.curve_channel)
        self.curve_editor = CurveEditor()
        self.curve_editor.changed.connect(self._on_curves)
        v.addWidget(self.curve_editor)
        v.addWidget(_hint("Click to add a point, drag to shape, right-click to remove. "
                          "An S-curve adds contrast; a single channel shifts colour. "
                          "Switch Whole image / Selection in Adjust."))
        self.btn_apply_curve = _primary(QPushButton("✓ Apply to selection"))
        self.btn_apply_curve.clicked.connect(self._commit_local)
        v.addWidget(self.btn_apply_curve)
        btn_reset = QPushButton("Reset curves")
        btn_reset.clicked.connect(self._reset_curves)
        v.addWidget(btn_reset)
        v.addStretch(1)
        return self._scroll(rail)

    def _color_tab(self) -> QWidget:
        rail, v = self._panel()

        def slider(label, lo, hi, val, cb, default=None):
            s = _Slider(lo, hi, val, default)
            s.valueChanged.connect(cb)
            v.addWidget(_slider_row(label, s))
            return s

        v.addWidget(_section("Split-tone (colour grade)"))
        self.split_sliders = {
            "sh_hue": slider("Shadows hue", 0, 360, 220, lambda x: self._on_split("sh_hue", x)),
            "sh_amt": slider("Shadows amount", 0, 100, 0, lambda x: self._on_split("sh_amt", x)),
            "hi_hue": slider("Highlights hue", 0, 360, 45, lambda x: self._on_split("hi_hue", x)),
            "hi_amt": slider("Highlights amount", 0, 100, 0, lambda x: self._on_split("hi_amt", x)),
        }
        v.addWidget(_section("HSL — saturation by colour"))
        self.hsl_sliders = {}
        for band in ("red", "yellow", "green", "cyan", "blue", "magenta"):
            self.hsl_sliders[band] = slider(band.capitalize(), -100, 100, 0,
                                            lambda x, b=band: self._on_hsl(b, x))
        v.addWidget(_section("Finishing"))
        self.fin_sliders = {
            "vignette": slider("Vignette (− lighten · + darken)", -100, 100, 0,
                               lambda x: self._on_finish("vignette", x)),
            "grain": slider("Film grain", 0, 100, 0, lambda x: self._on_finish("grain", x)),
        }
        btn = QPushButton("Reset colour")
        btn.clicked.connect(self._reset_grade)
        v.addWidget(btn)
        v.addStretch(1)
        return self._scroll(rail)

    def _paste_tab(self) -> QWidget:
        rail, v = self._panel()
        v.addWidget(_section("Place an image"))
        v.addWidget(_hint("Blends another image in seamlessly (Poisson) and colour-matches it. "
                          "A cutout PNG's transparency is used as its shape."))
        self.btn_insert = QPushButton("Choose image…")
        self.btn_insert.clicked.connect(self._insert_image)
        v.addWidget(self.btn_insert)
        self.paste_controls = []
        self.paste_sliders = {}
        for key, lo, hi, val, label in (("cx", 0, 100, 50, "Position X"),
                                        ("cy", 0, 100, 50, "Position Y"),
                                        ("scale", 5, 100, 40, "Size (% of width)")):
            s = _Slider(lo, hi, val)
            s.valueChanged.connect(lambda x, k=key: self._on_paste_slider(k, x))
            row = _slider_row(label, s)
            v.addWidget(row)
            self.paste_sliders[key] = s
            self.paste_controls.append(row)
        self.chk_mixed = QCheckBox("Mixed clone (keep the background's texture)")
        self.chk_mixed.toggled.connect(lambda on: self._on_paste_flag("mixed", on))
        self.chk_match = QCheckBox("Match colour to surroundings")
        self.chk_match.setChecked(True)
        self.chk_match.toggled.connect(lambda on: self._on_paste_flag("match", on))
        v.addWidget(self.chk_mixed)
        v.addWidget(self.chk_match)
        row = QHBoxLayout()
        self.btn_apply_paste = _primary(QPushButton("✓ Apply"))
        self.btn_apply_paste.clicked.connect(self._apply_paste)
        self.btn_cancel_paste = QPushButton("Cancel")
        self.btn_cancel_paste.clicked.connect(self._cancel_paste)
        row.addWidget(self.btn_apply_paste)
        row.addWidget(self.btn_cancel_paste)
        v.addLayout(row)
        self.paste_controls += [self.chk_mixed, self.chk_match,
                                self.btn_apply_paste, self.btn_cancel_paste]
        for w in self.paste_controls:
            w.setEnabled(False)
        v.addStretch(1)
        return self._scroll(rail)

    def _layers_panel(self) -> QWidget:
        w, v = self._panel()
        v.setContentsMargins(10, 8, 10, 10)
        self.layer_list = QListWidget()
        self.layer_list.itemChanged.connect(self._on_layer_check)
        self.layer_list.currentRowChanged.connect(self._on_layer_selected)
        v.addWidget(self.layer_list, 1)
        self.lbl_background = QLabel("Background")
        self.lbl_background.setStyleSheet(
            f"background: {theme.BASE}; border: 1px solid {theme.BORDER}; border-radius: 4px; "
            f"padding: 6px; color: {theme.MUTED};")
        v.addWidget(self.lbl_background)
        row = QHBoxLayout()
        row.addWidget(QLabel("Opacity"))
        self.layer_opacity = _Slider(0, 100, 100)
        self.layer_opacity.valueChanged.connect(self._on_layer_opacity)
        row.addWidget(self.layer_opacity, 1)
        self.lbl_layer_op = QLabel("100%")
        self.lbl_layer_op.setMinimumWidth(36)
        self.layer_opacity.valueChanged.connect(lambda x: self.lbl_layer_op.setText(f"{x}%"))
        row.addWidget(self.lbl_layer_op)
        self.btn_del_layer = QPushButton("🗑")
        self.btn_del_layer.setToolTip("Delete the selected layer")
        self.btn_del_layer.setFixedWidth(34)
        self.btn_del_layer.clicked.connect(self._delete_layer)
        row.addWidget(self.btn_del_layer)
        v.addLayout(row)
        return w

    def _history_panel(self) -> QWidget:
        w, v = self._panel()
        v.setContentsMargins(10, 8, 10, 10)
        self.history_list = QListWidget()
        self.history_list.setToolTip("Click a step to go back to it; later steps stay "
                                     "(greyed) until you make a new edit.")
        self.history_list.itemClicked.connect(self._on_history_clicked)
        v.addWidget(self.history_list, 1)
        v.addWidget(_hint("Steps: layers, crop, rotate. Slider moves on the whole "
                          "image aren't steps; Reset all undoes them."))
        return w

    # --- menus & shortcuts -------------------------------------------------

    def _action(self, menu, text, fn, shortcut=None, doc=True, tip=None) -> QAction:
        act = QAction(text, self)
        if shortcut:
            act.setShortcut(QKeySequence(shortcut))
        if tip:
            act.setToolTip(tip)
        act.triggered.connect(lambda _c=False: fn())
        menu.addAction(act)
        if doc:
            self._doc_widgets.append(act)
        return act

    def _build_menubar(self):
        """File / Select / View are built here; Edit / Image / Layer come straight
        from the command registry, so the UI and the agent stay in lockstep."""
        bar = self.menuBar()
        file_m = bar.addMenu("File")
        self._action(file_m, "Open…", self._open, "Ctrl+O", doc=False)
        self.recent_menu = file_m.addMenu("Open Recent")
        self.recent_menu.aboutToShow.connect(self._fill_recent_menu)
        self._action(file_m, "Open Project…", self._open_project, "Ctrl+Shift+O", doc=False)
        file_m.addSeparator()
        self._action(file_m, "Save Project", self._save_project, "Ctrl+S",
                     tip="Keep every layer editable (.iedit)")
        self._action(file_m, "Export…", self._export, "Ctrl+Shift+S",
                     tip="Format, quality and size — full resolution by default")
        file_m.addSeparator()
        file_m.addAction(self.act_place)
        file_m.addSeparator()
        self._action(file_m, "Quit", self.close, "Ctrl+Q", doc=False)

        self._menu_actions = []                          # [(QAction, CommandSpec)]
        order = ["Edit", "Image", "Layer"]
        groups: dict[str, list] = {}
        for spec in commands.REGISTRY.values():
            if not spec.menu:                            # queries etc. aren't menu items
                continue
            groups.setdefault(spec.menu[0], []).append(spec)
        menus = {}
        for name in order + [g for g in groups if g not in order]:
            specs = groups.get(name)
            if not specs:
                continue
            if name == "Layer":                          # Select sits before Layer
                self._build_select_menu(bar)
            menu = bar.addMenu(name)
            menus[name] = menu
            menu.setToolTipsVisible(True)                # show disabled-reason tips
            for spec in specs:
                act = QAction(spec.label, self)
                if spec.shortcut:
                    act.setShortcut(QKeySequence(spec.shortcut))
                act.triggered.connect(lambda _checked, s=spec: self._run_menu_command(s))
                menu.addAction(act)
                self._menu_actions.append((act, spec))
            menu.aboutToShow.connect(self._sync_menu_enabled)
        if "Edit" in menus:
            menus["Edit"].addSeparator()
            self._action(menus["Edit"], "Command Palette…", self._open_command_palette, "Ctrl+K")
        if "Image" in menus:
            menus["Image"].addSeparator()
            self._action(menus["Image"], "Rotate 90° Left", lambda: self._rotate(False))
            self._action(menus["Image"], "Rotate 90° Right", lambda: self._rotate(True))

        view = bar.addMenu("View")
        self._action(view, "Zoom In", lambda: self.canvas.zoom_by(1.25), "Ctrl+=")
        self._action(view, "Zoom Out", lambda: self.canvas.zoom_by(1 / 1.25), "Ctrl+-")
        self._action(view, "Fit on Screen", self.canvas.fit, "Ctrl+0")
        self._action(view, "Actual Pixels (100%)", self.canvas.actual_pixels, "Ctrl+1")
        view.addSeparator()
        self.act_show_sel = self._action(view, "Show Selection Edges",
                                         lambda: self._toggle_show_sel(self.act_show_sel.isChecked()),
                                         "Ctrl+H")
        self.act_show_sel.setCheckable(True)
        self.act_show_sel.setChecked(True)
        self._sync_menu_enabled()

    def _build_select_menu(self, bar):
        sel = bar.addMenu("Select")
        self._action(sel, "All", self._select_all, "Ctrl+A")
        self._action(sel, "Deselect", self._clear_sel, "Ctrl+D")
        self._action(sel, "Inverse", self._invert_selection, "Ctrl+Shift+I")
        sel.addSeparator()
        self._action(sel, "Subject (AI)", self._select_subject)
        sel.addSeparator()
        self._action(sel, "Erase Selection", self._erase, "Delete")
        self._action(sel, "Remove Person (AI)", self._remove_person)

    def _build_shortcuts(self):
        def sc(key, fn):
            s = QShortcut(QKeySequence(key), self)
            s.activated.connect(fn)
            return s
        sc("Ctrl++", lambda: self.canvas.zoom_by(1.25))   # "+" without Shift too
        sc("Backspace", self._erase)
        sc("[", lambda: self._nudge_size(-1))
        sc("]", lambda: self._nudge_size(+1))
        sc("Return", self._on_enter)
        sc("Enter", self._on_enter)
        sc("Escape", self._on_escape)

    def _sync_menu_enabled(self):
        doc = self.ctl.doc
        for act, spec in self._menu_actions:
            ok = doc is not None and spec.enabled(doc)
            act.setEnabled(ok)
            # when greyed out, say why right on the item ("nothing to undo", …)
            if ok:
                act.setToolTip("")
            else:
                act.setToolTip("no document" if doc is None else spec.disabled_reason(doc))

    def _run_menu_command(self, spec):
        doc = self.ctl.doc
        if doc is None:
            return
        if not spec.params:
            self._commit_command(spec, {})
            return

        # Param command: preview live on the canvas as the values change, then
        # commit on OK or revert on Cancel. Each trial journals one history entry
        # we undo before the next trial, so the preview never piles up undo steps
        # and Cancel leaves the document exactly as it was.
        trial = {"on": False}

        def revert_trial():
            if trial["on"]:
                doc.undo()
                trial["on"] = False

        def preview(params):
            if not spec.journal:                         # can't safely trial a non-journaling cmd
                return
            revert_trial()
            res = commands.run_command(doc, spec.id, params)
            if res["ok"]:
                trial["on"] = True
            self._render_preview()                       # repaint without resetting zoom

        params = _params_dialog(self, spec, on_change=preview)
        revert_trial()                                   # drop the last live trial
        if params is None:                               # cancelled — back to before
            self.refresh_from_engine()
            return
        self._commit_command(spec, params)

    def _commit_command(self, spec, params):
        res = commands.run_command(self.ctl.doc, spec.id, params)
        if res["ok"]:
            self.refresh_from_engine()
        else:
            self.status.setText(f"{spec.label}: {res['error']}")

    # ======================================================================
    # File
    # ======================================================================

    def _open(self):
        start = self.config.last_dir or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open image", start, _OPEN_FILTER)
        if not path:
            return
        if not self.open_path(path):
            QMessageBox.warning(self, "image-editor", "Could not open that image.")

    def _open_dropped(self, path: str):
        if path.lower().endswith(".iedit"):
            self._load_project_path(path)
        elif not self.open_path(path):
            self.status.setText(f"Couldn't open {Path(path).name} — is it an image?")

    def open_path(self, path: str) -> bool:
        """Open a file by path (shared by the Open dialog and the control bridge)."""
        if not path or not self.ctl.open(path):
            return False
        self._reset_controls()
        self._set_enabled(True)
        self._show_full(reset=True)
        self._refresh_layers()
        h, w = self.ctl.doc.base.shape[:2]
        self.setWindowTitle(f"image-editor — {Path(path).name} ({w}×{h})")
        self.lbl_background.setText(f"Background — {Path(path).name}")
        self.status.setText(f"Opened {Path(path).name} · {w}×{h} px · {w * h / 1e6:.1f} MP")
        self.config.add_recent(path)
        self._full_cache = None
        return True

    def _show_full(self, reset: bool):
        img = self._await(self.ctl.render, "Updating the image…")
        if img is None:
            return
        full_w, full_h = self.ctl.doc.output_size()
        self._display(img, reset=reset, full_w=full_w)
        self.lbl_size.setText(f"{full_w} × {full_h} px")
        self._shown_size = (full_w, full_h)

    def refresh_from_engine(self):
        """Repaint after the engine mutated the document (menu action or bridge).
        Keeps the zoom unless the image's size changed (crop / rotate)."""
        self._refresh_layers()
        before = getattr(self, "_shown_size", None) if self.canvas.has_image() else None
        self._show_full(reset=before != self.ctl.doc.output_size())

    def _export(self):
        if self.ctl.doc is None:
            return
        gen = self.canvas.generation()
        cached = self._full_cache[1] if self._full_cache and self._full_cache[0] == gen else None
        self._wait_for_detail()
        dlg = ExportDialog(self, self.ctl, rendered=cached)
        if dlg.full is not None and cached is None:
            self._full_cache = (gen, dlg.full)
        if dlg.exec() and dlg.exported_path:
            if dlg.full is not None:
                self._full_cache = (gen, dlg.full)
            p = Path(dlg.exported_path)
            size = p.stat().st_size if p.exists() else 0
            self.status.setText(f"Exported {p.name} ({size / 1e6:.1f} MB).")

    # --- recent files ------------------------------------------------------

    def _fill_recent_menu(self):
        m = self.recent_menu
        m.clear()
        recent = [r for r in self.config.recent if r]
        if not recent:
            a = m.addAction("No recent files")
            a.setEnabled(False)
            return
        for i, path in enumerate(recent):
            pth = Path(path)
            a = m.addAction(f"{pth.name}   —   {pth.parent}")
            a.setEnabled(pth.exists())
            if i < 9:
                a.setShortcut(QKeySequence(f"Ctrl+Alt+{i + 1}"))
            a.triggered.connect(lambda _c=False, p=path: self._open_recent(p))
        m.addSeparator()
        m.addAction("Clear Recent", self._clear_recent)

    def _open_recent(self, path: str):
        ok = (self._load_project_path(path) if path.lower().endswith(".iedit")
              else self.open_path(path))
        if not ok:
            self.config.recent = [r for r in self.config.recent if r != path]
            self.status.setText(f"Couldn't open {Path(path).name} — removed from Open Recent.")

    def _clear_recent(self):
        self.config.recent = []

    _PROJ_FILTER = "image-editor project (*.iedit)"

    def _save_project(self):
        if self.ctl.doc is None:
            return
        start = str(self.ctl.path.with_suffix(".iedit")) if self.ctl.path else ""
        path, _ = QFileDialog.getSaveFileName(self, "Save Project", start, self._PROJ_FILTER)
        if not path:
            return
        if Path(path).suffix == "":
            path += ".iedit"
        if self.ctl.save_project(path):
            self.status.setText(f"Project saved: {Path(path).name} (reopen to keep editing).")
        else:
            QMessageBox.warning(self, "image-editor", "Could not save project.")

    def _open_project(self):
        start = self.config.last_dir or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Open Project", start, self._PROJ_FILTER)
        if path:
            self._load_project_path(path)

    def _load_project_path(self, path: str) -> bool:
        if not self.ctl.load_project(path):
            QMessageBox.warning(self, "image-editor",
                                "Could not open the project (is the source image still there?).")
            return False
        self._set_enabled(True)
        self._sync_controls_from_ctl()
        self._show_full(reset=True)
        self._refresh_layers()
        self.setWindowTitle(f"image-editor — {Path(path).name}")
        self.lbl_background.setText(f"Background — {self.ctl.path.name if self.ctl.path else ''}")
        self.status.setText("Project loaded.")
        self.config.add_recent(path)
        self._full_cache = None
        return True

    def _sync_controls_from_ctl(self):
        """Push loaded controller state (adjust/film/curves/mode) into the widgets."""
        for k, s in self.sliders.items():
            v = self.ctl.adjust.get(k, 0.0)
            ui = int(v / 3.0 * 100) if k == "exposure" else int(v)
            s.set_quiet(ui)
        self.film_box.blockSignals(True)
        self.film_box.setCurrentText(self.ctl.film or "original")
        self.film_box.blockSignals(False)
        self.curve_editor.blockSignals(True)
        self.curve_editor.set_all(self.ctl.curves or {})
        self.curve_editor.blockSignals(False)
        self._sync_grade_controls()
        self._set_mode("global")

    # ======================================================================
    # Edit / geometry
    # ======================================================================

    def _apply_crop(self):
        rect = self.canvas.get_crop_rect()
        if rect and rect[2] > 0.01 and rect[3] > 0.01:
            self.ctl.apply_crop(rect)
            self.canvas.cancel_crop()
            self._show_full(reset=True)
            self.status.setText("Cropped. Ctrl+Z to undo, or 'Undo all cropping'.")
        else:
            self.status.setText("Drag on the image to set the crop first.")

    def _cancel_crop(self):
        self.canvas.cancel_crop()

    def _reset_crop(self):
        if self.ctl.doc is None:
            return
        self.ctl.clear_crop()
        self._show_full(reset=True)

    def _rotate(self, cw):
        if self.ctl.doc is None:
            return
        self.ctl.rotate(cw)
        self._show_full(reset=True)

    def _on_enter(self):
        if self.canvas.tool() == "crop":
            self._apply_crop()
        elif self.canvas.tool() == "warp":
            self._apply_warp()

    def _on_escape(self):
        if self.canvas.tool() == "crop":
            self._cancel_crop()
        elif self.canvas.tool() == "warp":
            self._reset_warp()

    # ======================================================================
    # Tools
    # ======================================================================

    def _set_tool(self, tool):
        act = self._tool_actions.get(tool)
        if act is not None and not act.isChecked():
            act.setChecked(True)
        self.canvas.set_tool(tool)
        page = {"hand": "nav", "zoom": "nav", "rect": "select", "ellipse": "select",
                "lasso": "select", "brush": "select", "crop": "crop", "heal": "heal",
                "warp": "warp"}[tool]
        self.opt_stack.setCurrentWidget(self._opt_pages[page])
        self.lbl_opt_tool.setText(_TOOL_NAMES[tool])
        self.lbl_tool.setText(_TOOL_NAMES[tool])
        if page == "nav":
            self.lbl_nav_hint.setText(_TOOL_TIPS[tool])
        if page == "select":
            self.sel_size_box.setVisible(tool == "brush")
            self.sel_mode_btns["new"].setEnabled(tool != "brush")
            if tool == "brush" and self._sel_mode == "new":
                self._set_sel_mode("add")
        self._sync_brush_ring()
        if self.ctl.doc is not None:
            self.status.setText(_TOOL_TIPS[tool])

    def _sync_brush_ring(self):
        tool = self.canvas.tool()
        if tool == "brush":
            self.canvas.brush_frac = self.ctl.brush_radius
        elif tool == "heal":
            self.canvas.brush_frac = self._heal_frac
        elif tool == "warp":
            self.canvas.brush_frac = self.ctl.warp_radius
        self.canvas.update()

    def _on_brush_size(self, x):
        self.ctl.brush_radius = x / 100.0
        self._sync_brush_ring()

    def _on_heal_size(self, x):
        self._heal_frac = x / 100.0
        self._sync_brush_ring()

    def _nudge_size(self, step):
        slider = {"brush": self.brush_slider, "heal": self.heal_slider,
                  "warp": self.warp_size}.get(self.canvas.tool())
        if slider is not None:
            slider.setValue(slider.value() + step * (2 if slider is self.warp_size else 1))
            self._sync_brush_ring()

    def _set_sel_mode(self, mode):
        self._sel_mode = mode
        btn = self.sel_mode_btns.get(mode)
        if btn is not None and not btn.isChecked():
            btn.setChecked(True)

    def _on_zoom_changed(self, pct):
        self.lbl_zoom.setText(f"{pct:.0f}%" if pct >= 10 else f"{pct:.1f}%")

    # --- adjustments -------------------------------------------------------

    def _on_slider(self, key, val):
        value = (val / 100.0) * 3.0 if key == "exposure" else float(val)
        if self.ctl.mode == "selection":
            self.ctl.set_local(key, value)
        else:
            self.ctl.set_adjust(key, value)
        self._preview_timer.start()

    def _reset_sliders(self):
        for s in self.sliders.values():
            s.setValue(0)

    def _on_film(self, name):
        self.ctl.set_film(name)
        self._preview_timer.start()

    def _on_curves(self):
        pts = self.curve_editor.get_all()
        if self.ctl.mode == "selection":
            self.ctl.set_local_curves(**pts)
        else:
            self.ctl.set_curves(**pts)
        self._preview_timer.start()

    def _reset_curves(self):
        self.curve_editor.reset()   # emits changed → routed by mode

    def _on_split(self, key, val):
        self.ctl.set_split_tone(key, float(val))
        self._preview_timer.start()

    def _on_hsl(self, band, val):
        self.ctl.set_hsl(band, float(val))
        self._preview_timer.start()

    def _on_finish(self, key, val):
        self.ctl.set_finish(key, float(val))
        self._preview_timer.start()

    def _reset_grade(self):
        self.ctl.reset_grade()
        self._sync_grade_controls()
        self._render_preview()

    def _sync_grade_controls(self):
        g = self.ctl.grade
        for k, s in self.split_sliders.items():
            s.set_quiet(int(g["split_tone"][k]))
        for b, s in self.hsl_sliders.items():
            s.set_quiet(int(g["hsl"][b]))
        for k, s in self.fin_sliders.items():
            s.set_quiet(int(g[k]))

    def _set_mode(self, mode):
        btn = self.mode_btns[mode]
        if not btn.isChecked():
            btn.setChecked(True)
        self.ctl.set_mode(mode)
        # the sliders now edit the other target; show its (fresh) values
        for key, sl in self.sliders.items():
            v = self.ctl.adjust.get(key, 0.0) if mode == "global" else 0.0
            sl.set_quiet(int(v / 3.0 * 100) if key == "exposure" else int(v))
        self.ctl.reset_local()
        self.curve_editor.blockSignals(True)
        self.curve_editor.set_all(self.ctl.local_curves if mode == "selection" else self.ctl.curves)
        self.curve_editor.blockSignals(False)
        self.curve_target_lbl.setText("Editing: " + ("the selection" if mode == "selection"
                                                     else "the whole image"))
        self.sel_box.setVisible(mode == "selection")
        self.btn_apply_curve.setVisible(mode == "selection")
        self._update_mode_hint()
        if mode == "selection" and not self._has_selection():
            self._set_tool("brush")
        self._show_mask()
        self._preview_timer.start()

    def _update_mode_hint(self):
        if self.ctl.mode != "selection":
            self.lbl_mode_hint.setText("Sliders change the whole photo.")
        elif self._has_selection():
            self.lbl_mode_hint.setText("Sliders change only the selection. "
                                       "Apply keeps it as a layer.")
        else:
            self.lbl_mode_hint.setText("Make a selection first: M (rectangle), "
                                       "L (lasso) or B (brush).")

    def _on_feather(self, val):
        self.ctl.set_feather(val / 100.0 * 0.15)
        self._show_mask()
        self._preview_timer.start()

    def _on_edge_aware(self, on):
        self.ctl.set_edge_aware(on)
        self._show_mask()
        self._preview_timer.start()

    def _commit_local(self):
        if self.ctl.commit_local():
            for s in self.sliders.values():
                s.set_quiet(0)
            self.curve_editor.blockSignals(True)
            self.curve_editor.set_all({})          # local curves were baked in
            self.curve_editor.blockSignals(False)
            self._show_mask(filled=False)
            self._refresh_layers()
            self.status.setText("Applied as a layer. Ctrl+Z, then re-tune the same "
                                "selection — no need to redraw it.")
            self._render_preview()
        else:
            self.status.setText("Make a selection and move a slider first.")

    # ======================================================================
    # Selections
    # ======================================================================

    def _selection_changed(self, filled=False):
        self._show_mask(filled=filled)
        self._update_mode_hint()
        if self.ctl.mode == "selection":
            self._preview_timer.start()

    def _shape_drawn(self, kind, geom, mods_mode):
        if self.ctl.doc is None:
            return
        mode = mods_mode or self._sel_mode
        if kind == "click":
            if mode == "new":
                self._clear_sel()
            return
        if not self.ctl.select_shape(kind, geom, mode) and mode in ("subtract", "intersect"):
            self.status.setText("Nothing to subtract from — draw a selection first.")
        self._selection_changed()

    def _brush_started(self, x, y, op):
        tool = self.canvas.tool()
        if tool == "heal":
            self.ctl.clear_selection()
            self.ctl.brush_radius, self._saved_radius = self._heal_frac, self.ctl.brush_radius
            self.ctl.brush_start(x, y)
        else:
            if self._sel_mode == "subtract":
                op = "subtract"
            self.ctl.brush_start(x, y, op=op)
        self._show_mask(filled=True)

    def _brush_moved(self, x, y):
        self.ctl.brush_point(x, y)
        self._show_mask(filled=True)

    def _brush_ended(self):
        self.ctl.brush_end()
        if self.canvas.tool() == "heal":
            self.ctl.brush_radius = getattr(self, "_saved_radius", self.ctl.brush_radius)
            self._erase()
            return
        self._selection_changed(filled=False)

    def _show_mask(self, filled: bool = False):
        if not self._show_selection or self.ctl.doc is None:
            self.canvas.set_overlay(None)
            return
        self.canvas.set_overlay(self.ctl.current_mask_array(), filled=filled)

    def _toggle_show_sel(self, on):
        self._show_selection = on
        self._show_mask()   # selection is kept; only its display changes

    def _has_selection(self) -> bool:
        return self.ctl.has_selection()

    def _select_all(self):
        if self.ctl.select_all():
            self._selection_changed()

    def _invert_selection(self):
        if self.ctl.invert_selection():
            self._selection_changed()
        else:
            self.status.setText("Nothing selected to invert.")

    def _clear_sel(self):
        self.ctl.clear_selection()
        self.canvas.set_overlay(None)
        self._update_mode_hint()
        if self.ctl.mode == "selection":
            self._preview_timer.start()

    def _erase(self):
        if self.ctl.doc is None:
            return
        if not self.ctl.erase_selection():
            self.status.setText("Select an area first (M, L or B), or paint it with Heal (J).")
            return
        self.canvas.set_overlay(None)
        self._refresh_layers()
        ai = self.ctl.lama_available()
        label = "Filling in the background with AI…" if ai else "Filling in the background…"
        self.status.setText(label)

        def done(_res):
            self._ai_warm = self._ai_warm or ai
            self.status.setText("Erased. Ctrl+Z to undo.")
        self._run_job(lambda: (True, self.ctl.render()), done, self._first_time(label, ai))

    def _remove_person(self):
        if not self._has_selection():
            self.status.setText("Brush roughly over the person first (B), then Remove person.")
            return
        if not self.ctl.segmentation_available():
            self.status.setText("SAM model unavailable — erasing the selected area instead.")
            self._erase()
            return
        self.canvas.set_overlay(None)
        self.status.setText("Finding the person (SAM) and filling the background (LaMa)… "
                            "the first run also loads the model, so give it a moment.")

        def work():
            ok = self.ctl.remove_person_in_selection()   # SAM refine + add heal layer
            return (ok, self.ctl.render())               # LaMa runs here, off-thread

        def done(res):
            self._refresh_layers()
            self.status.setText("Person removed. Ctrl+Z to undo." if res[0]
                                else "Couldn't find a person — try a bigger, rougher selection.")
        self._run_job(work, done, self._first_time("Finding the person and filling in the background…", True))
        self._ai_warm = True

    def _first_time(self, label: str, ai: bool) -> str:
        """The first AI step of a session also loads the model, so it takes longer."""
        if ai and not self._ai_warm:
            return label + "\nFirst time this session, so it also loads the AI model."
        return label

    def _select_subject(self):
        if not self._has_selection():
            self.status.setText("Roughly select the subject first (brush, rectangle or lasso).")
            return
        if not self.ctl.segmentation_available():
            self.status.setText("SAM model unavailable (see requirements.txt Phase 6).")
            return
        self.status.setText("Finding the subject (SAM)…")

        def work():
            ok = self.ctl.refine_to_subject()
            return (ok, self.ctl.render())

        def done(res):
            self._selection_changed()
            self.status.setText("Subject selected — now erase it, or adjust it (Apply to: Selection)."
                                if res[0] else "No subject found — try a bigger selection.")
        self._run_job(work, done, "Finding the subject…")

    # ======================================================================
    # Place (paste)
    # ======================================================================

    def _insert_image(self):
        if self.ctl.doc is None:
            return
        start = self.config.last_dir or str(Path.home())
        path, _ = QFileDialog.getOpenFileName(self, "Place image", start, _OPEN_FILTER)
        if not path:
            return
        if not self.ctl.insert_image(path):
            QMessageBox.warning(self, "image-editor", "Could not load that image.")
            return
        self.tabs.setCurrentIndex(3)
        for w in self.paste_controls:
            w.setEnabled(True)
        for k, dv in (("cx", 50), ("cy", 50), ("scale", 40)):
            self.paste_sliders[k].blockSignals(True)
            self.paste_sliders[k].setValue(dv)
            self.paste_sliders[k].blockSignals(False)
        self.status.setText("Position and size the placed image, then Apply.")
        self._render_preview()

    def _on_paste_slider(self, key, x):
        self.ctl.set_paste_param(key, x / 100.0)
        self._preview_timer.start()

    def _on_paste_flag(self, key, on):
        self.ctl.set_paste_param(key, bool(on))
        self._preview_timer.start()

    def _apply_paste(self):
        if self.ctl.commit_paste():
            for w in self.paste_controls:
                w.setEnabled(False)
            self._refresh_layers()
            self.status.setText("Placed and blended. Ctrl+Z to undo.")
            self._render_preview()

    def _cancel_paste(self):
        self.ctl.cancel_paste()
        for w in self.paste_controls:
            w.setEnabled(False)
        self._render_preview()

    # ======================================================================
    # Reshape / liquify
    # ======================================================================

    def _warp_dragged(self, x0, y0, x1, y1):
        self.ctl.warp_stroke(x0, y0, x1, y1)
        self._preview_timer.start()

    def _apply_warp(self):
        if self.ctl.commit_warp():
            self._refresh_layers()
            self.status.setText("Reshape applied. Ctrl+Z to undo.")
            self._render_preview()
        else:
            self.status.setText("Drag on the image with the Reshape tool first.")

    def _reset_warp(self):
        self.ctl.cancel_warp()
        self._render_preview()

    # ======================================================================
    # Background jobs (heavy ML ops)
    # ======================================================================

    def _run_job(self, work_fn, on_done, label: str = "Working…"):
        """Run a heavy (Qt-free) job; work_fn returns (ok, image)."""
        try:
            result = self._await(work_fn, label, delay_ms=0)
        except Exception as e:                  # keep the app alive, say what happened
            self.status.setText(f"That didn't work: {e}")
            result = None
        if isinstance(result, tuple) and result[1] is not None:
            self._display(result[1])
        on_done(result if isinstance(result, tuple) else (False, None))

    def _await(self, fn, label: str = "Working…", delay_ms: int = 250):
        """Run `fn` on a worker thread and return its result, while the window
        keeps repainting — so the desktop never flags it as "not responding".

        If it takes longer than `delay_ms`, a spinner with `label` covers the
        canvas and the cursor turns busy. Clicks and keys are held back until it
        finishes (then delivered), so nothing can change the photo mid-render.
        Exceptions from `fn` are re-raised here.
        """
        if self._busy:                          # already inside a slow step
            return fn()
        if self._detail_worker is not None and self._detail_worker.isRunning():
            # never run two full renders at once — let the zoom render finish first
            self._busy = True
            self._wait_thread(self._detail_worker, "Finishing the full-resolution view…", 0)
            self._busy = False
        self._busy = True
        try:
            task = _Task(fn)
            self._worker = task
            self._wait_thread(task, label, delay_ms)
            if task.error is not None:
                raise task.error
            return task.result
        finally:
            self._busy = False

    def _wait_thread(self, thread: QThread, label: str, delay_ms: int):
        loop = QEventLoop()
        thread.finished.connect(loop.quit)
        show = QTimer()
        show.setSingleShot(True)
        show.timeout.connect(lambda: self._set_busy(True, label))
        if delay_ms <= 0:
            self._set_busy(True, label)
        else:
            show.start(delay_ms)
        if not thread.isRunning() and not thread.isFinished():
            thread.start()
        if not thread.isFinished():
            loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        thread.wait()
        show.stop()
        self._set_busy(False)

    def _set_busy(self, busy: bool, label: str = ""):
        if busy:
            if not self._busy_overlay.isVisible():
                QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
            self._busy_overlay.start(label)
        elif self._busy_overlay.isVisible():
            self._busy_overlay.stop()
            QApplication.restoreOverrideCursor()

    # ======================================================================
    # Layers
    # ======================================================================

    _KIND_LABEL = {"adjust_set": "Adjustment", "adjust": "Adjustment", "heal": "Erase",
                   "paste": "Placed image", "warp": "Reshape", "geometry": "Geometry"}

    def _row_to_index(self, row: int) -> int:
        """The list shows the top layer first, like Photoshop."""
        return len(self.ctl.layers()) - 1 - row

    def _refresh_layers(self):
        if not hasattr(self, "layer_list"):
            return
        self.layer_list.blockSignals(True)
        self.layer_list.clear()
        layers = self.ctl.layers() if self.ctl.doc is not None else []
        for layer in reversed(layers):
            label = layer.name or self._KIND_LABEL.get(layer.kind, layer.kind)
            extra = []
            if layer.mask is not None and not layer.mask.is_empty():
                extra.append("masked")
            if layer.opacity < 0.999:
                extra.append(f"{layer.opacity * 100:.0f}%")
            it = QListWidgetItem(label + (f"   · {' · '.join(extra)}" if extra else ""))
            it.setFlags(it.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            it.setCheckState(Qt.CheckState.Checked if layer.visible else Qt.CheckState.Unchecked)
            it.setToolTip("Tick to show / hide this layer")
            self.layer_list.addItem(it)
        self.layer_list.blockSignals(False)
        has = bool(layers)
        self.layer_opacity.setEnabled(has)
        self.btn_del_layer.setEnabled(has)
        self._refresh_history()
        self._sync_menu_enabled()

    def _refresh_history(self):
        if not hasattr(self, "history_list"):
            return
        self.history_list.blockSignals(True)
        self.history_list.clear()
        if self.ctl.doc is not None:
            done, undone = self.ctl.doc.history()
            name = self.ctl.path.name if self.ctl.path else "image"
            for i, label in enumerate([f"Open — {name}"] + done + undone):
                it = QListWidgetItem(label)
                if i > len(done):
                    it.setForeground(self.palette().color(self.palette().ColorRole.PlaceholderText))
                    f = it.font(); f.setItalic(True); it.setFont(f)
                self.history_list.addItem(it)
            self.history_list.setCurrentRow(len(done))
        self.history_list.blockSignals(False)

    def _on_history_clicked(self, item):
        if self.ctl.doc is None:
            return
        n = self.history_list.row(item)
        if self.ctl.doc.go_to_history(n):
            self.refresh_from_engine()

    def _on_layer_check(self, item):
        i = self._row_to_index(self.layer_list.row(item))
        self.ctl.set_layer_visible(i, item.checkState() == Qt.CheckState.Checked)
        self._render_preview()

    def _on_layer_selected(self, row):
        layers = self.ctl.layers()
        i = self._row_to_index(row)
        if row >= 0 and 0 <= i < len(layers):
            self.layer_opacity.blockSignals(True)
            self.layer_opacity.setValue(int(layers[i].opacity * 100))
            self.layer_opacity.blockSignals(False)
            self.lbl_layer_op.setText(f"{int(layers[i].opacity * 100)}%")

    def _on_layer_opacity(self, val):
        row = self.layer_list.currentRow()
        if row < 0 and self.layer_list.count():
            row = 0                                     # default to the top layer
            self.layer_list.setCurrentRow(0)
        if row >= 0:
            self.ctl.set_layer_opacity(self._row_to_index(row), val / 100.0)
            self._render_preview()

    def _delete_layer(self):
        row = self.layer_list.currentRow()
        if row < 0 and self.layer_list.count():
            row = 0
        if row >= 0:
            self.ctl.remove_layer_at(self._row_to_index(row))
            self._refresh_layers()
            self._render_preview()

    # ======================================================================
    # Preview / state
    # ======================================================================

    def _render_preview(self):
        if self.ctl.doc is None:
            return
        if self._busy:                          # mid slow step: try again right after
            self._preview_timer.start()
            return
        img = self._await(self.ctl.render, "Updating the image…")
        if img is not None:
            self._display(img)

    def _display(self, img, reset: bool = False, full_w: int | None = None):
        """Show a new preview image: canvas + histogram."""
        self.canvas.set_array(img, reset=reset, full_w=full_w)
        self.histogram.set_image(img)

    # --- sharp close-up zoom: render full resolution in the background ------

    def _render_detail(self):
        if self.ctl.doc is None or not self.canvas.needs_detail():
            return
        if self._busy or (self._detail_worker is not None and self._detail_worker.isRunning()):
            self._detail_again = True          # try again when the current job ends
            return
        gen = self.canvas.generation()
        if self._full_cache and self._full_cache[0] == gen:
            self.canvas.set_detail(self._full_cache[1], gen)
            return
        self.status.setText("Rendering full resolution for this zoom…")
        if self._detail_worker is not None:
            self._detail_worker.wait()          # fully exited before we drop it
        self._detail_worker = _RenderWorker(lambda: self.ctl.render(full=True))

        def done(img, g=gen):
            if img is not None and self.canvas.set_detail(img, g):
                self._full_cache = (g, img)
                self.status.setText("Showing full resolution.")
            if self._detail_again:
                self._detail_again = False
                self._detail_timer.start()
        self._detail_worker.done.connect(done)
        self._detail_worker.start()

    def _wait_for_detail(self):
        if self._detail_worker is not None and self._detail_worker.isRunning():
            self._await(lambda: self._detail_worker.wait(), "Finishing the full-resolution view…")

    def _reset_controls(self):
        for s in self.sliders.values():
            s.set_quiet(0)
        self.film_box.blockSignals(True)
        self.film_box.setCurrentText("original")
        self.film_box.blockSignals(False)
        self.curve_editor.blockSignals(True)
        self.curve_editor.reset()
        self.curve_editor.blockSignals(False)
        self.ctl.reset_adjust()
        self.ctl.reset_local()
        self.ctl.set_curves()
        self.ctl.reset_grade()
        self._sync_grade_controls()
        self.canvas.set_overlay(None)
        self._set_mode("global")

    def _set_enabled(self, on):
        for w in self._doc_widgets:
            w.setEnabled(on)
        if not on:
            self.lbl_size.setText("")
            self.lbl_zoom.setText("")
        self._refresh_layers()


def _params_dialog(parent, spec, on_change=None) -> dict | None:
    """Build a dialog from a command's `params` schema; return the values or None.

    The widget for each field is chosen from its declared type, so the same
    agent-readable schema that documents the command for Claude also lays out the
    human form. No per-command dialog code.

    If `on_change` is given, it is called with the current values whenever any
    field changes (and once up front), so the host can preview the command live
    on the canvas before the user commits.
    """
    dlg = QDialog(parent)
    dlg.setWindowTitle(spec.label)
    form = QFormLayout(dlg)
    getters = {}
    signals = []                                         # (widget-signal) to wire for preview
    for name, meta in spec.params.items():
        meta = meta or {}
        kind = meta.get("type", "float")
        if kind == "enum":
            w = QComboBox()
            w.addItems([str(v) for v in meta.get("values", [])])
            if meta.get("default") is not None:
                w.setCurrentText(str(meta["default"]))
            getters[name] = w.currentText
            signals.append(w.currentTextChanged)
        elif kind == "bool":
            w = QCheckBox()
            w.setChecked(bool(meta.get("default", False)))
            getters[name] = w.isChecked
            signals.append(w.toggled)
        elif kind == "int":
            w = QSpinBox()
            w.setRange(-100000, 100000)
            w.setValue(int(meta.get("default", 0)))
            getters[name] = w.value
            signals.append(w.valueChanged)
        elif kind == "float":
            w = QDoubleSpinBox()
            lo, hi = (meta.get("range") or [-1000, 1000])[:2]
            w.setRange(float(lo), float(hi))
            w.setDecimals(2)
            w.setValue(float(meta.get("default", 0.0)))
            getters[name] = w.value
            signals.append(w.valueChanged)
        else:
            w = QLineEdit(str(meta.get("default", "")))
            getters[name] = w.text
            signals.append(w.textChanged)
        doc = meta.get("doc", "")
        form.addRow(f"{name}:", w)
        if doc:
            w.setToolTip(doc)

    if on_change is not None:
        def _emit(*_):
            on_change({name: get() for name, get in getters.items()})
        for sig in signals:
            sig.connect(_emit)
        _emit()                                          # preview the initial values

    buttons = QDialogButtonBox(
        QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    form.addRow(buttons)
    if dlg.exec() != QDialog.DialogCode.Accepted:
        return None
    return {name: get() for name, get in getters.items()}


def _process_events():
    from PyQt6.QtWidgets import QApplication
    QApplication.processEvents()
