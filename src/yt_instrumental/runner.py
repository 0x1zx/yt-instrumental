"""Running external commands and feeding their output to the on-screen log."""

import inspect
import logging
import queue
import re
import subprocess
import threading
import time
from pathlib import Path

from loguru import logger

from .config import CONFIG_DIR
from .errors import AppError
from .platform_utils import NO_WINDOW

# Lines waiting to be shown in the log panel. loguru puts, the GUI drains.
LOG_QUEUE: "queue.Queue[str]" = queue.Queue()

PROGRESS_INTERVAL = 1.0  # show at most one progress line per second per stream
ERROR_TAIL_CHARS = 1500  # how much command output goes into an error message

# yt-dlp "[download]  42.0% ...", ffmpeg "frame=..." / "size=...", tqdm "50%|#####" or "3.2it/s"
_PROGRESS_RE = re.compile(r"^\s*(\[download\].*%|frame=|size=)|%\||\d\s*(it/s|s/it)\b")


def is_progress(text: str) -> bool:
    """Progress-bar style lines arrive many times per second and would flood the log."""
    return bool(_PROGRESS_RE.search(text))


def _to_queue(message) -> None:
    """loguru sink: hand each line to the GUI panel (loguru adds a trailing newline)."""
    LOG_QUEUE.put(str(message).rstrip("\n"))


def setup_logging() -> None:
    """Call once at startup, after ensure_std_streams() and before the GUI is created."""
    logger.remove()  # drop loguru's default stderr sink
    logger.add(_to_queue, format="{message}")  # the on-screen "Show log" panel
    try:  # optional file log for bug reports
        logger.add(
            CONFIG_DIR / "app.log",
            rotation="1 MB",
            retention=3,
            encoding="utf-8",
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <7} | {message}",
        )
    except OSError:
        pass  # a read-only profile shouldn't stop the app


class InterceptHandler(logging.Handler):
    """Forwards standard-library logging records (audio-separator) to loguru.
    Progress-bar lines are dropped here, as before."""

    def emit(self, record: logging.LogRecord) -> None:
        try:
            text = record.getMessage()
            if not text or is_progress(text):
                return
            try:
                level = logger.level(record.levelname).name
            except ValueError:
                level = record.levelno
            # Walk out of the logging module so loguru reports the real caller.
            frame, depth = inspect.currentframe(), 0
            while frame and (
                depth == 0 or frame.f_code.co_filename == logging.__file__
            ):
                frame = frame.f_back
                depth += 1
            logger.opt(depth=depth, exception=record.exc_info).log(level, text)
        except Exception:
            pass  # a logging problem must never break the job


def _pump(stream, sink: list, show: bool) -> None:
    """Read `stream` line by line, keep every line in `sink`, log some of them."""
    last_progress = 0.0
    for line in stream:
        sink.append(line)
        text = line.rstrip()
        if not show or not text:
            continue
        if is_progress(text) and "100%" not in text:
            now = time.monotonic()
            if now - last_progress < PROGRESS_INTERVAL:
                continue
            last_progress = now
        logger.info(text)


def run(cmd, log_stdout: bool = True) -> str:
    """Run a command, stream its output to the log as it arrives, and return its stdout.
    Raises AppError("err_cmd_failed") on a non-zero exit code."""
    cmd = [str(c) for c in cmd]
    logger.info("$ " + subprocess.list2cmdline(cmd))
    out_lines: list[str] = []
    err_lines: list[str] = []

    with subprocess.Popen(
        cmd,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        stdin=subprocess.DEVNULL,
        encoding="utf-8",
        errors="replace",
        creationflags=NO_WINDOW,
    ) as p:
        # One thread per pipe: reading them one after the other can deadlock when
        # the unread pipe fills up.
        threads = [
            threading.Thread(
                target=_pump, args=(p.stdout, out_lines, log_stdout), daemon=True
            ),
            threading.Thread(
                target=_pump, args=(p.stderr, err_lines, True), daemon=True
            ),
        ]
        for t in threads:
            t.start()
        code = p.wait()
        for t in threads:
            t.join()

    stdout, stderr = "".join(out_lines), "".join(err_lines)
    if code != 0:
        logger.error(f"[exit code {code}]")
        tail = (stderr.strip() or stdout.strip())[-ERROR_TAIL_CHARS:]
        raise AppError("err_cmd_failed", name=Path(cmd[0]).name, code=code, tail=tail)
    return stdout
