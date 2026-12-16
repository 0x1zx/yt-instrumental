# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec. Run through packaging/build.py, not directly.
import sys
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import (collect_all, collect_data_files,
                                     collect_dynamic_libs, copy_metadata)

APP_NAME = "YouTube Instrumental"            # keep in sync with build.py
BUNDLE_ID = "com.example.youtubeinstrumental"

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
    # ---- Windows: single .exe with splash screen ----
    splash = Splash(
        str(ASSETS / "splash.png"),
        binaries=a.binaries,
        datas=a.datas,
        text_pos=(20, 150),          # x, y in image pixels; tweak to sit under your logo
        text_size=10,
        text_font="Consolas",        # monospace so the bar doesn't jitter in width
        text_color="white",          # your background is red, so white reads well
        text_default="Starting...",
        always_on_top=True,
    )
    exe = EXE(
        pyz, a.scripts, a.binaries, a.datas, splash, splash.binaries, [],
        name=APP_NAME,
        icon=str(ASSETS / "icon.ico"),
        console=False,
        upx=False,
    )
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
