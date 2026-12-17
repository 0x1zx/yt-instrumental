# YouTube Instrumental

A small desktop app (Windows and macOS) that removes the vocals from a YouTube video and gives you the same video with an instrumental soundtrack.

Paste a link, check the preview, press Start. The app then:

1. downloads the video with **yt-dlp**
2. removes the vocals directly via **ONNX Runtime** (UVR MDX-Net model, using CUDA/CoreML when available or CPU)
3. muxes the instrumental back into the video with **ffmpeg** (the video stream is copied, not re-encoded)

The interface switches between English and Chinese, and a collapsible log panel shows every command being run. Built apps are self-contained: Python, yt-dlp, deno, ffmpeg, the splash screen, and the model are all bundled.

## Requirements

- [uv](https://docs.astral.sh/uv/) (it installs Python 3.12 for you)
- To build the app: run on the OS you are building for (PyInstaller cannot cross-compile)
  - macOS: Apple Silicon or Intel (the app matches the CPU of the Mac that built it)
  - Windows: 64-bit (x64)
  - macOS DMG only: `brew install create-dmg`

## Run from source

```bash
uv sync
uv run packaging/fetch_assets.py     # downloads yt-dlp, deno, ffmpeg, and the model
uv run python -m yt_instrumental
```

## Build

```bash
uv run packaging/build.py                # Windows: dist/*.exe    macOS: dist/*.app
uv run packaging/build.py --dmg          # macOS only: also create a .dmg
uv run packaging/build.py --skip-fetch   # reuse the existing bin/ and models/
```

Output goes to `dist/`:

| Platform | File |
|---|---|
| Windows | `YouTube-Instrumental-Windows-x64.exe` (single file), plus an optional `onedir` folder build when `BUILD_ONEDIR = True` in `app.spec` |
| macOS | `YouTube Instrumental.app`, and with `--dmg` `YouTube-Instrumental-macOS-<arm64\|x64>.dmg` |

The macOS app is ad hoc signed. On other Macs, right-click > Open the first time, or run:

```bash
xattr -dr com.apple.quarantine "/Applications/YouTube Instrumental.app"
```

On Windows, SmartScreen may warn about the unsigned exe (More info > Run anyway).

## Updating tools

Versions and download URLs for yt-dlp, deno, ffmpeg, and the model live in `packaging/tools.toml`. Edit a version there, then:

```bash
uv run packaging/fetch_assets.py --force
```

To use a newer yt-dlp without rebuilding, put it in a `bin` folder next to the app, or in the per-user folder:

- macOS: `~/Library/Application Support/YouTubeInstrumental/bin`
- Windows: `%APPDATA%\YouTubeInstrumental\bin`

## Project layout

```text
src/yt_instrumental/
  __main__.py        entry point and splash screen
  gui.py             tkinter window
  pipeline.py        download -> separate -> mux (no GUI code)
  runner.py          runs commands, logging (loguru)
  tools.py           locates yt-dlp / ffmpeg / deno
  config.py          paths and saved settings
  i18n.py            English / Chinese strings
  errors.py          AppError and short_error
  platform_utils.py  OS-specific helpers
packaging/
  tools.toml         versions and URLs of downloaded tools
  fetch_assets.py    downloads tools and the model
  build.py           builds the app for the current OS
  app.spec           PyInstaller recipe (both platforms)
  launcher.py        PyInstaller entry script
assets/              icons and splash image
bin/, models/        downloaded by fetch_assets.py (gitignored)
```

## Files the app writes

Settings, the copied model, and `app.log` are stored in:

- macOS: `~/Library/Application Support/YouTubeInstrumental/`
- Windows: `%APPDATA%\YouTubeInstrumental\`