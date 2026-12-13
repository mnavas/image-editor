"""image-editor — entry point."""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from config import Config
from widgets import theme
from widgets.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    # Lets GNOME match the window to its launcher (see install-desktop.sh)
    app.setDesktopFileName("io.github.mnavas.ImageEditor")
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "assets" / "io.github.mnavas.ImageEditor.svg")))
    theme.apply(app)
    config = Config.load()
    win = MainWindow(config)
    win.show()
    if len(sys.argv) > 1:                      # `image-editor photo.jpg`
        win.open_path(sys.argv[1])

    exit_code = app.exec()
    config.save()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
