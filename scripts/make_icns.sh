#!/usr/bin/env bash
# Make icon.icns from a square icon.png (1024x1024 recommended). Run on a Mac.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f icon.png ]] || { echo "Put a square icon.png in the project root first."; exit 1; }
SET="$(mktemp -d)/icon.iconset"
mkdir -p "$SET"
for s in 16 32 128 256 512; do
  sips -z $s $s icon.png --out "$SET/icon_${s}x${s}.png" >/dev/null
  sips -z $((s*2)) $((s*2)) icon.png --out "$SET/icon_${s}x${s}@2x.png" >/dev/null
done
iconutil -c icns "$SET" -o icon.icns
echo "Created icon.icns"
