"""Dark workspace theme — Photoshop-style charcoal UI with a single accent.

Call `apply(app)` once, before any window is built. Everything else picks the
colours up from the palette and the stylesheet below.
"""
from __future__ import annotations

from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

# Surfaces, darkest to lightest
CANVAS = "#1b1b1b"      # behind the image
BASE = "#232323"        # tool bar, status bar
PANEL = "#2b2b2b"       # panels, options bar
RAISED = "#363636"      # buttons, inputs
HOVER = "#424242"
BORDER = "#3d3d3d"
TEXT = "#e3e3e3"
MUTED = "#9a9a9a"
ACCENT = "#3b8eea"      # selection, active tool, primary actions
ACCENT_DARK = "#2a6fbd"

STYLE = f"""
QMainWindow, QWidget {{ background: {PANEL}; color: {TEXT}; font-size: 12px; }}
QMainWindow::separator {{ background: {BASE}; width: 3px; height: 3px; }}
QLabel {{ background: transparent; }}
QToolTip {{ background: {RAISED}; color: {TEXT}; border: 1px solid {BORDER}; padding: 4px; }}

QMenuBar {{ background: {BASE}; border-bottom: 1px solid #191919; }}
QMenuBar::item {{ padding: 4px 10px; background: transparent; }}
QMenuBar::item:selected {{ background: {HOVER}; border-radius: 3px; }}
QMenu {{ background: {PANEL}; border: 1px solid {BORDER}; padding: 4px; }}
QMenu::item {{ padding: 5px 28px 5px 22px; border-radius: 3px; }}
QMenu::item:selected {{ background: {ACCENT}; color: white; }}
QMenu::item:disabled {{ color: #6b6b6b; }}
QMenu::separator {{ height: 1px; background: {BORDER}; margin: 4px 6px; }}

QToolBar {{ background: {BASE}; border: none; spacing: 2px; padding: 3px; }}
QToolBar#tools {{ border-right: 1px solid #191919; padding: 6px 3px; }}
QToolBar#options {{ background: {PANEL}; border-bottom: 1px solid #191919; padding: 4px 8px; }}
QToolButton {{ background: transparent; border: 1px solid transparent; border-radius: 4px;
               padding: 4px; color: {TEXT}; }}
QToolButton:hover {{ background: {HOVER}; }}
QToolButton:checked {{ background: {ACCENT}; border-color: {ACCENT_DARK}; }}
QToolButton:disabled {{ color: #5c5c5c; }}

QPushButton {{ background: {RAISED}; border: 1px solid {BORDER}; border-radius: 4px;
               padding: 5px 10px; color: {TEXT}; }}
QPushButton:hover {{ background: {HOVER}; }}
QPushButton:pressed {{ background: #2f2f2f; }}
QPushButton:checked {{ background: {ACCENT}; border-color: {ACCENT_DARK}; color: white; }}
QPushButton:disabled {{ color: #666; background: #2f2f2f; border-color: #353535; }}
QPushButton[primary="true"] {{ background: {ACCENT}; border-color: {ACCENT_DARK}; color: white;
                               font-weight: 600; }}
QPushButton[primary="true"]:hover {{ background: #4b9bf0; }}
QPushButton[primary="true"]:disabled {{ background: #2f4660; color: #8aa3bf; }}
QPushButton[seg="true"] {{ border-radius: 0; padding: 4px 9px; }}

QComboBox, QSpinBox, QDoubleSpinBox, QLineEdit {{ background: {RAISED}; border: 1px solid {BORDER};
               border-radius: 4px; padding: 3px 6px; color: {TEXT}; }}
QComboBox::drop-down {{ border: none; width: 18px; }}
QComboBox QAbstractItemView {{ background: {PANEL}; border: 1px solid {BORDER};
               selection-background-color: {ACCENT}; }}
QCheckBox {{ background: transparent; spacing: 6px; }}

QSlider {{ background: transparent; }}
QSlider::groove:horizontal {{ height: 3px; background: #4a4a4a; border-radius: 1px; }}
QSlider::sub-page:horizontal {{ background: #4a4a4a; border-radius: 1px; }}
QSlider::handle:horizontal {{ background: #d8d8d8; width: 11px; height: 11px; margin: -4px 0;
               border-radius: 6px; }}
QSlider::handle:horizontal:hover {{ background: white; }}
QSlider::handle:horizontal:disabled {{ background: #5a5a5a; }}

QTabWidget::pane {{ border: none; border-top: 1px solid {BORDER}; }}
QTabBar {{ background: {BASE}; }}
QTabBar::tab {{ background: {BASE}; color: {MUTED}; padding: 6px 12px; border: none;
               border-bottom: 2px solid transparent; }}
QTabBar::tab:selected {{ color: {TEXT}; background: {PANEL}; border-bottom: 2px solid {ACCENT}; }}
QTabBar::tab:hover {{ color: {TEXT}; }}

QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: #4a4a4a; border-radius: 4px; min-height: 30px; margin: 2px; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 0; }}
QScrollBar::handle:horizontal {{ background: #4a4a4a; border-radius: 4px; min-width: 30px; margin: 2px; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}

QListWidget {{ background: {BASE}; border: 1px solid {BORDER}; border-radius: 4px; outline: none; }}
QListWidget::item {{ padding: 6px 4px; border-bottom: 1px solid #2c2c2c; }}
QListWidget::item:selected {{ background: #34485f; color: white; }}

QStatusBar {{ background: {BASE}; color: {MUTED}; border-top: 1px solid #191919; }}
QStatusBar QLabel {{ color: {MUTED}; padding: 0 8px; }}
QSplitter::handle {{ background: #191919; }}
QDialog {{ background: {PANEL}; }}
"""


def apply(app: QApplication) -> None:
    app.setStyle("Fusion")
    pal = QPalette()
    for role, col in (
        (QPalette.ColorRole.Window, PANEL), (QPalette.ColorRole.WindowText, TEXT),
        (QPalette.ColorRole.Base, BASE), (QPalette.ColorRole.AlternateBase, PANEL),
        (QPalette.ColorRole.Text, TEXT), (QPalette.ColorRole.Button, RAISED),
        (QPalette.ColorRole.ButtonText, TEXT), (QPalette.ColorRole.Highlight, ACCENT),
        (QPalette.ColorRole.HighlightedText, "#ffffff"), (QPalette.ColorRole.ToolTipBase, RAISED),
        (QPalette.ColorRole.ToolTipText, TEXT), (QPalette.ColorRole.PlaceholderText, MUTED),
    ):
        pal.setColor(role, QColor(col))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text, QColor("#6b6b6b"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor("#6b6b6b"))
    pal.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.WindowText, QColor("#6b6b6b"))
    app.setPalette(pal)
    app.setStyleSheet(STYLE)
