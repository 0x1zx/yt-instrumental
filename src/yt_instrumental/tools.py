"""Locating the external tools (yt-dlp, ffmpeg, deno). No GUI code here."""

import os
import shutil
from pathlib import Path

from .config import CONFIG_DIR, Settings, app_dir, resource_dir
from .platform_utils import IS_WIN, exe


def bin_dirs() -> list[Path]:
    """Folders that may hold tools, in priority order. The folder next to the app and the
    per-user folder come first, so you can drop in an updated yt-dlp without rebuilding
    (on macOS: ~/Library/Application Support/YouTubeInstrumental/bin).
    The bundled copy is the fallback."""
    return [app_dir() / "bin", CONFIG_DIR / "bin", resource_dir() / "bin"]


def _ensure_executable(p: Path) -> None:
    """Bundled files can lose the x bit (macOS/Linux)."""
    if not IS_WIN and not os.access(p, os.X_OK):
        try:
            p.chmod(p.stat().st_mode | 0o111)
        except OSError:
            pass


def find_tool(name: str) -> Path | None:
    """Look for e.g. exe('yt-dlp') in the bin folders, then on PATH."""
    for d in bin_dirs():
        p = d / name
        if p.is_file():
            _ensure_executable(p)
            return p
    found = shutil.which(Path(name).stem)
    return Path(found) if found else None


def find_deno() -> Path | None:
    return find_tool(exe("deno"))


def find_ytdlp(settings: Settings | None = None) -> Path | None:
    """The path the user picked earlier (if it still exists), else the bundled/PATH copy.
    Returns None when nothing is found; the GUI then asks the user to pick one."""
    if settings and settings.yt_dlp:
        return settings.yt_dlp
    return find_tool(exe("yt-dlp"))


def find_ffmpeg() -> Path | None:
    """Prefer an ffmpeg that has ffprobe next to it (yt-dlp likes to use both),
    otherwise fall back to any ffmpeg on PATH."""
    p = find_tool(exe("ffmpeg"))
    if p and (p.parent / exe("ffprobe")).is_file():
        return p
    found = shutil.which("ffmpeg")
    return Path(found) if found else None


def deno_args() -> list[str]:
    """yt-dlp options that point it at our deno, or nothing if deno is missing."""
    d = find_deno()
    return ["--js-runtimes", f"deno:{d}"] if d else []
