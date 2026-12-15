#!/usr/bin/env bash
# Download yt-dlp, deno, ffmpeg and ffprobe for macOS into bin/ (project root).
#
# Usage:  scripts/get_tools_mac.sh          download anything that's missing
#         scripts/get_tools_mac.sh force    re-download everything
#
# Each tool is saved WITHOUT an extension (bin/yt-dlp, bin/deno, bin/ffmpeg, bin/ffprobe),
# which is what yt_instrumental_tool.py looks for on macOS.
set -euo pipefail
cd "$(dirname "$0")/.."

YTDLP_VER="2026.12.12"
DENO_VER="v2.9.9"

ARCH="$(uname -m)"                      # arm64 (Apple Silicon) or x86_64 (Intel)
case "$ARCH" in
  arm64)  DENO_TARGET="aarch64-apple-darwin" ;;
  x86_64) DENO_TARGET="x86_64-apple-darwin" ;;
  *) echo "Unsupported CPU: $ARCH"; exit 1 ;;
esac

# yt-dlp_macos is a universal binary (runs on both Intel and Apple Silicon).
YTDLP_URL="https://github.com/yt-dlp/yt-dlp/releases/download/${YTDLP_VER}/yt-dlp_macos"
DENO_URL="https://github.com/denoland/deno/releases/download/${DENO_VER}/deno-${DENO_TARGET}.zip"

# FFmpeg: static macOS builds, native for both CPUs. Martin Riedl's builds are tried first,
# then OSXExperts. Override with:  FFMPEG_URL=... FFPROBE_URL=... scripts/get_tools_mac.sh
# (or just put your own ffmpeg + ffprobe into bin/ first; existing files are left alone).
case "$ARCH" in
  arm64)  RIEDL_ARCH="arm64"; OSXEXP_SUFFIX="arm" ;;
  x86_64) RIEDL_ARCH="amd64"; OSXEXP_SUFFIX="intel" ;;
esac
RIEDL="https://ffmpeg.martin-riedl.de/redirect/latest/macos/${RIEDL_ARCH}/release"
OSXEXP="https://www.osxexperts.net"
FFMPEG_URLS=("$RIEDL/ffmpeg.zip" "$OSXEXP/ffmpeg80${OSXEXP_SUFFIX}.zip")
FFPROBE_URLS=("$RIEDL/ffprobe.zip" "$OSXEXP/ffprobe80${OSXEXP_SUFFIX}.zip")
[[ -n "${FFMPEG_URL:-}" ]]  && FFMPEG_URLS=("$FFMPEG_URL")
[[ -n "${FFPROBE_URL:-}" ]] && FFPROBE_URLS=("$FFPROBE_URL")

FORCE=0
[[ "${1:-}" == "force" ]] && FORCE=1

mkdir -p bin
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

need() { [[ $FORCE -eq 1 || ! -f "bin/$1" ]]; }

# ---------- yt-dlp ----------
if need yt-dlp; then
  echo "Downloading yt-dlp ${YTDLP_VER} ..."
  curl -fL --retry 3 -o "$TMP/yt-dlp" "$YTDLP_URL"
  mv "$TMP/yt-dlp" bin/yt-dlp
else
  echo "[skip] bin/yt-dlp already exists"
fi

# ---------- deno ----------
if need deno; then
  echo "Downloading Deno ${DENO_VER} (${DENO_TARGET}) ..."
  curl -fL --retry 3 -o "$TMP/deno.zip" "$DENO_URL"
  unzip -o -q "$TMP/deno.zip" -d "$TMP"
  [[ -f "$TMP/deno" ]] || { echo "deno not found inside the zip"; exit 1; }
  mv "$TMP/deno" bin/deno
else
  echo "[skip] bin/deno already exists"
fi

# ---------- ffmpeg + ffprobe ----------
# fetch_zip_tool <name> <url>...   tries each URL until one gives a zip containing <name>
fetch_zip_tool() {
  local name="$1"; shift
  local url
  for url in "$@"; do
    echo "Downloading $name from $url ..."
    rm -rf "$TMP/z" && mkdir -p "$TMP/z"
    if curl -fL --retry 2 -o "$TMP/z/$name.zip" "$url" \
       && unzip -o -q "$TMP/z/$name.zip" -d "$TMP/z" \
       && f="$(find "$TMP/z" -type f -name "$name" | head -n 1)" && [[ -n "$f" ]]; then
      mv "$f" "bin/$name"
      return 0
    fi
    echo "  (failed, trying the next source)"
  done
  echo "Could not download $name. Download a macOS build yourself and put it at bin/$name,"
  echo "or set FFMPEG_URL / FFPROBE_URL to a working zip URL."
  return 1
}

if need ffmpeg;  then fetch_zip_tool ffmpeg  "${FFMPEG_URLS[@]}";  else echo "[skip] bin/ffmpeg already exists";  fi
if need ffprobe; then fetch_zip_tool ffprobe "${FFPROBE_URLS[@]}"; else echo "[skip] bin/ffprobe already exists"; fi

chmod +x bin/yt-dlp bin/deno bin/ffmpeg bin/ffprobe
# Files fetched with curl are not quarantined, but clear the flag in case they came from a browser.
xattr -dr com.apple.quarantine bin 2>/dev/null || true

echo
echo "---- installed ----"
bin/yt-dlp --version
bin/deno --version | head -n 1
bin/ffmpeg -version | head -n 1
bin/ffprobe -version | head -n 1
echo
echo "ffmpeg architecture: $(lipo -archs bin/ffmpeg 2>/dev/null || file -b bin/ffmpeg)"
echo "Done. Tools are in \"$(pwd)/bin\"."
