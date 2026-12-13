"""image-editor — entry point."""
from __future__ import annotations

import sys
from pathlib import Path

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from config import Config
from widgets.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    # Lets GNOME match the window to its launcher (see install-desktop.sh)
    app.setDesktopFileName("io.github.mnavas.ImageEditor")
    app.setWindowIcon(QIcon(str(Path(__file__).resolve().parent / "assets" / "io.github.mnavas.ImageEditor.svg")))
    config = Config.load()
    win = MainWindow(config)
    win.show()

    exit_code = app.exec()
    config.save()
    sys.exit(exit_code)


if __name__ == "__main__":
    main()
