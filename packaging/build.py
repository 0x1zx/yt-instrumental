#!/usr/bin/env python3
"""Build the app for the platform you are running on.

    uv run packaging/build.py                # Windows: dist/*.exe    macOS: dist/*.app
    uv run packaging/build.py --dmg          # macOS only: also make a .dmg
    uv run packaging/build.py --skip-fetch   # don't download tools/model first
    uv run packaging/build.py --sign "Developer ID Application: ..."   # macOS, default "-" = ad hoc

Standard library only. PyInstaller comes from the "build" dependency group.
"""

from __future__ import annotations

import argparse
import platform
import shutil
import subprocess
import sys
import sysconfig
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HERE = ROOT / "packaging"
ASSETS = ROOT / "assets"
BIN = ROOT / "bin"
MODELS = ROOT / "models"
DIST = ROOT / "dist"
WORK = ROOT / "build"  # PyInstaller's scratch folder (gitignored)

APP_NAME = "YouTube Instrumental"  # keep in sync with app.spec
IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
EXE = ".exe" if IS_WIN else ""

if IS_WIN:
    ARCH = "x64" if sysconfig.get_platform() == "win-amd64" else "arm64"
else:
    ARCH = {"arm64": "arm64", "aarch64": "arm64", "x86_64": "x64", "amd64": "x64"}.get(
        platform.machine().lower(), platform.machine().lower()
    )


def run(cmd, **kw) -> None:
    cmd = [str(c) for c in cmd]
    print("\n$", " ".join(cmd), flush=True)
    subprocess.run(cmd, check=True, cwd=ROOT, **kw)


def check_inputs() -> None:
    required = [
        *(BIN / f"{n}{EXE}" for n in ("yt-dlp", "ffmpeg", "deno")),
        ASSETS / "splash.png",
    ]
    if IS_WIN:
        required.append(ASSETS / "icon.ico")
    missing = [str(p.relative_to(ROOT)) for p in required if not p.is_file()]
    if not any(MODELS.glob("*.onnx")):
        missing.append("models/*.onnx")
    if missing:
        sys.exit(
            "Missing: "
            + ", ".join(missing)
            + "\nRun without --skip-fetch to download tools and the model."
        )


def ensure_icns() -> None:
    """macOS: build assets/icon.icns from assets/icon.png (replaces make_icns.sh)."""
    icns, png = ASSETS / "icon.icns", ASSETS / "icon.png"
    if not png.is_file():
        print("[note] no assets/icon.png, the app will use the default icon")
        return
    if icns.is_file() and icns.stat().st_mtime >= png.stat().st_mtime:
        return
    with tempfile.TemporaryDirectory() as tmp:
        iconset = Path(tmp) / "icon.iconset"
        iconset.mkdir()
        for s in (16, 32, 128, 256, 512):
            run(
                ["sips", "-z", s, s, png, "--out", iconset / f"icon_{s}x{s}.png"],
                stdout=subprocess.DEVNULL,
            )
            run(
                [
                    "sips",
                    "-z",
                    s * 2,
                    s * 2,
                    png,
                    "--out",
                    iconset / f"icon_{s}x{s}@2x.png",
                ],
                stdout=subprocess.DEVNULL,
            )
        run(["iconutil", "-c", "icns", iconset, "-o", icns])


def pyinstaller() -> None:
    run(
        [
            sys.executable,
            "-m",
            "PyInstaller",
            "--noconfirm",
            "--clean",
            "--distpath",
            DIST,
            "--workpath",
            WORK,
            HERE / "app.spec",
        ]
    )


def finish_windows() -> Path:
    built = DIST / f"{APP_NAME}.exe"
    final = DIST / f"YouTube-Instrumental-Windows-{ARCH}.exe"
    final.unlink(missing_ok=True)
    built.replace(final)
    return final


def finish_macos(sign: str, dmg: bool) -> Path:
    app = DIST / f"{APP_NAME}.app"
    # Ad hoc signing ("-") is enough for the app to launch on Apple Silicon.
    run(["codesign", "--force", "--deep", "--sign", sign, app])
    if not dmg:
        return app
    if not shutil.which("create-dmg"):
        sys.exit("create-dmg not found. Install it with:  brew install create-dmg")
    out = DIST / f"YouTube-Instrumental-macOS-{ARCH}.dmg"
    out.unlink(missing_ok=True)  # create-dmg refuses to overwrite
    run(
        [
            "create-dmg",
            "--volname",
            APP_NAME,
            "--window-pos",
            "200",
            "120",
            "--window-size",
            "600",
            "400",
            "--icon-size",
            "100",
            "--icon",
            app.name,
            "175",
            "190",
            "--hide-extension",
            app.name,
            "--app-drop-link",
            "425",
            "190",
            out,
            app,
        ]
    )
    return out


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dmg", action="store_true", help="macOS only: also create a .dmg")
    ap.add_argument(
        "--skip-fetch", action="store_true", help="don't download tools/model"
    )
    ap.add_argument(
        "--sign", default="-", help='macOS codesign identity (default "-" = ad hoc)'
    )
    args = ap.parse_args()

    if not (IS_WIN or IS_MAC):
        sys.exit("Only Windows and macOS builds are supported.")
    if args.dmg and not IS_MAC:
        sys.exit("--dmg only works on macOS.")

    try:
        if not args.skip_fetch:
            run([sys.executable, HERE / "fetch_assets.py"])
        check_inputs()
        if IS_MAC:
            ensure_icns()
        pyinstaller()
        result = finish_windows() if IS_WIN else finish_macos(args.sign, args.dmg)
    except subprocess.CalledProcessError as e:
        sys.exit(f"\nBuild failed: {e.cmd[0]} exited with code {e.returncode}")

    shutil.rmtree(WORK, ignore_errors=True)
    print(f"\nDone: {result}")
    if IS_WIN:
        print(
            'To use a newer yt-dlp without rebuilding, put it in a "bin" folder next to the exe.'
        )
    else:
        print(
            "Other Macs will block it the first time: right-click > Open, or run\n"
            '  xattr -dr com.apple.quarantine "/Applications/YouTube Instrumental.app"'
        )


if __name__ == "__main__":
    main()
