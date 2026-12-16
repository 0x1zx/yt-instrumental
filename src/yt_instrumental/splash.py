"""Helpers for the PyInstaller splash screen (no-ops outside the frozen build).

In a onefile build the PyInstaller bootloader writes the name of every file it
unpacks onto the splash text. To keep the splash clean, the .spec calls
`patch_pyinstaller_template()` so the splash script ignores any text that does
not start with MARK, and everything sent from here is tagged with it.
"""

import itertools
import threading
import time

try:
    import pyi_splash
except ImportError:
    pyi_splash = None

MARK = "@@"  # prefix of every text this module sends to the splash
WIDTH = 16  # bar width in characters
SEG = 4  # length of the moving block
_label = "Loading..."
_stop = threading.Event()


def frame(label: str, pos: int = 0) -> str:
    """One splash frame: label centred over the bar, bar with its block at `pos`."""
    bar = "░" * pos + "█" * SEG + "░" * (WIDTH - SEG - pos)
    return f"{label.center(WIDTH)}\n{bar}"


def _update(text: str) -> None:
    try:
        if pyi_splash and pyi_splash.is_alive():
            pyi_splash.update_text(MARK + text)
    except (RuntimeError, KeyError, ConnectionError):
        pass


def _run(delay: float = 0.08) -> None:
    span = WIDTH - SEG
    for pos in itertools.cycle([*range(span), *range(span, 0, -1)]):
        if _stop.is_set():
            return
        _update(frame(_label, pos))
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
    except (RuntimeError, KeyError, ConnectionError):
        pass


def patch_pyinstaller_template() -> None:
    """BUILD TIME ONLY (called from the .spec, before Splash(...) is created).

    Makes the splash script show only text that starts with MARK, so the file
    names the onefile bootloader writes are ignored. Does nothing at runtime.
    """
    from PyInstaller.building import splash_templates  # only exists at build time

    old = "    $canvas itemconfigure $tag -text $var\n"
    new = (
        f'    if {{[string range $var 0 {len(MARK) - 1}] eq "{MARK}"}} {{\n'
        f"        $canvas itemconfigure $tag -text [string range $var {len(MARK)} end]\n"
        "    }\n"
    )
    src = splash_templates.image_script
    if new in src:  # already patched
        return
    if old not in src:
        raise RuntimeError("PyInstaller's splash template changed; update splash.py")
    splash_templates.image_script = src.replace(old, new)
