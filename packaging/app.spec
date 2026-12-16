# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec. Run through packaging/build.py, not directly.
import importlib.util
import sys
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import (collect_all, collect_data_files,
                                     collect_dynamic_libs, copy_metadata)

APP_NAME = "YouTube Instrumental"            # keep in sync with build.py
BUNDLE_ID = "com.example.youtubeinstrumental"

BUILD_ONEDIR = True   # Windows: also build a folder version next to the single .exe

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

HERE = Path(SPECPATH)                         # provided by PyInstaller: this file's folder
ROOT = HERE.parent
ASSETS = ROOT / "assets"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]

# ---- what to bundle (same set as the old build scripts) ----
datas, binaries, hiddenimports = [], [], []
for pkg in ("audio_separator", "torchvision", "torch", "librosa", "audioread"):
    d, b, h = collect_all(pkg)
    datas += d
    binaries += b
    hiddenimports += h
binaries += collect_dynamic_libs("onnxruntime")
datas += collect_data_files("onnxruntime")
datas += copy_metadata("audio-separator")

datas += [(str(ROOT / "bin"), "bin"), (str(ROOT / "models"), "models")]
if IS_WIN:
    datas.append((str(ASSETS / "icon.ico"), "."))   # the app loads this at runtime

a = Analysis(
    [str(HERE / "launcher.py")],
    pathex=[str(ROOT / "src")],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

if IS_WIN:
    # ---- splash.py (inside the package) holds the splash helpers + the build-time patch.
    # Load it by path: importing the package would run its __init__.
    _splash_file = next((ROOT / "src").glob("*/splash.py"))
    _s = importlib.util.spec_from_file_location("_splash_build", _splash_file)
    splash_mod = importlib.util.module_from_spec(_s)
    _s.loader.exec_module(splash_mod)
    # onefile: the bootloader writes unpacked file names onto the splash text; this makes
    # the splash ignore them and show only the app's own (tagged) text. Run BEFORE Splash().
    splash_mod.patch_pyinstaller_template()

    # First animation frame, shown until Python starts animating. "\\n" is a Tcl newline escape.
    _first_frame = splash_mod.frame("Loading...", 0).replace("\n", "\\n")

    splash = Splash(
        str(ASSETS / "splash.png"),
        binaries=a.binaries,
        datas=a.datas,
        text_pos=(20, 150),          # x, y in image pixels; tweak to sit under your logo
        text_size=10,
        text_font="Consolas",        # monospace so the bar doesn't jitter in width
        text_color="white",          # your background is red, so white reads well
        text_default=splash_mod.MARK + _first_frame,
        always_on_top=True,
    )

    # ---- Windows: single .exe with splash screen ----
    exe = EXE(
        pyz, a.scripts, a.binaries, a.datas, splash, splash.binaries, [],
        name=APP_NAME,
        icon=str(ASSETS / "icon.ico"),
        console=False,
        upx=False,
    )

    # ---- Windows: folder build, from the same Analysis (one pyinstaller run) ----
    if BUILD_ONEDIR:
        exe_dir = EXE(
            pyz, a.scripts, splash, [],
            exclude_binaries=True,
            name=f"{APP_NAME}-onedir",   # must differ from the onefile name
            icon=str(ASSETS / "icon.ico"),
            console=False,
            upx=False,
        )
        coll = COLLECT(exe_dir, a.binaries, a.datas, splash.binaries,
                       name=f"{APP_NAME}-onedir", upx=False)
else:
    # ---- macOS: onedir .app (splash is not supported on macOS) ----
    icns = ASSETS / "icon.icns"
    exe = EXE(
        pyz, a.scripts, [],
        exclude_binaries=True,
        name=APP_NAME,
        console=False,
        upx=False,
    )
    coll = COLLECT(exe, a.binaries, a.datas, name=APP_NAME, upx=False)
    app = BUNDLE(
        coll,
        name=f"{APP_NAME}.app",
        icon=str(icns) if icns.exists() else None,
        bundle_identifier=BUNDLE_ID,
        version=VERSION,
        info_plist={"NSHighResolutionCapable": True, "CFBundleDisplayName": APP_NAME},
    )
