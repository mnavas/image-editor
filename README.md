# image-editor

A standalone desktop photo editor with **Photoshop-grade capabilities and
phone-app-level ease of use** — that saves at **full original resolution**.

Built because phone editing apps downscale and re-compress your photos, throwing
away resolution. This edits non-destructively and always renders the final image
at native resolution with real quality control.

> Status: early. Phases 0–4 (core + local edits + classical erase) work today,
> CPU-only, no ML models required. See [docs/plan.md](docs/plan.md) for the
> roadmap, [docs/changelog.md](docs/changelog.md) for what's done, and
> [docs/analysis.md](docs/analysis.md) for the feature research.

## Workspace

A Photoshop-style layout in a dark theme: **tools on the left** with one key
each, a **tool options bar** on top that changes with the tool, the image in the
middle, **panels on the right** — a live **histogram**, the Adjust / Curves / Color /
Place tabs, and **Layers / History** underneath — and a **status bar** with the zoom
level and image size.

| Key | Tool | | Key | Shortcut |
|---|---|---|---|---|
| H | Move / pan (or hold **Space** in any tool) | | Ctrl+A / Ctrl+D | Select all / deselect |
| Z | Zoom (Alt+click zooms out) | | Ctrl+Shift+I | Invert selection |
| M | Rectangle select | | Delete | Erase the selection (AI fill) |
| Shift+M | Ellipse select | | [ / ] | Brush size |
| L | Lasso select | | Ctrl+0 / Ctrl+1 | Fit / 100 % |
| B | Selection brush (Alt+paint removes) | | Ctrl+= / Ctrl+− | Zoom in / out |
| C | Crop (Enter applies, Esc cancels) | | Ctrl+Z / Ctrl+Shift+Z | Undo / redo |
| J | Heal: paint over something to remove it | | Ctrl+S | Save project (.iedit) |
| R | Reshape (liquify) | | Ctrl+Shift+S | Export (format, quality, size) |
| Ctrl+Shift+P | Place another image | | Ctrl+K | Command palette |

While drawing a selection, **Shift** adds, **Alt** subtracts and **Shift+Alt**
intersects (or pick New / Add / Subtract / Intersect in the options bar). Drag an
image onto the window to open it; the middle mouse button pans in any tool.

## What works now

- Open (or drop a file, or **File → Open Recent**) / zoom / pan.
- **Export** — JPEG, PNG, TIFF or WebP, quality slider, full resolution or 75 / 50 /
  25 %, and the **exact file size** before you save (encoded in memory).
- **Sharp close-ups** — zoom past the preview's resolution and the visible image
  switches to a full-resolution render (in the background), so 100 % is really 100 %.
- **Histogram** with clipping warnings, and a **History** panel: click any step to
  go back to it (crop, rotate, every layer).
- **Selections:** rectangle, ellipse, lasso and brush, combinable (add / subtract /
  intersect), select all, invert, and AI **Select subject**.
- Adjustments (whole image **or** brushed selection): exposure, brightness,
  contrast, highlights, shadows, saturation, vibrance, temperature, tint,
  **clarity, texture, dehaze, sharpen**.
- **Tone/colour curves** — master + per-channel R/G/B, draggable points; works
  globally or on a selection (Apply to selection).
- **Colour grading** — split-tone (tint shadows/highlights), per-hue **HSL**
  saturation, plus **vignette** and **film grain** finishing.
- 30 looks: camera profiles (standard, vivid, neutral, faithful, flat, landscape,
  portrait, monochrome) + high/low-contrast presets + 20 Fujifilm-inspired film sims.
- **Crop** (composes, follows rotation) and **rotate** ⟲ / ⟳.
- Make a selection → apply adjustments to **only that region**, with a
  **border-smoothing (feather)** control and edge-aware masking so it blends; the
  selection shows as an outline (not an obscuring fill) with a live preview.
