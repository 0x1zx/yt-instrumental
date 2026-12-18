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

## Troubleshooting

### "Sign in to confirm you're not a bot"

Sometimes YouTube refuses to give the video to the app and shows an error like this in the log:

```text
ERROR: [youtube] ...: Sign in to confirm you're not a bot. Use --cookies-from-browser or --cookies for the authentication.
```

This is YouTube's own check, not a bug in the app. It is more likely on VPNs, shared or public networks, and after many quick attempts in a row. Most people never see it.

**Try these first:**

1. Turn off any VPN or proxy and try again.
2. Wait a few minutes and try again.
3. Try a different video.

**If it keeps happening, let the app use your YouTube login.** The app uses yt-dlp, which can read a login session from your browser. You set this up once, and no app changes are needed. Use option A if you have Firefox, option B for Chrome or Edge, and option C if those do not work.

First create yt-dlp's settings file. The app picks it up automatically.

- **Windows:** open PowerShell and run:
  ```powershell
  mkdir $env:APPDATA\yt-dlp
  notepad $env:APPDATA\yt-dlp\config.txt
  ```
  Click **Yes** when Notepad asks to create the file.
- **macOS:** open Terminal and run:
  ```bash
  mkdir -p ~/.config/yt-dlp
  touch ~/.config/yt-dlp/config
  open -e ~/.config/yt-dlp/config
  ```

Then put **one** of these lines in the file and save it.

**A. Firefox (easiest).** Sign in to YouTube in Firefox and stay signed in, then add:

```text
--cookies-from-browser firefox
```

Nothing needs to be exported, and it stays up to date as long as you remain signed in in Firefox. On the newest macOS versions, the system may stop other apps from reading browser data. If that happens, use option C.

**B. Chrome or Edge.** Sign in to YouTube in the browser, **quit it completely** (including its icon in the Windows system tray), then add:

```text
--cookies-from-browser chrome
```

Use `edge` instead of `chrome` for Microsoft Edge. This works on some setups but not all. On Windows, Chrome 127 and later encrypts its cookies in a way other programs often cannot read, so you may keep getting the same error. On macOS you may be asked to allow Keychain access. If it does not work, use Firefox or option C.

**C. A cookies file (any browser).**

1. In your browser, open a **private/incognito window** and sign in to YouTube. Do not use a normal window: YouTube refreshes its cookies there and the exported ones stop working quickly.
2. In that same tab, go to `https://www.youtube.com/robots.txt`.
3. With a cookie-export extension, export the cookies for this site as a `cookies.txt` file. yt-dlp recommends **Get cookies.txt LOCALLY** (Chrome) and **cookies.txt** (Firefox). Only install extensions you trust. The extension must be allowed in private windows.
4. Close the private window.
5. Save the file somewhere simple, then add this line to the settings file (use your real path):

   ```text
   --cookies "C:\Users\you\Documents\yt-cookies.txt"
   ```

   On macOS, for example: `--cookies "/Users/you/Documents/yt-cookies.txt"`

The first line of the file must be `# Netscape HTTP Cookie File` or `# HTTP Cookie File`. If you later get the error again, export a fresh file.

**Good to know:**

- ⚠️ Using your account with tools like yt-dlp can get that account flagged or banned by YouTube. Consider using a separate Google account.
- To undo, delete the settings file (`config.txt` on Windows, `config` on macOS).
- The settings file applies to every yt-dlp run on that computer, not only this app.

More details: [yt-dlp: how do I pass cookies](https://github.com/yt-dlp/yt-dlp/wiki/FAQ#how-do-i-pass-cookies-to-yt-dlp) and [exporting YouTube cookies](https://github.com/yt-dlp/yt-dlp/wiki/Extractors#exporting-youtube-cookies).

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