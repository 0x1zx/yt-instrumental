"""The processing pipeline: look a video up, download it, remove the vocals, mux the result.
No GUI code here. Run process() on a worker thread; progress comes back through a callback."""

import json
import logging
import os
import tempfile
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from .config import models_dir
from .errors import AppError
from .platform_utils import IS_WIN, ssl_context
from .runner import InterceptHandler, run
from .tools import deno_args

MODEL_FILE = "UVR-MDX-NET-Inst_HQ_5.onnx"  # file name of the .onnx in models/
VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov"}
TOTAL_STEPS = 3
THUMB_WIDTH = 320

# status(step_number, translation_key), called as each step begins (from the worker thread)
StatusCallback = Callable[[int, str], None]


@dataclass
class VideoInfo:
    title: str
    channel: str
    duration: float | None
    live: bool
    thumb_png: bytes | None = None


def unique_path(p: Path) -> Path:
    """p, or p with _2, _3 ... added before the suffix if it already exists."""
    if not p.exists():
        return p
    n = 2
    while p.with_name(f"{p.stem}_{n}{p.suffix}").exists():
        n += 1
    return p.with_name(f"{p.stem}_{n}{p.suffix}")


# ---------- search (preview) ----------
def _download_thumbnail(thumb_url: str, ffmpeg: Path) -> bytes | None:
    """Fetch the thumbnail and convert it to a small PNG that tkinter can display.
    A missing thumbnail is not an error, so any failure just returns None."""
    try:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            raw = Path(tmp) / "thumb_src"
            with urllib.request.urlopen(
                thumb_url, timeout=15, context=ssl_context()
            ) as r:
                raw.write_bytes(r.read())
            png = Path(tmp) / "thumb.png"
            run([ffmpeg, "-y", "-i", raw, "-vf", f"scale={THUMB_WIDTH}:-2", png])
            return png.read_bytes()
    except Exception:
        return None


def fetch_info(url: str, ytdlp: Path, ffmpeg: Path | None) -> VideoInfo:
    """Look the video up and grab a small thumbnail. Raises AppError if it can't be read."""
    out = run(
        [
            ytdlp,
            "--no-playlist",
            "--skip-download",
            "--no-warnings",
            "--encoding",
            "utf-8",
            *deno_args(),
            "--dump-single-json",
            url,
        ],
        log_stdout=False,
    )  # stdout is one huge JSON blob; not useful in the log
    try:
        data = json.loads(out)
    except ValueError:
        raise AppError("err_read_details") from None

    thumb_url = data.get("thumbnail")
    return VideoInfo(
        title=data.get("title") or "Untitled",
        channel=data.get("uploader") or data.get("channel") or "",
        duration=data.get("duration"),
        live=bool(data.get("is_live")),
        thumb_png=_download_thumbnail(thumb_url, ffmpeg)
        if thumb_url and ffmpeg
        else None,
    )


# ---------- processing ----------
def _prepend_to_path(folder: Path) -> None:
    """audio-separator finds ffmpeg through PATH, so put our copy first."""
    parts = os.environ.get("PATH", "").split(os.pathsep)
    if str(folder) not in parts:
        os.environ["PATH"] = os.pathsep.join([str(folder), *parts])


def separate(video: Path, stems: Path, ffmpeg: Path) -> None:
    """Remove the vocals with audio-separator; writes the instrumental WAV into `stems`."""
    # Convert the audio track to WAV first so audio-separator can read it natively.
    wav_in = video.with_name("input_audio.wav")
    run(
        [
            ffmpeg,
            "-y",
            "-i",
            video,
            "-vn",
            "-acodec",
            "pcm_s16le",
            "-ar",
            "44100",
            "-ac",
            "2",
            wav_in,
        ]
    )

    _prepend_to_path(ffmpeg.parent)
    # Imported late: it is slow (torch). platform_utils.ensure_std_streams() must
    # already have run, or a windowed build can crash while importing it.
    from audio_separator.separator import Separator

    handler = InterceptHandler()
    logger = logging.getLogger("audio_separator")
    logger.addHandler(handler)
    try:
        sep = Separator(
            output_dir=str(stems),
            output_format="WAV",
            output_single_stem="Instrumental",
            model_file_dir=str(models_dir()),
            log_level=logging.INFO,
        )
        sep.load_model(model_filename=MODEL_FILE)
        sep.separate(str(wav_in))
    finally:
        logger.removeHandler(handler)


def process(
    url: str, out_dir: Path, ytdlp: Path, ffmpeg: Path, status: StatusCallback
) -> Path:
    """Download -> remove vocals -> mux. Returns the path of the finished video."""
    out_dir.mkdir(parents=True, exist_ok=True)
    # ignore_cleanup_errors: on Windows a model file can still be locked when we clean up
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        dl = Path(tmp) / "download"
        stems = Path(tmp) / "stems"
        dl.mkdir()
        stems.mkdir()

        status(1, "step_download")
        run(
            [
                ytdlp,
                "--no-playlist",
                *(["--windows-filenames"] if IS_WIN else []),
                *deno_args(),
                "--ffmpeg-location",
                ffmpeg.parent,
                "-f",
                "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
                "--merge-output-format",
                "mp4",
                "-o",
                dl / "%(title).120B.%(ext)s",
                url,
            ]
        )
        vids = [p for p in dl.iterdir() if p.suffix.lower() in VIDEO_EXTS]
        if not vids:
            raise AppError("err_no_video")
        downloaded = max(vids, key=lambda p: p.stat().st_size)
        title = downloaded.stem
        video = downloaded.with_name(
            "input" + downloaded.suffix
        )  # plain name for the separator
        downloaded.rename(video)

        status(2, "step_uvr")
        separate(video, stems, ffmpeg)
        found = list(stems.glob("*(Instrumental)*")) or list(stems.glob("*.wav"))
        if not found:
            raise AppError("err_no_instrumental")

        status(3, "step_mux")
        out_video = unique_path(out_dir / f"{title}_instrumental.mp4")
        run(
            [
                ffmpeg,
                "-y",
                "-i",
                video,
                "-i",
                found[0],
                "-map",
                "0:v:0",
                "-map",
                "1:a:0",
                "-c:v",
                "copy",
                "-c:a",
                "aac",
                "-b:a",
                "320k",
                "-shortest",
                out_video,
            ]
        )
    return out_video
