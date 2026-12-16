"""Helpers for the PyInstaller splash screen (no-ops outside the frozen Windows build)."""

import itertools
import threading
import time

try:
    import pyi_splash
except ImportError:
    pyi_splash = None

WIDTH = 16  # bar width in characters
_label = "Loading..."
_stop = threading.Event()


def _update(text: str) -> None:
    try:
        if pyi_splash and pyi_splash.is_alive():
            pyi_splash.update_text(text)
    except (RuntimeError, KeyError):
        pass


def _run(seg: int = 4, delay: float = 0.08) -> None:
    span = WIDTH - seg
    for pos in itertools.cycle([*range(span), *range(span, 0, -1)]):
        if _stop.is_set():
            return
        bar = "░" * pos + "█" * seg + "░" * (span - pos)
        # label on the first line (centred over the bar), bar on the second
        _update(f"{_label.center(WIDTH)}\n{bar}")
        time.sleep(delay)


def start(label: str = "Loading...") -> None:
    global _label
    _label = label
    if pyi_splash:
        threading.Thread(target=_run, daemon=True).start()


def set_label(label: str) -> None:
    global _label
    _label = label


def close() -> None:
    _stop.set()
    try:
        if pyi_splash and pyi_splash.is_alive():
            pyi_splash.close()
    except (RuntimeError, KeyError):
        pass
