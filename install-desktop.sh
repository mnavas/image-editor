#!/usr/bin/env bash
# install-desktop.sh — add Image Editor to the GNOME app grid (your user only).
#   ./install-desktop.sh            install / update (sets up .venv if needed)
#   ./install-desktop.sh --remove   remove it again
set -euo pipefail
HERE="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"
ID=io.github.mnavas.ImageEditor
APPS="$HOME/.local/share/applications"
ICONS="$HOME/.local/share/icons/hicolor/scalable/apps"

if [ "${1:-}" = "--remove" ]; then
    rm -f "$APPS/$ID.desktop" "$ICONS/$ID.svg"
    update-desktop-database -q "$APPS" 2>/dev/null || true
    echo "Removed."
    exit 0
fi

if ! "$HERE/.venv/bin/python" -c "import PyQt6.QtWidgets, cv2, numpy" >/dev/null 2>&1; then
    echo "Setting up the Python environment first…"
    "$HERE/setup-venv.sh"
fi

mkdir -p "$APPS" "$ICONS"
cp "$HERE/assets/$ID.svg" "$ICONS/$ID.svg"
cat > "$APPS/$ID.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Image Editor
GenericName=Photo editor
Comment=Full-resolution, non-destructive photo editing with AI erase and select
Exec="$HERE/launch.sh"
Path=$HERE
Icon=$ID
Terminal=false
Categories=Graphics;2DGraphics;Photography;RasterGraphics;
Keywords=photo;image;edit;erase;inpaint;curves;retouch;
StartupNotify=true
StartupWMClass=$ID
DESKTOP
gtk-update-icon-cache -q -t "$HOME/.local/share/icons/hicolor" 2>/dev/null || true
update-desktop-database -q "$APPS" 2>/dev/null || true
echo "Installed: look for “Image Editor” in your apps."