- 🧍 **Remove person** — brush roughly over someone, and SAM segments them
  precisely, then LaMa fills the background. 🎯 **Select subject** refines a rough
  brush to the exact object for erasing or local adjustment. (Optional install.)
- 🩹 **Erase** objects/people — LaMa AI fills the background (runs off the UI thread),
  classical inpainting for small blemishes; auto colour-match. The **Heal** tool (J)
  does it in one step: paint over the spot and it's gone when you let go.
- 📎 **Insert / paste** another image — Poisson-blended and colour-matched so it
  belongs in the scene (cutout PNG transparency supported).
- 🫳 **Reshape / liquify** — a push brush to slim or reshape a body/object; drag an
  edge inward. Non-destructive (stored as a warp field).
- **Layers panel** — top layer first, like Photoshop: see, hide, re-opacity, and
  delete every committed edit.
- **Save/Open Project (`.iedit`)** — reopen an edit later and keep tweaking
  (non-destructive; the exported image stays a separate flat file).
- Local contrast is **luminance-only**, so a boosted region keeps its natural colour.
- Fully **non-destructive**, resolution-independent engine; undo/redo.

## Coming (see plan / changelog)

- Stable-Diffusion replace/outpaint, text-prompt looks, RAW/HEIC, batch (Phase 8).

## Install

**Windows 10 or 11**

1. [Download the ZIP](https://github.com/mnavas/image-editor/archive/refs/heads/main.zip), right-click it, choose **Extract All**, and put the folder where it can stay.
2. Double-click **install.bat**. If Windows says it protected your PC, click **More info**, then **Run anyway**.
3. Open **Image Editor** from the Start menu.

**Mac**

In Terminal:

```bash
curl -fsSL https://github.com/mnavas/image-editor/archive/main.tar.gz | tar xz && bash image-editor-main/install.command
```

Then press ⌘ Space, type **Image Editor** and press Return.

**Linux**

```bash
git clone https://github.com/mnavas/image-editor.git
cd image-editor
./install-desktop.sh
```

On Windows and Mac the installer brings its own Python and keeps everything inside
this folder (`.tools` and `.venv`). To update, do the same steps again. To take the icon away,
run `install.bat --remove` or `bash install.command --remove`; then delete the folder.
Intel Macs get everything except the AI tools (PyTorch is no longer made for them).

`./install-desktop.sh --remove` removes it on Linux.

`launch.sh` checks the Python environment on every start and rebuilds it with
`./setup-venv.sh` if it is missing or broken (for example after a system Python
upgrade), so the app keeps working from the app grid.

## Run

```bash
./launch.sh          # sets up .venv on first run (incl. the CPU-only AI stack), then starts
```

Manual setup is `./setup-venv.sh`: it installs `requirements.txt`, then torch from
the CPU index and the AI packages with `--no-deps` (their own pins break the install).

## Test

```bash
.venv/bin/python -m pytest tests -q
```

## Documentation

- **[docs/installation.md](docs/installation.md)** — full setup, including the optional CPU-only AI models.
- **[docs/user-guide.md](docs/user-guide.md)** — the complete editing workflow.
- **[docs/pro-guide.md](docs/pro-guide.md)** — a step-by-step recipe for a professional look, with quick presets.
- **[docs/architecture.md](docs/architecture.md)** — module map, document model, and render pipeline.
- **[docs/analysis.md](docs/analysis.md)** / **[docs/plan.md](docs/plan.md)** / **[docs/changelog.md](docs/changelog.md)** — research, roadmap, and what's built.

A landing page lives at **[index.html](index.html)** (ready for GitHub Pages).

## Architecture

The editing engine (`core/`) has **zero Qt imports** — pure NumPy/OpenCV, so it
can also back a headless / MCP process. `widgets/` is the Qt view;
`app_controller.py` mediates. The same `Document.render(scale)` produces both the
live proxy preview and the full-resolution export, guaranteeing WYSIWYG.
