"""Entry point: `python -m yt_instrumental`, the `yt-instrumental` command, or the frozen app."""

import tkinter as tk

from .config import Settings
from .i18n import translator
from .platform_utils import ensure_std_streams
from .runner import setup_logging


def main() -> None:
    ensure_std_streams()  # 1. must run before torch / audio_separator are imported
    setup_logging()  # 2. sinks must exist before anything logs

    try:  # close the PyInstaller splash screen, if there is one
        import pyi_splash

        pyi_splash.update_text("Loading...")
        pyi_splash.close()
    except (ImportError, KeyError, RuntimeError):
        pass

    from .gui import App  # imported after the stream fix

    settings = Settings()
    translator.lang = settings.lang
    root = tk.Tk()
    App(root, settings)  # 3. the GUI starts draining LOG_QUEUE
    root.mainloop()


if __name__ == "__main__":
    main()
