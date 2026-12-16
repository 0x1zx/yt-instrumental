"""Small OS-specific helpers. Imports nothing else from this package."""

import os
import ssl
import subprocess
import sys
from pathlib import Path

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"

EXE = ".exe" if IS_WIN else ""  # executable suffix
NO_WINDOW = getattr(
    subprocess, "CREATE_NO_WINDOW", 0
)  # hides console windows on Windows

UI_FONT = "Segoe UI" if IS_WIN else ("Helvetica Neue" if IS_MAC else "DejaVu Sans")
MONO_FONT = "Consolas" if IS_WIN else ("Menlo" if IS_MAC else "DejaVu Sans Mono")

# An id, not display text. i18n.py maps it to "Explorer" / "资源管理器" etc.
FILE_MANAGER = "explorer" if IS_WIN else ("finder" if IS_MAC else "files")


def exe(name: str) -> str:
    """'yt-dlp' -> 'yt-dlp.exe' on Windows, unchanged elsewhere."""
    return name + EXE


def ensure_std_streams() -> None:
    """A --windowed PyInstaller app has no console, so sys.stdout/stderr are None and
    anything that prints to them (tqdm, logging, onnxruntime) can crash.
    Call this first thing in main(), before importing audio_separator."""
    for name in ("stdout", "stderr"):
        if getattr(sys, name) is None:
            setattr(sys, name, open(os.devnull, "w", encoding="utf-8"))


def documents_dir() -> Path:
    """Real Documents folder (works when OneDrive redirects it)."""
    if IS_WIN:
        try:
            import ctypes
            from ctypes import wintypes

            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            ctypes.windll.shell32.SHGetFolderPathW(
                None, 5, None, 0, buf
            )  # CSIDL_PERSONAL

            if buf.value:
                return Path(buf.value)
        except Exception:
            pass

    return Path.home() / "Documents"


def reveal_file(path) -> None:
    """Show a file in Explorer (Windows) or Finder (macOS)."""
    path = str(path)
    if IS_WIN:
        subprocess.Popen(["explorer", "/select,", path])
    elif IS_MAC:
        subprocess.Popen(["open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", str(Path(path).parent)])


def ssl_context() -> ssl.SSLContext:
    """python.org builds of Python on macOS ship without root certificates, so prefer certifi's."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()
