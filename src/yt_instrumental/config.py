"""Where things live (install folders, per-user folders) and the saved user settings."""

import json
import os
import shutil
import sys
from pathlib import Path

from .platform_utils import IS_MAC, IS_WIN, documents_dir

# Same folder name as before, so settings saved by the old version carry over.
APP_DIR_NAME = "YouTubeInstrumental"


def _config_root() -> Path:
    if IS_WIN:
        return Path(os.environ.get("APPDATA", Path.home()))
    if IS_MAC:
        return Path.home() / "Library" / "Application Support"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))


CONFIG_DIR = _config_root() / APP_DIR_NAME
CONFIG_FILE = CONFIG_DIR / "config.json"


# ---------- install layout ----------
def app_dir() -> Path:
    """Folder next to the app (the exe / .app contents), or the project root when running
    from source. In the source tree this file is src/yt_instrumental/config.py,
    so the project root is three levels up."""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parents[2]


def resource_dir() -> Path:
    """Where PyInstaller unpacks bundled files (the project root when not packaged)."""
    return Path(getattr(sys, "_MEIPASS", app_dir()))


def models_dir() -> Path:
    """Writable models folder. The bundled model is copied here on first run, because
    audio-separator also caches small config files next to the model and the install
    folder may be read-only."""
    dst = CONFIG_DIR / "models"
    dst.mkdir(parents=True, exist_ok=True)
    src = resource_dir() / "models"
    if src.is_dir():
        for f in src.iterdir():
            if f.is_file() and not (dst / f.name).exists():
                shutil.copy2(f, dst / f.name)
    return dst


def default_out_dir() -> Path:
    return documents_dir() / "Instrumental"


# ---------- saved settings ----------
class Settings:
    """Small JSON-backed key/value store. Reads the file once, writes on every change.
    Pass a different `path` in tests so they never touch the real config."""

    def __init__(self, path: Path = CONFIG_FILE):
        self.path = path
        try:
            self._data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(self._data, dict):
                self._data = {}
        except Exception:
            self._data = {}

    def get(self, key: str, default=None):
        return self._data.get(key, default)

    def set(self, key: str, value) -> None:
        self._data[key] = value
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(json.dumps(self._data), encoding="utf-8")
        except OSError:
            pass  # a read-only profile shouldn't crash the app; the value just isn't saved

    # Typed accessors for the keys the app uses (names match the old config.json).
    @property
    def lang(self) -> str | None:
        return self.get("lang")

    @lang.setter
    def lang(self, value: str) -> None:
        self.set("lang", value)

    @property
    def out_dir(self) -> Path:
        return Path(self.get("out_dir") or default_out_dir())

    @out_dir.setter
    def out_dir(self, value) -> None:
        self.set("out_dir", str(value))

    @property
    def yt_dlp(self) -> Path | None:
        p = self.get("yt_dlp")
        return Path(p) if p and Path(p).is_file() else None

    @yt_dlp.setter
    def yt_dlp(self, value) -> None:
        self.set("yt_dlp", str(value))
