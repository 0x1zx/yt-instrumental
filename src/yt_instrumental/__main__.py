"""Entry point: `python -m yt_instrumental`, the `yt-instrumental` command, or the frozen app."""

import os
import tkinter as tk
from tkinter import ttk

from .config import Settings
from .i18n import translator
from .platform_utils import ensure_std_streams
from .runner import setup_logging


def _make_splash(root: tk.Tk):
    win = tk.Toplevel(root)
    win.title("YouTube Instrumental")
    win.resizable(False, False)
    win.protocol("WM_DELETE_WINDOW", lambda: os._exit(0))

    w, h = 340, 110
    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")

    label = ttk.Label(win, text="Starting up...", anchor="center")
    label.pack(fill="x", padx=20, pady=(20, 8))
    bar = ttk.Progressbar(
        win, orient="horizontal", length=280, mode="determinate", maximum=100
    )
    bar.pack(padx=20, pady=(0, 16))
    win.update()

    def step(val: int, text: str) -> None:
        if win.winfo_exists():
            bar["value"] = val
            label.configure(text=text)
            win.update()

    return win, step


def main() -> None:
    ensure_std_streams()
    setup_logging()

    root = tk.Tk()
    root.withdraw()
    splash, set_splash = _make_splash(root)
    try:
        set_splash(25, "Loading settings...")
        settings = Settings()
        translator.lang = settings.lang

        set_splash(60, "Loading interface...")
        from .gui import App

        set_splash(90, "Initializing window...")
        App(root, settings)
        set_splash(100, "Ready")
    finally:
        if splash.winfo_exists():
            splash.destroy()

    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
