#!/usr/bin/env bash
# Launch image-editor from its venv. If the venv is missing or broken (first
# run, or a system Python upgrade), rebuild it with setup-venv.sh first.
cd "$(dirname "$(readlink -f "$0")")" || exit 1
if ! .venv/bin/python -c "import PyQt6.QtWidgets, cv2, numpy" >/dev/null 2>&1; then
    msg="Setting up the Python environment — this takes a few minutes the first time."
    echo "$msg"
    command -v notify-send >/dev/null && notify-send -a "Image Editor" \
        -i "$PWD/assets/io.github.mnavas.ImageEditor.svg" "Image Editor" "$msg"
    ./setup-venv.sh || { command -v notify-send >/dev/null && notify-send "Image Editor" \
        "Setup failed — run ./setup-venv.sh in a terminal to see why."; exit 1; }
fi
exec .venv/bin/python main.py "$@"
