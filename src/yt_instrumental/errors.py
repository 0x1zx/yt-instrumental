"""Application errors."""

from .i18n import tr


class AppError(RuntimeError):
    """An error whose message is translated at the moment it is displayed,
    so switching language after the error was raised still works."""

    def __init__(self, key: str, **kw):
        super().__init__(key)
        self.key = key
        self.kw = kw

    def __str__(self) -> str:
        return tr(self.key, **self.kw)


def short_error(err: BaseException) -> str:
    """One-line, display-ready message for the status bar."""
    # our own messages are already short and translated
    if isinstance(err, AppError) and err.key != "err_cmd_failed":
        return str(err)
    # for failed commands, pull out yt-dlp's own "ERROR: ..." line (stays in English)
    for line in str(err).splitlines():
        if line.strip().startswith("ERROR:"):
            return line.strip()[:220]
    return tr("err_not_found")
