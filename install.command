#!/bin/bash
# Installs Image Editor on a Mac. In Terminal, from any folder:
#   bash install.command            install or update
#   bash install.command --remove   take the app icon away again
# No Python needed: it gets a private copy, kept inside this folder.
set -euo pipefail
cd "$(dirname "$0")"

export UV_UNMANAGED_INSTALL="$PWD/.tools" UV_PYTHON_INSTALL_DIR="$PWD/.tools/python" UV_NO_CACHE=1
export UV="$PWD/.tools/uv"
if [ ! -x "$UV" ]; then
    echo "Getting the installer tools…"
    curl -LsSf https://astral.sh/uv/install.sh | sh >/dev/null 2>&1 || true
    [ -x "$UV" ] || { echo "Could not download the installer tools. Check your internet connection and try again."; exit 1; }
fi
exec "$UV" run --no-project --managed-python --python 3.12 desktop_app.py "$@"
