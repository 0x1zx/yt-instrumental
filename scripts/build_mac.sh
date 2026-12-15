#!/usr/bin/env bash
# Build "YouTube Instrumental.app" for macOS.
#
# Run this ON a Mac (PyInstaller cannot cross-compile from Windows).
# Use a 64-bit Python 3.10-3.12 from python.org or Homebrew (brew install python-tk@3.12).
# An Apple Silicon Mac builds an arm64 app; an Intel Mac builds an x86_64 app.
#
# Usage: scripts/build_mac.sh
set -euo pipefail
cd "$(dirname "$0")/.."

APP_NAME="YouTube Instrumental"
SCRIPT="yt_instrumental_tool.py"

bash scripts/get_tools_mac.sh
bash scripts/get_models.sh

for f in bin/yt-dlp bin/ffmpeg bin/ffprobe bin/deno; do
  [[ -f "$f" ]] || { echo "Missing $f"; exit 1; }
done
ls models/*.onnx >/dev/null 2>&1 || { echo "Missing .onnx model in models/"; exit 1; }
chmod +x bin/*

[[ -d venv ]] || python3 -m venv venv
source venv/bin/activate
python -m pip install --upgrade pip
pip install -e ".[build]"
pip install --upgrade certifi

# Optional app icon: needs icon.icns (make one from a 1024x1024 icon.png with: scripts/make_icns.sh)
ICON_ARGS=()
[[ -f icon.icns ]] && ICON_ARGS=(--icon icon.icns)

# Notes:
#  - macOS uses ":" (not ";") to separate source and destination in --add-data.
#  - --splash is not supported by PyInstaller on macOS, so it is left out.
#  - --onedir is required for a proper .app (onefile + windowed is deprecated on macOS).
pyinstaller --noconfirm --clean --onedir --windowed \
  --name "$APP_NAME" \
  --osx-bundle-identifier "com.example.youtubeinstrumental" \
  ${ICON_ARGS[@]+"${ICON_ARGS[@]}"} \
  --collect-all audio_separator \
  --collect-all torchvision \
  --collect-all torch \
  --collect-binaries onnxruntime \
  --collect-data onnxruntime \
  --collect-all librosa \
  --collect-all audioread \
  --copy-metadata audio-separator \
  --add-data "bin:bin" \
  --add-data "models:models" \
  "$SCRIPT"

rm -rf build "$APP_NAME.spec"

# Ad-hoc sign so the app launches on Apple Silicon (unsigned arm64 code is refused).
codesign --force --deep --sign - "dist/$APP_NAME.app"

echo
echo "Done. Output: dist/$APP_NAME.app"
echo "To share it as a zip:  ditto -c -k --keepParent \"dist/$APP_NAME.app\" \"dist/$APP_NAME-$(uname -m).zip\""
echo "Other Macs will block it the first time: right-click the app > Open, or run:"
echo "  xattr -dr com.apple.quarantine \"/Applications/$APP_NAME.app\""

create-dmg \
  --volname "YouTube Instrumental" \
  --window-pos 200 120 \
  --window-size 600 400 \
  --icon-size 100 \
  --icon "YouTube Instrumental.app" 175 190 \
  --hide-extension "YouTube Instrumental.app" \
  --app-drop-link 425 190 \
  "dist/YouTube-Instrumental-macOS-arm64.dmg" \
  "dist/YouTube Instrumental.app"
