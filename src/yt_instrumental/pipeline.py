"""The processing pipeline: look a video up, download it, remove the vocals, mux the result.
No GUI code here. Run process() on a worker thread; progress comes back through a callback."""

import json
import re
import tempfile
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import onnxruntime as ort
import soundfile as sf
from loguru import logger

from .config import models_dir
from .errors import AppError
from .platform_utils import IS_WIN, ssl_context
from .runner import run
from .tools import deno_args

MODEL_FILE = "UVR-MDX-NET-Inst_HQ_5.onnx"
VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov"}
TOTAL_STEPS = 3
THUMB_WIDTH = 320

_YTDLP_PCT_RE = re.compile(r"\[download\]\s+(\d+(?:\.\d+)?)%")
_FFMPEG_US_RE = re.compile(r"^out_time_us=(\d+)$")

# status(step_number, translation_key, sub_progress_0_to_1), called from worker thread
StatusCallback = Callable[[int, str, float], None]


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
    )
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
def _mdx_separate(
    wav_path: Path,
    model_path: Path,
    out_wav: Path,
    on_progress: Callable[[float], None] | None = None,
) -> None:
    """Run an MDX-Net .onnx model directly via onnxruntime."""
    providers = [
        "CUDAExecutionProvider",
        "CoreMLExecutionProvider",
        "CPUExecutionProvider",
    ]
    active = [p for p in providers if p in ort.get_available_providers()]
    logger.info(f"Running ONNX inference with providers: {active}")

    session = ort.InferenceSession(str(model_path), providers=active)
    inp = session.get_inputs()[0]
    dim_f = int(inp.shape[2]) if isinstance(inp.shape[2], int) else 2560
    dim_t = int(inp.shape[3]) if isinstance(inp.shape[3], int) else 256
    n_fft, hop_length = dim_f * 2, 1024
    window = np.hanning(n_fft + 1)[:-1].astype(np.float32)

    audio, sr = sf.read(str(wav_path), dtype="float32", always_2d=True)
    audio = audio.T  # (2, samples)
    orig_len = audio.shape[1]

    # STFT per stereo channel
    pad = n_fft // 2
    padded = np.pad(audio, ((0, 0), (pad, pad)), mode="reflect")
    frames = np.lib.stride_tricks.sliding_window_view(padded, n_fft, axis=1)[
        :, ::hop_length, :
    ]
    stft = np.transpose(np.fft.rfft(frames * window, axis=-1), (0, 2, 1))[:, :dim_f, :]
    spec_in = np.stack([stft[0].real, stft[0].imag, stft[1].real, stft[1].imag], axis=0)

    # Chunked ONNX inference
    total_frames = spec_in.shape[2]
    step = dim_t // 2
    spec_out = np.zeros_like(spec_in)
    weight = np.zeros((1, 1, total_frames), dtype=np.float32)

    chunks = range(0, total_frames, step)
    total_chunks = max(1, len(chunks))
    for idx, start in enumerate(chunks):
        end = min(start + dim_t, total_frames)
        chunk = spec_in[:, :, start:end]
        if chunk.shape[2] < dim_t:
            chunk = np.pad(chunk, ((0, 0), (0, 0), (0, dim_t - chunk.shape[2])))

        pred = session.run(None, {inp.name: chunk[None, ...].astype(np.float32)})[0][0]
        spec_out[:, :, start:end] += pred[:, :, : end - start]
        weight[:, :, start:end] += 1.0
        if on_progress:
            on_progress((idx + 1) / total_chunks)

    spec_out /= np.maximum(weight, 1e-8)

    # Vectorized overlap-add ISTFT
    out_complex = np.zeros((2, n_fft // 2 + 1, total_frames), dtype=np.complex64)
    out_complex[0, :dim_f, :] = spec_out[0] + 1j * spec_out[1]
    out_complex[1, :dim_f, :] = spec_out[2] + 1j * spec_out[3]

    istft_frames = (
        np.fft.irfft(np.transpose(out_complex, (0, 2, 1)), n=n_fft, axis=-1) * window
    )
    out_len = (total_frames - 1) * hop_length + n_fft
    out_audio = np.zeros((2, out_len), dtype=np.float32)
    win_sum = np.zeros(out_len, dtype=np.float32)

    idx = (np.arange(total_frames)[:, None] * hop_length + np.arange(n_fft)).ravel()
    np.add.at(out_audio, (slice(None), idx), istft_frames.reshape(2, -1))
    np.add.at(win_sum, idx, np.tile(window**2, total_frames))

    out_audio = (out_audio / np.maximum(win_sum, 1e-8))[:, pad : pad + orig_len]
    sf.write(str(out_wav), out_audio.T, sr, subtype="PCM_16")


def separate(
    video: Path,
    stems: Path,
    ffmpeg: Path,
    on_progress: Callable[[float], None] | None = None,
) -> None:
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
    _mdx_separate(
        wav_in,
        models_dir() / MODEL_FILE,
        stems / "output_(Instrumental).wav",
        on_progress=on_progress,
    )


def process(
    url: str,
    out_dir: Path,
    ytdlp: Path,
    ffmpeg: Path,
    status: StatusCallback,
    duration: float | None = None,
) -> Path:
    """Download -> remove vocals -> mux. Returns the path of the finished video."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        dl, stems = Path(tmp) / "download", Path(tmp) / "stems"
        dl.mkdir()
        stems.mkdir()

        # Step 1: Download (0.0 -> 1.0)
        status(1, "step_download", 0.0)
        stream_idx, last_pct = 0, 0.0

        def on_ytdlp_line(line: str) -> None:
            nonlocal stream_idx, last_pct
            if m := _YTDLP_PCT_RE.search(line):
                pct = float(m.group(1))
                if pct < last_pct - 20.0:
                    stream_idx = min(stream_idx + 1, 1)
                last_pct = pct
                frac = (
                    (pct / 100.0) * 0.75
                    if stream_idx == 0
                    else 0.75 + (pct / 100.0) * 0.25
                )
                status(1, "step_download", min(frac, 0.99))

        run(
            [
                ytdlp,
                "--no-playlist",
                "--newline",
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
            ],
            on_line=on_ytdlp_line,
        )
        vids = [p for p in dl.iterdir() if p.suffix.lower() in VIDEO_EXTS]
        if not vids:
            raise AppError("err_no_video")
        downloaded = max(vids, key=lambda p: p.stat().st_size)
        title = downloaded.stem
        video = downloaded.with_name("input" + downloaded.suffix)
        downloaded.rename(video)

        # Step 2: Vocal removal (1.0 -> 2.0)
        status(2, "step_uvr", 0.0)
        separate(video, stems, ffmpeg, on_progress=lambda p: status(2, "step_uvr", p))
        found = list(stems.glob("*(Instrumental)*")) or list(stems.glob("*.wav"))
        if not found:
            raise AppError("err_no_instrumental")

        # Step 3: Mux (2.0 -> 3.0)
        status(3, "step_mux", 0.0)
        total_us = (duration or 0.0) * 1_000_000.0

        def on_ffmpeg_line(line: str) -> None:
            if total_us > 0 and (m := _FFMPEG_US_RE.match(line.strip())):
                status(3, "step_mux", min(int(m.group(1)) / total_us, 0.99))

        out_video = unique_path(out_dir / f"{title}_instrumental.mp4")
        run(
            [
                ffmpeg,
                "-y",
                "-progress",
                "pipe:1",
                "-nostats",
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
            ],
            log_stdout=False,
            on_line=on_ffmpeg_line,
        )
    return out_video
