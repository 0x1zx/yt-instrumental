"""Entry point: `python -m yt_instrumental`, the `yt-instrumental` command, or the frozen app."""

import os
import tkinter as tk

from .config import Settings, resource_dir
from .i18n import translator
from .platform_utils import IS_WIN, ensure_std_streams
from .runner import setup_logging


def _make_splash(root: tk.Tk):
    win = tk.Toplevel(root)
    win.overrideredirect(True)
    win.attributes("-topmost", True)

    img = None
    png = resource_dir() / "splash.png"
    if not png.is_file():
        png = resource_dir() / "assets" / "splash.png"
    if png.is_file():
        img = tk.PhotoImage(file=str(png))
        if img.width() > 480:
            factor = max(1, img.width() // 420)
            img = img.subsample(factor, factor)

    w = img.width() if img else 360
    h = img.height() if img else 140

    canvas = tk.Canvas(win, width=w, height=h, highlightthickness=0, bd=0)
    canvas.pack(fill="both", expand=True)

    if img:
        canvas.create_image(0, 0, anchor="nw", image=img)
        canvas.image = img  # keep reference so Tk doesn't garbage-collect it

    close_id = canvas.create_text(
        w - 16, 16, text="×", fill="#ffffff", font=("Helvetica", 14, "bold")
    )
    canvas.tag_bind(close_id, "<Button-1>", lambda _e: os._exit(0))

    text_id = canvas.create_text(
        w // 2,
        h - 34,
        text="Starting up...",
        fill="#ffffff",
        font=("Helvetica", 10, "bold"),
    )

    bar_h = 5
    bar_y = h - 16
    pad = 80
    bar_x0 = pad + bar_h // 2
    bar_x1 = w - pad - bar_h // 2
    bar_w = bar_x1 - bar_x0

    canvas.create_line(
        bar_x0, bar_y, bar_x1, bar_y, width=bar_h, capstyle="round", fill="#9e1b2c"
    )
    bar_fill = canvas.create_line(
        bar_x0, bar_y, bar_x0, bar_y, width=bar_h, capstyle="round", fill="#ffffff"
    )

    sw, sh = win.winfo_screenwidth(), win.winfo_screenheight()
    win.geometry(f"{w}x{h}+{(sw - w) // 2}+{(sh - h) // 2}")
    win.update()

    def step(val: int, text: str) -> None:
        if win.winfo_exists():
            pct = max(0, min(100, val)) / 100
            canvas.coords(bar_fill, bar_x0, bar_y, bar_x0 + bar_w * pct, bar_y)
            canvas.itemconfigure(text_id, text=text)
            win.update()

    return win, step


def main() -> None:
    ensure_std_streams()
    setup_logging()

    root = tk.Tk()
    root.withdraw()

    ico = resource_dir() / "icon.ico"
    if IS_WIN and ico.is_file():
        root.iconbitmap(default=str(ico))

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
