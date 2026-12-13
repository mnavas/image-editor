# image-editor — User Guide

## What is image-editor?

image-editor is a desktop photo editor with **Photoshop-grade capabilities and
phone-app-level ease of use** — that always saves at **full original resolution**.

It exists because phone editing apps downscale and re-compress your photos: you get
a soft, smaller JPEG back. image-editor edits **non-destructively** and renders the
final image at native resolution with real quality control.

---

## The Workflow at a Glance

1. **Open** a photo.
2. **Adjust** the whole image, or **draw a selection** and adjust only that part.
3. **Retouch**: erase distractions or a whole person, reshape/slim, paste something in.
4. **Export** at full resolution — or **Save Project** (`.iedit`) to keep editing later.

Everything is non-destructive: your edits stack as layers you can hide, re-opacity,
delete, or undo, and the original pixels are never thrown away.

---

## The workspace

The window is laid out like Photoshop, in a dark theme:

- **Tools** down the left side, one key each (hover a tool to see its key and how
  to use it).
- The **tool options bar** across the top changes with the tool: selection mode,
  brush size, Apply / Cancel and so on.
- The **panels** on the right: a **histogram** on top, the **Adjust / Curves /
  Color / Place** tabs, and **Layers / History** underneath.
- The **status bar** shows tips for the current tool, the image's full size in
  pixels and the zoom level.

| Key | Tool |
|---|---|
| H | **Move / pan**. Hold **Space** to pan from any tool; the middle mouse button works too |
| Z | **Zoom**: click to zoom in, Alt+click to zoom out |
| M | **Rectangle select** (Shift+M: **ellipse**) |
| L | **Lasso**: draw around an area freehand |
| B | **Selection brush**: paint to select, Alt+paint to remove |
| C | **Crop**: drag, then Enter to apply or Esc to cancel |
| J | **Heal**: paint over a spot or object; it's removed when you let go |
| R | **Reshape** (liquify) |

**[** and **]** change the brush size. **Ctrl+0** fits the image on screen,
**Ctrl+1** shows it at 100 % (one screen pixel per image pixel). When you zoom in
past what the fast preview can show, the app renders the full-resolution image in
the background and swaps it in ("Showing full resolution" in the status bar), so
close-ups are sharp. **Ctrl+= / Ctrl+−**
zoom, and the mouse wheel zooms where you point. **Ctrl+K** opens the command
palette.

---

## Opening & Saving

- **Open** (Ctrl+O) — pick a photo (JPEG, PNG, TIFF, BMP, WEBP), or drag one onto
  the window. **File → Open Recent** lists your last ten photos and projects
  (Ctrl+Alt+1 … 9). Paths with accents, ñ, or non-Latin characters work on every platform.
- **Export** (Ctrl+Shift+S) — choose **JPEG, PNG, TIFF or WebP**, the **quality**
  (JPEG / WebP) and the **size** (full resolution by default, or 75 / 50 / 25 % for
  sharing). The dialog shows the pixel size and the **exact file size** before you
  save, and remembers your format and quality. The original photo is never
  overwritten unless you choose its name.
- **Save Project** (Ctrl+S) / **Open Project** (`.iedit`) — stores the whole edit (layers, masks,
  adjustments, curves) next to the source image so you can reopen and refine it.

---

## Selections

Pick a selection tool — **rectangle (M)**, **ellipse (Shift+M)**, **lasso (L)** or
**brush (B)** — and draw. The selection shows as a dashed outline.

- **Combine selections:** hold **Shift** to add, **Alt** to subtract, or
  **Shift+Alt** to keep only the overlap — or choose **New / Add / Subtract /
  Intersect** in the options bar. A single click with the rectangle, ellipse or
  lasso deselects.
- **Select menu:** **All** (Ctrl+A), **Deselect** (Ctrl+D), **Inverse**
  (Ctrl+Shift+I), **Subject** (AI: refines a rough selection to the exact object).
- **View → Show Selection Edges** (Ctrl+H) hides the outline to judge the result
  without losing the selection.

A selection is used by the Adjust and Curves panels in **Selection** mode, by
**Erase selection** (Delete) and by **Remove person**.

---

## Adjust — whole image or a selection

The **Adjust** panel has two modes, toggled at the top (**Apply to**):

- **Whole image** — the sliders affect everything.
- **Selection** — make a selection first, and the sliders affect just that area,
  blended so it doesn't look edited.

