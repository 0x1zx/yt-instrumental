# -*- mode: python ; coding: utf-8 -*-
# PyInstaller spec. Run through packaging/build.py, not directly.
import sys
import tomllib
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs

APP_NAME = "YouTube Instrumental"            # keep in sync with build.py
BUNDLE_ID = "com.example.youtubeinstrumental"

BUILD_ONEDIR = True   # Windows: also build a folder version next to the single .exe

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

HERE = Path(SPECPATH)                         # provided by PyInstaller: this file's folder
ROOT = HERE.parent
ASSETS = ROOT / "assets"
VERSION = tomllib.loads((ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]

# ---- what to bundle (onnxruntime + soundfile only; no torch) ----
datas, binaries, hiddenimports = [], [], []
binaries += collect_dynamic_libs("onnxruntime")
datas += collect_data_files("onnxruntime")
binaries += collect_dynamic_libs("soundfile")
datas += collect_data_files("soundfile")

datas += [
    (str(ROOT / "bin"), "bin"),
    (str(ROOT / "models"), "models"),
    (str(ASSETS / "splash.png"), "assets"),
]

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
    excludes=[
        "torch",
        "torchvision",
        "torchaudio",
        "triton",
        "librosa",
        "audioread",
        "scipy",
        "matplotlib",
        "PIL",
    ],
    noarchive=False,
)
pyz = PYZ(a.pure)

if IS_WIN:
    # ---- Windows: single .exe (closable tkinter splash runs in __main__.py) ----
    exe = EXE(
        pyz, a.scripts, a.binaries, a.datas, [],
        name=APP_NAME,
        icon=str(ASSETS / "icon.ico"),
        console=False,
        upx=False,
    )

    # ---- Windows: folder build, from the same Analysis (one pyinstaller run) ----
    if BUILD_ONEDIR:
        exe_dir = EXE(
            pyz, a.scripts, [],
            exclude_binaries=True,
            name=f"{APP_NAME}-onedir",   # must differ from the onefile name
            icon=str(ASSETS / "icon.ico"),
            console=False,
            upx=False,
        )
        coll = COLLECT(exe_dir, a.binaries, a.datas,
                       name=f"{APP_NAME}-onedir", upx=False)
else:
    # ---- macOS: onedir .app (now also gets the closable tkinter splash) ----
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
