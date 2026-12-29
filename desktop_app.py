"""Install and start Image Editor on Windows and macOS.

You don't run this file yourself: install.bat (Windows) and install.command
(macOS) do. Linux uses launch.sh instead.

    install    set up .venv next to this file and add the app icon
    remove     take the app icon away again (this folder and your files stay)
    start      open the app; this is what the icon runs

Everything it downloads (Python, the libraries) stays inside this
folder, in .tools and .venv. Nothing is installed system-wide.
"""
from __future__ import annotations

import os
import platform
import plistlib
import runpy
import shutil
import subprocess
import sys
import traceback
from pathlib import Path

NAME = 'Image Editor'                      # what the icon is called
APP_ID = 'io.github.mnavas.ImageEditor'
ENTRY = ['main.py']                     # script or module that starts the app, and its arguments
CHECK = 'PyQt6.QtWidgets, cv2, numpy'                     # must import for the install to count as working
PACKAGES = [['-r', 'requirements.txt']]
AI_PACKAGES = [['torch', 'torchvision'], ['--no-deps', 'simple-lama-inpainting', 'fire', 'segment-anything']]                  # optional: the app runs without them
NEEDS_FFMPEG = False
NEEDS_TORCH = False               # the app can't run without PyTorch
EXTRA_ICONS = {}
KEPT = None

ROOT = Path(__file__).resolve().parent
TOOLS = ROOT / ".tools"
VENV = ROOT / ".venv"
WINDOWS = sys.platform == "win32"
MAC = sys.platform == "darwin"
PYTHON = VENV / ("Scripts/python.exe" if WINDOWS else "bin/python")
LOG = TOOLS / "last-start.log"
INTEL_MAC = MAC and platform.machine() == "x86_64"


# ── install ──────────────────────────────────────────────────────────────────

def say(text: str) -> None:
    print(text, flush=True)


def uv(*args: str) -> None:
    subprocess.run([os.environ["UV"], *args], cwd=ROOT, check=True)


def pip(*args: str) -> None:
    uv("pip", "install", "--python", str(PYTHON), *args)


def works() -> bool:
    return PYTHON.exists() and subprocess.run(
        [str(PYTHON), "-c", f"import {CHECK}"], cwd=ROOT, capture_output=True).returncode == 0


def install() -> int:
    if INTEL_MAC and NEEDS_TORCH:
        say(f"{NAME} needs a Mac with Apple Silicon (M1 or newer): PyTorch, the AI library\n"
            "it is built on, is no longer made for Intel Macs.")
        return 1
    if NEEDS_TORCH or AI_PACKAGES:
        visual_cpp()
    say(f"\nSetting up {NAME}. The first time takes a few minutes, depending on your internet.\n")
    if not works():
        uv("venv", "--clear", "--python", f"{sys.version_info[0]}.{sys.version_info[1]}", str(VENV))
    for packages in PACKAGES:
        pip(*packages)
    if AI_PACKAGES and INTEL_MAC:
        say("Skipping the AI tools: PyTorch is no longer made for Intel Macs. Everything else works.")
    elif AI_PACKAGES:
        say("\nAdding the AI tools…")
        try:
            for packages in AI_PACKAGES:
                pip(*packages)
        except subprocess.CalledProcessError:
            say("The AI tools could not be added. Everything else works; run this again to retry.")
    if NEEDS_FFMPEG:
        ffmpeg()
    if not works():
        say("\nSomething is missing. This is the error:\n")
        subprocess.run([str(PYTHON), "-c", f"import {CHECK}"], cwd=ROOT)
        return 1
    for path in icons():
        path.parent.mkdir(parents=True, exist_ok=True)
    if WINDOWS:
        for path, args in icons().items():
            shortcut(path, args)
        say(f"\nDone. Open {NAME} from the Start menu or the icon on your desktop.")
    elif MAC:
        for path, args in icons().items():
            bundle(path, args)
        say(f"\nDone. Open {NAME} from Launchpad or Spotlight; it is in the Applications\n"
            "folder of your home folder.")
    say("Keep this folder where it is: the app runs from it. If you move it, run the\n"
        "installer again. To update, download the new version over it and do the same.")
    return 0


def visual_cpp() -> None:
    """PyTorch needs Microsoft's C++ runtime, which a new Windows may not have."""
    if not WINDOWS or (Path(os.environ["SystemRoot"]) / "System32" / "msvcp140.dll").exists():
        return
    say("Installing the Microsoft Visual C++ runtime. Windows will ask for your permission.")
    TOOLS.mkdir(exist_ok=True)
    exe = TOOLS / "vc_redist.x64.exe"
    subprocess.run(["curl.exe", "-fsSL", "-o", str(exe), "https://aka.ms/vs/17/release/vc_redist.x64.exe"], check=True)
    subprocess.run(f'"{exe}" /install /passive /norestart', shell=True)
    exe.unlink(missing_ok=True)


def ffmpeg() -> None:
    """Use the computer's ffmpeg if there is one, else keep a private copy."""
    add_tools_to_path()
    if shutil.which("ffmpeg") and shutil.which("ffprobe"):
        return
    say("\nGetting ffmpeg, which reads and writes the media files…")
    pip("--no-deps", "static-ffmpeg==3.0")
    pip("requests", "filelock", "progress")
    subprocess.run([str(PYTHON), "-c",
                    "import shutil, sys\n"
                    "from static_ffmpeg.run import get_or_fetch_platform_executables_else_raise as get\n"
                    "[shutil.copy2(p, sys.argv[1]) for p in get()]", str(TOOLS)], cwd=ROOT, check=True)