Each slider shows its value (blue once it's changed); **double-click a slider to
reset it**, or use **Reset all**.

Adjustments: **Exposure, Brightness, Contrast, Highlights, Shadows, Saturation,
Vibrance, Temperature, Tint, Clarity, Texture, Dehaze, Sharpen**. (Local contrast is
applied to luminance only, so a boosted region keeps its natural colour.)

- **Clarity** adds midtone punch and dimension; **Texture** brings out fine detail;
  **Dehaze** cuts atmospheric flatness; **Sharpen** is an unsharp-mask — use it last.

### Selection edge

In Selection mode, the **Feather** slider controls how softly the edit fades at the
edge, and **Snap the edge to the image** makes the boundary
follow real edges in the photo (e.g. stop at the horizon). Together they make a
local edit invisible.

- **Apply to selection** bakes the current sliders (and curves) into one layer.

### Film & camera looks

The **Film look** dropdown carries camera picture profiles (Standard, Vivid,
Neutral, Faithful, Flat/Log, Landscape, Portrait, Monochrome, High/Low Contrast)
and 20 Fujifilm-inspired film simulations.

---

## Curves

The **Curves** tab is a draggable tone curve — click to add a point, drag to shape,
right-click to remove. An S-curve adds contrast; per-channel **R / G / B** shifts
colour. Curves follow the Adjust panel's Whole image / Selection target, and can be
**applied to a selection** just like the sliders.

---

## Colour grading (the Color tab)

The **Color** tab is where a photo gets its "look" (whole-image):

- **Split-tone** — tint the shadows and highlights toward chosen hues. A classic
  cinematic grade is cool shadows (hue ≈ 210°) with warm highlights (≈ 45°) at low
  amounts. Set each hue, then raise its amount.
- **HSL** — saturation by colour band (red / yellow / green / cyan / blue / magenta).
  Deepen a blue sky, calm an over-orange skin tone, or make foliage greener without
  touching the rest.
- **Finishing** — **Vignette** (darken the edges to draw the eye to the subject; a
  negative value lightens) and **Film grain** for a filmic texture.

**Reset colour** returns the whole tab to neutral.

See **[pro-guide.md](pro-guide.md)** for a step-by-step recipe that ties all of this
together into a professional-looking edit.

---

## Retouch

### Erase distractions / a person 🩹 🧍

The quickest way is the **Heal** tool (J): paint over the spot or object and it's
filled in when you let go. Or:

1. Select what you want gone with any selection tool.
2. **Erase selection** (Delete) removes it — a small blemish uses fast classical inpainting;
   a larger object uses **LaMa AI**, which fills the background convincingly and
   colour-matches it. (LaMa is an optional install; see the install guide.)
3. To remove a **person**, select roughly over them and press **Remove person** in
   the options bar — **SAM** cuts them out precisely, then LaMa fills the gap.
   **Select subject** just refines a rough selection to the exact object.

AI steps run on a background thread, so the window stays responsive.

### Reshape / slim 🫳

The **Reshape** tool (R) is a liquify push-brush. Set the **Size** and **Strength**
in the options bar, then drag on the image — for slimming, drag a body edge inward.
**Apply** (or Enter) keeps it (undoable); **Reset** (or Esc) drops it. It's non-destructive: a smooth warp
field is stored, not baked pixels.

### Place an image 📎

**Place image** (Ctrl+Shift+P, or the last button in the tool bar) composites
another image into your photo, and the **Place** panel controls it. Choose an image (a
cutout PNG's transparency is used as the shape), then set Position and Size. It's
**Poisson-blended** and **colour-matched** to the surroundings so it belongs in the
scene. **Mixed clone** preserves destination texture over busy backgrounds.

---

## Crop & Rotate

Pick the **Crop** tool (C) and drag a rectangle, then press **Enter** (or **Apply
crop**); **Esc** cancels and **Undo all cropping** returns to the full frame.
**⟲ / ⟳ 90°** in the crop options (or the Image menu) rotate. Crops compose and follow rotation, so the frame never
desyncs.

---

## Layers

The **Layers** panel (always visible, bottom right) lists every committed edit —
a local adjustment, an erase, a reshape, a placed image — with the **newest on
top**, above the Background photo. Tick a layer to show or hide it, select it to
change its **opacity**, or delete it with 🗑. Whole-image sliders, curves, and the film look apply on top and
aren't listed here.

**Undo / Redo** (Ctrl+Z / Ctrl+Shift+Z, Edit menu) step through your edits. The
**History** tab (next to Layers) lists every step by name — click one to jump back
to it; later steps stay greyed out until you make a new edit, which replaces them.
Whole-image slider moves aren't history steps (use **Reset all** or double-click a
slider).

## Histogram

The histogram at the top right shows the brightness spread of the current result:
shadows on the left, highlights on the right, with the red, green and blue
channels overlaid. A **red corner** means part of the photo is clipped to pure
black (left) or pure white (right) — pull Highlights / Shadows or Exposure back
until it goes away if you want to keep that detail.

---

## Tips

- Work at any zoom — the preview uses a fast proxy, but **Save always renders full
  resolution**, so what you see is what you get.
- Small, soft edits look most natural: keep feather up for selections, and use
  gentle reshape pushes.
- Save an `.iedit` project before a big session so you can always come back and
  tweak instead of starting over.
