#!/usr/bin/env bash
# setup-venv.sh — (re)build .venv with everything image-editor needs, including
# the CPU-only AI stack (LaMa erase + SAM select). Safe to re-run.
#
# Why not just `pip install -r requirements.txt`: simple-lama-inpainting's own
# pins break the install (old Pillow/numpy, opencv-python, multi-GB CUDA), so
# torch comes from the CPU index and the AI packages are installed --no-deps.
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")"
rm -rf .venv
python3 -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt
.venv/bin/pip install -q torch torchvision --index-url https://download.pytorch.org/whl/cpu
.venv/bin/pip install -q --no-deps simple-lama-inpainting fire segment-anything
.venv/bin/pip install -q markdown      # for docs/build_docs.py
echo "image-editor environment ready ($(.venv/bin/python -V))"