# ── the app icon ─────────────────────────────────────────────────────────────

def icons() -> dict[Path, list[str]]:
    """Where the icons go, and what each one passes to `start`."""
    if WINDOWS:
        menu = Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs"
        found = {menu / f"{NAME}.lnk": [], Path("%DESKTOP%") / f"{NAME}.lnk": []}
        found.update({menu / f"{name}.lnk": args for name, args in EXTRA_ICONS.items()})
        desktop = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; [Environment]::GetFolderPath('Desktop')"],
            capture_output=True, encoding="utf-8").stdout.strip()
        return {(Path(desktop) / p.name if p.parent.name == "%DESKTOP%" else p): a for p, a in found.items()}
    apps = Path.home() / "Applications"
    return {apps / f"{name}.app": args for name, args in {NAME: [], **EXTRA_ICONS}.items()}


def shortcut(path: Path, args: list[str]) -> None:
    line = subprocess.list2cmdline([str(Path(__file__).resolve()), "start", *args])
    env = dict(os.environ, LNK=str(path), TARGET=str(VENV / "Scripts" / "pythonw.exe"), ARGS=line,
               FOLDER=str(ROOT), ICON=str(ROOT / "assets" / f"{APP_ID}.ico"))
    subprocess.run(["powershell", "-NoProfile", "-Command",
                    "$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LNK);"
                    "$s.TargetPath=$env:TARGET; $s.Arguments=$env:ARGS;"
                    "$s.WorkingDirectory=$env:FOLDER; $s.IconLocation=$env:ICON; $s.Save()"],
                   env=env, check=True)


def bundle(path: Path, args: list[str]) -> None:
    import shlex
    if path.exists():
        shutil.rmtree(path)
    (path / "Contents/MacOS").mkdir(parents=True)
    (path / "Contents/Resources").mkdir()
    shutil.copy(ROOT / "assets" / f"{APP_ID}.icns", path / "Contents/Resources/icon.icns")
    program = path / "Contents/MacOS/start"
    command = shlex.join([str(PYTHON), str(Path(__file__).resolve()), "start", *args])
    program.write_text(f'#!/bin/bash\nexec {command} "$@"\n', encoding="utf-8")
    program.chmod(0o755)
    with open(path / "Contents/Info.plist", "wb") as f:
        plistlib.dump({
            "CFBundleName": path.stem, "CFBundleDisplayName": path.stem,
            "CFBundleIdentifier": APP_ID + ("." + args[0] if args else ""),
            "CFBundleExecutable": "start", "CFBundleIconFile": "icon", "CFBundlePackageType": "APPL",
            "CFBundleShortVersionString": "1.0", "NSHighResolutionCapable": True,
            # Without these, an Apple Silicon Mac may try to open the app through Rosetta.
            "LSRequiresNativeExecution": True, "LSArchitecturePriority": [platform.machine()],
        }, f)


def remove() -> int:
    for path in icons():
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink(missing_ok=True)
    say(f"Removed the {NAME} icon. To remove the app itself, delete this folder:\n  {ROOT}")
    if KEPT:
        say(f"Your {KEPT[0]} stay in {Path(KEPT[1]).expanduser()}")
    return 0


# ── start ────────────────────────────────────────────────────────────────────

def add_tools_to_path() -> None:
    # Apps opened from the Dock don't get the Terminal's PATH, so Homebrew is added by hand.
    extra = ["/opt/homebrew/bin", "/usr/local/bin"] if MAC else []
    os.environ["PATH"] = os.pathsep.join([os.environ.get("PATH", ""), *extra, str(TOOLS)])


def start(args: list[str]) -> int:
    os.chdir(ROOT)
    add_tools_to_path()
    if WINDOWS:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_ID)   # our icon in the taskbar
    if sys.stdout is None or sys.stderr is None or not sys.stderr.isatty():
        TOOLS.mkdir(exist_ok=True)
        sys.stdout = sys.stderr = open(LOG, "w", encoding="utf-8", buffering=1)
    entry, *fixed = ENTRY
    sys.argv = [entry, *(args or fixed)]
    try:
        if entry.endswith(".py"):
            runpy.run_path(str(ROOT / entry), run_name="__main__")
        else:
            runpy.run_module(entry, run_name="__main__", alter_sys=True)
    except Exception:
        traceback.print_exc()
        tell(f"{NAME} could not start. Running the installer again usually fixes it.\n\n"
             f"{traceback.format_exc().strip().splitlines()[-1]}\n\nDetails: {LOG}")
        return 1
    return 0


def tell(message: str) -> None:
    if os.environ.get("CI"):
        return
    if WINDOWS:
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, message, NAME, 0x10)
    elif MAC:
        subprocess.run(["osascript", "-e", "on run a", "-e", "display alert (item 1 of a) message (item 2 of a)",
                        "-e", "end run", NAME, message])


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else "install"
    if command == "start":
        sys.exit(start(sys.argv[2:]))
    try:
        sys.exit(remove() if command in ("remove", "--remove") else install())
    except subprocess.CalledProcessError as e:
        say(f"\nSetting up {NAME} stopped: a step failed (see above).\n"
            "Check your internet connection and run the installer again; it continues safely.")
        sys.exit(e.returncode or 1)
