"""Entry point: `python -m yt_instrumental`, the `yt-instrumental` command, or the frozen app."""

import tkinter as tk

from . import splash
from .config import Settings
from .i18n import translator
from .platform_utils import ensure_std_streams
from .runner import setup_logging


def main() -> None:
    ensure_std_streams()  # 1. must run before torch / audio_separator are imported
    setup_logging()  # 2. sinks must exist before anything logs

    splash.start("Loading...")
    try:
        from .gui import App  # slow imports happen here, splash keeps animating

        settings = Settings()
        translator.lang = settings.lang
        root = tk.Tk()
        App(root, settings)  # 3. the GUI starts draining LOG_QUEUE
        root.update()  # draw the window before the splash vanishes
    finally:
        splash.close()

    root.mainloop()


if __name__ == "__main__":
    main()
