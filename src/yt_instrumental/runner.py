"""Running external commands and feeding their output to the on-screen log."""

import queue
import re
import subprocess
import threading
import time
from collections.abc import Callable
from pathlib import Path

from loguru import logger

from .config import CONFIG_DIR
from .errors import AppError
from .platform_utils import NO_WINDOW

LOG_QUEUE: "queue.Queue[str]" = queue.Queue()

PROGRESS_INTERVAL = 1.0
ERROR_TAIL_CHARS = 1500

_PROGRESS_RE = re.compile(
    r"^\s*(\[download\].*%|frame=|size=|(bitrate|total_size|out_time|dup_frames|drop_frames|speed|progress)=)|%\||\d\s*(it/s|s/it)\b"
)


def is_progress(text: str) -> bool:
    return bool(_PROGRESS_RE.search(text))


def setup_logging() -> None:
    """Call once at startup, after ensure_std_streams() and before the GUI is created."""
    logger.remove()
    logger.add(lambda m: LOG_QUEUE.put(str(m).rstrip("\n")), format="{message}")
    try:
        logger.add(
            CONFIG_DIR / "app.log",
            rotation="1 MB",
            retention=3,
            encoding="utf-8",
            format="{time:YYYY-MM-DD HH:mm:ss} | {level: <7} | {message}",
        )
    except OSError:
        pass


def _pump(
    stream,
    sink: list,
    show: bool,
    on_line: Callable[[str], None] | None = None,
) -> None:
    last_progress = 0.0
    for line in stream:
        sink.append(line)
        text = line.rstrip()
        if not text:
            continue
        if on_line:
            on_line(text)
        if not show:
            continue
        if is_progress(text) and "100%" not in text:
            now = time.monotonic()
            if now - last_progress < PROGRESS_INTERVAL:
                continue
            last_progress = now
        logger.info(text)


def run(
    cmd,
    log_stdout: bool = True,
    on_line: Callable[[str], None] | None = None,
) -> str:
    """Run a command, stream its output to the log as it arrives, and return its stdout."""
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
        threads = [
            threading.Thread(
                target=_pump,
                args=(p.stdout, out_lines, log_stdout, on_line),
                daemon=True,
            ),
            threading.Thread(
                target=_pump, args=(p.stderr, err_lines, True, on_line), daemon=True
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
