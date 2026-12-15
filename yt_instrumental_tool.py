"""YouTube Instrumental
Paste a YouTube link -> Search shows a preview -> Start:
yt-dlp downloads it -> audio-separator (UVR MDX-Net model, bundled) removes the vocals
-> the instrumental is muxed back into the video (video stream copied).
Fully self-contained: yt-dlp, ffmpeg/ffprobe, the model and (optionally) deno are
bundled by PyInstaller (see build_windows.bat and build_mac.sh). Runs on Windows and macOS.
The button at the top right switches the interface between English and Chinese
(the choice is remembered). The "Show log" button at the bottom expands a live log
of every command being run.
"""
import base64
import json
import logging
import multiprocessing
import os
import queue
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import urllib.request
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

# A --windowed PyInstaller app has no console, so sys.stdout/stderr are None and anything
# that prints to them (tqdm, logging, onnxruntime wrappers) can crash. Give them a sink.
for _name in ("stdout", "stderr"):
    if getattr(sys, _name) is None:
        setattr(sys, _name, open(os.devnull, "w", encoding="utf-8"))

IS_WIN = sys.platform == "win32"
IS_MAC = sys.platform == "darwin"
EXE = ".exe" if IS_WIN else ""          # executable suffix


def exe(name):
    return name + EXE


MODEL_FILE = "UVR-MDX-NET-Inst_HQ_5.onnx"   # file name of the .onnx you put in models/
VIDEO_EXTS = {".mp4", ".mkv", ".webm", ".mov"}
TOTAL_STEPS = 3
THUMB_WIDTH = 320
WIN_W = 560
BASE_H = 620            # window height with the log collapsed
LOG_H = 230             # extra height added when the log is expanded
MAX_LOG_LINES = 5000    # oldest log lines are dropped beyond this



def _config_root():
    if IS_WIN:
        return Path(os.environ.get("APPDATA", Path.home()))
    if IS_MAC:
        return Path.home() / "Library" / "Application Support"
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))


CONFIG = _config_root() / "YouTubeInstrumental" / "config.json"
UI_FONT = "Segoe UI" if IS_WIN else ("Helvetica Neue" if IS_MAC else "DejaVu Sans")
MONO_FONT = "Consolas" if IS_WIN else ("Menlo" if IS_MAC else "DejaVu Sans Mono")
FILE_MANAGER = {"en": "Explorer" if IS_WIN else ("Finder" if IS_MAC else "your file manager"),
                "zh": "资源管理器" if IS_WIN else ("访达" if IS_MAC else "文件管理器")}
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


# ---------- config / paths ----------
def load_cfg():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except Exception:
        return {}


def set_cfg(key, value):
    cfg = load_cfg()
    cfg[key] = value
    try:
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(json.dumps(cfg), encoding="utf-8")
    except Exception:
        pass


def app_dir():
    if getattr(sys, "frozen", False):
        return Path(sys.executable).parent
    return Path(__file__).resolve().parent


def resource_dir():
    """Where PyInstaller unpacks bundled files (the script folder when not packaged)."""
    return Path(getattr(sys, "_MEIPASS", app_dir()))


def models_dir():
    """Writable models folder. The bundled model is copied here on first run, because
    audio-separator also caches small config files next to the model and the install
    folder may be read-only."""
    dst = CONFIG.parent / "models"
    dst.mkdir(parents=True, exist_ok=True)
    src = resource_dir() / "models"
    if src.is_dir():
        for f in src.iterdir():
            if f.is_file() and not (dst / f.name).exists():
                shutil.copy2(f, dst / f.name)
    return dst


def deno_args():
    d = find_deno()
    return ["--js-runtimes", f"deno:{d}"] if d else []


def documents_dir():
    """Real Documents folder (works when OneDrive redirects it)."""
    if IS_WIN:
        try:
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf)  # CSIDL_PERSONAL
            if buf.value:
                return Path(buf.value)
        except Exception:
            pass
    return Path.home() / "Documents"


def reveal_file(path):
    """Show a file in Explorer (Windows) or Finder (macOS)."""
    path = str(path)
    if IS_WIN:
        subprocess.Popen(["explorer", "/select,", path])
    elif IS_MAC:
        subprocess.Popen(["open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", str(Path(path).parent)])


def ssl_context():
    """python.org builds of Python on macOS ship without root certificates, so prefer certifi's."""
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


# ---------- language (EN / 中文) ----------
STRINGS = {
    "en": {
        "title": "YouTube Instrumental",
        "lang_switch": "中文",   # the button shows the language you will switch TO
        "link_label": "YouTube link:",
        "search": "Search",
        "preview": "Preview",
        "preview_placeholder": "No video yet. Paste a link and press Search.",
        "preview_searching": "Searching...",
        "preview_notfound": "Video not found or unavailable.",
        "live": "Live stream",
        "save_to": "Save to:",
        "change": "Change...",
        "log_show": "Show log \u25b8",
        "log_hide": "Hide log \u25be",
        "start": "Start",
        "deno_note": "Note: Deno isn't installed. YouTube downloads may fail without it.",
        # status line
        "status_paste": "Paste a YouTube link and press Search.",
        "status_looking": "Looking up the video...",
        "status_found": "Video found. Press Start to remove the vocals.",
        "status_error": "Something went wrong.",
        "status_done": "Step {step}/{total}: Done - {name}",
        "step_fmt": "Step {step}/{total}: {text}",
        "step_starting": "Starting",
        "step_download": "Downloading video from YouTube",
        "step_uvr": "Removing vocals with UVR (can take a few minutes)",
        "step_mux": "Putting the instrumental back into the video",
        # dialogs
        "dlg_link_needed_title": "Link needed",
        "dlg_link_needed_msg": "Please paste a full link starting with https://",
        "dlg_search_first_title": "Search first",
        "dlg_search_first_msg": "Press Search and check the preview first.",
        "dlg_error": "Error",
        "dlg_done": "Done",
        "dlg_done_msg": "Saved:\n{path}\n\nShow it in {fm}?",
        "dlg_ffmpeg_title": "FFmpeg not found",
        "dlg_ffmpeg_msg": "Couldn't find ffmpeg{exe} (it should be bundled with the app).",
        "dlg_find_uvr_title": "Find UVR",
        "dlg_find_uvr_msg": "Couldn't find UVR_CLI{exe} automatically.\n"
                            "Please select it (it's in UVR's install folder).",
        "pick_uvr": "Select UVR_CLI{exe}",
        "dlg_find_ytdlp_title": "Find yt-dlp",
        "dlg_find_ytdlp_msg": "Couldn't find yt-dlp{exe}.\nDownload it from "
                              "github.com/yt-dlp/yt-dlp/releases, then select it here.",
        "pick_ytdlp": "Select yt-dlp{exe}",
        "pick_folder": "Choose output folder",
        # errors
        "err_cmd_failed": "{name} failed (exit code {code}):\n{tail}",
        "err_read_details": "Couldn't read the video details.",
        "err_no_video": "yt-dlp finished but no video file was found.",
        "err_no_instrumental": "UVR finished but no instrumental file was found.",
        "err_not_found": "Couldn't find that video.",
    },
    "zh": {
        "title": "YouTube 伴奏提取",
        "lang_switch": "EN",
        "link_label": "YouTube 链接：",
        "search": "搜索",
        "preview": "预览",
        "preview_placeholder": "还没有视频。请粘贴链接并点击“搜索”。",
        "preview_searching": "正在搜索...",
        "preview_notfound": "未找到视频，或该视频不可用。",
        "live": "直播",
        "save_to": "保存到：",
        "change": "更改...",
        "log_show": "显示日志 \u25b8",
        "log_hide": "隐藏日志 \u25be",
        "start": "开始",
        "deno_note": "注意：未安装 Deno，没有它 YouTube 下载可能会失败。",
        # status line
        "status_paste": "请粘贴 YouTube 链接并点击“搜索”。",
        "status_looking": "正在查找视频...",
        "status_found": "已找到视频。点击“开始”去除人声。",
        "status_error": "出错了。",
        "status_done": "步骤 {step}/{total}：完成 - {name}",
        "step_fmt": "步骤 {step}/{total}：{text}",
        "step_starting": "正在启动",
        "step_download": "正在从 YouTube 下载视频",
        "step_uvr": "正在用 UVR 去除人声（可能需要几分钟）",
        "step_mux": "正在把伴奏合并回视频",
        # dialogs
        "dlg_link_needed_title": "需要链接",
        "dlg_link_needed_msg": "请粘贴以 https:// 开头的完整链接。",
        "dlg_search_first_title": "请先搜索",
        "dlg_search_first_msg": "请先点击“搜索”并确认预览。",
        "dlg_error": "错误",
        "dlg_done": "完成",
        "dlg_done_msg": "已保存：\n{path}\n\n在{fm}中显示？",
        "dlg_ffmpeg_title": "未找到 FFmpeg",
        "dlg_ffmpeg_msg": "找不到 ffmpeg{exe}（它应该已打包在应用中）。",
        "dlg_find_uvr_title": "查找 UVR",
        "dlg_find_uvr_msg": "无法自动找到 UVR_CLI{exe}。\n"
                            "请手动选择它（位于 UVR 的安装文件夹中）。",
        "pick_uvr": "选择 UVR_CLI{exe}",
        "dlg_find_ytdlp_title": "查找 yt-dlp",
        "dlg_find_ytdlp_msg": "找不到 yt-dlp{exe}。\n请从 "
                              "github.com/yt-dlp/yt-dlp/releases 下载，然后在此选择它。",
        "pick_ytdlp": "选择 yt-dlp{exe}",
        "pick_folder": "选择输出文件夹",
        # errors
        "err_cmd_failed": "{name} 运行失败（退出代码 {code}）：\n{tail}",
        "err_read_details": "无法读取视频详情。",
        "err_no_video": "yt-dlp 已完成，但没有找到视频文件。",
        "err_no_instrumental": "UVR 已完成，但没有找到伴奏文件。",
        "err_not_found": "找不到该视频。",
    },
}

LANG = load_cfg().get("lang")
if LANG not in STRINGS:
    LANG = "en"


def tr(key, **kw):
    """Look up a UI string in the current language (falls back to English)."""
    text = STRINGS.get(LANG, {}).get(key) or STRINGS["en"][key]
    return text.format(exe=EXE, fm=FILE_MANAGER.get(LANG, FILE_MANAGER["en"]), **kw)


class AppError(RuntimeError):
    """An error whose message is translated at the moment it is displayed."""

    def __init__(self, key, **kw):
        super().__init__(key)
        self.key = key
        self.kw = kw

    def __str__(self):
        return tr(self.key, **self.kw)


# ---------- locating tools ----------

def bin_dirs():
    """Folders that may hold tools. The folder next to the app and the per-user folder come
    first, so you can drop in an updated yt-dlp without rebuilding (on macOS use
    ~/Library/Application Support/YouTubeInstrumental/bin); the bundled copy is the fallback."""
    return [app_dir() / "bin", CONFIG.parent / "bin", resource_dir() / "bin"]


def find_tool(name):
    """Look for e.g. exe('yt-dlp') in the bin folders, then on PATH."""
    for d in bin_dirs():
        p = d / name
        if p.is_file():
            if not IS_WIN and not os.access(p, os.X_OK):
                try:
                    p.chmod(p.stat().st_mode | 0o111)   # bundled files can lose the x bit
                except OSError:
                    pass
            return str(p)
    return shutil.which(Path(name).stem)


def find_deno():
    return find_tool(exe("deno"))


def find_ytdlp():
    c = load_cfg().get("yt_dlp")
    if c and Path(c).is_file():
        return Path(c)
    p = find_tool(exe("yt-dlp"))
    if p:
        return Path(p)
    messagebox.showinfo(tr("dlg_find_ytdlp_title"), tr("dlg_find_ytdlp_msg"))
    p = filedialog.askopenfilename(title=tr("pick_ytdlp"),
                                   filetypes=[("yt-dlp", exe("yt-dlp"))] if IS_WIN else [])
    if p:
        set_cfg("yt_dlp", p)
        return Path(p)
    return None


def find_ffmpeg():
    p = find_tool(exe("ffmpeg"))
    if p and (Path(p).parent / exe("ffprobe")).is_file():
        return p
    return shutil.which("ffmpeg")


# ---------- helpers ----------
LOG_QUEUE = queue.Queue()


def log(text):
    """Add a line to the log panel. Safe to call from any thread."""
    LOG_QUEUE.put(text)


def is_progress(text):
    """Progress-bar style lines (yt-dlp, ffmpeg, tqdm) arrive many times per second."""
    t = text.lstrip()
    return ((t.startswith("[download]") and "%" in t)
            or t.startswith(("frame=", "size="))
            or "%|" in t or "it/s" in t or "s/it" in t)


class QueueLogHandler(logging.Handler):
    """Forwards Python logging records (audio-separator) to the on-screen log."""

    def emit(self, record):
        try:
            text = self.format(record)
            if text and not is_progress(text):
                log(text)
        except Exception:
            pass


def run(cmd, log_stdout=True):
    """Run a command and return its stdout, streaming its output to the log as it arrives."""
    log("$ " + subprocess.list2cmdline([str(c) for c in cmd]))
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                         creationflags=NO_WINDOW)
    out_lines, err_lines = [], []

    def pump(stream, sink, show):
        last_progress = 0.0
        for line in stream:
            sink.append(line)
            text = line.rstrip()
            if not show or not text:
                continue
            if is_progress(text):           # show at most one progress line per second
                now = time.time()
                if now - last_progress < 1.0:
                    continue
                last_progress = now
            log(text)

    threads = [threading.Thread(target=pump, args=(p.stdout, out_lines, log_stdout), daemon=True),
               threading.Thread(target=pump, args=(p.stderr, err_lines, True), daemon=True)]
    for t in threads:
        t.start()
    p.wait()
    for t in threads:
        t.join()
    stdout, stderr = "".join(out_lines), "".join(err_lines)
    if p.returncode != 0:
        log(f"[exit code {p.returncode}]")
        tail = (stderr.strip() or stdout.strip())[-1500:]
        raise AppError("err_cmd_failed", name=Path(cmd[0]).name, code=p.returncode, tail=tail)
    return stdout


def short_error(err):
    # our own messages are already short and translated
    if isinstance(err, AppError) and err.key != "err_cmd_failed":
        return str(err)
    # for failed commands, pull out yt-dlp's own "ERROR: ..." line (stays in English)
    for line in str(err).splitlines():
        if line.strip().startswith("ERROR:"):
            return line.strip()[:220]
    return tr("err_not_found")


def format_duration(sec):
    if not sec:
        return ""
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def unique_path(p):
    if not p.exists():
        return p
    n = 2
    while p.with_name(f"{p.stem}_{n}{p.suffix}").exists():
        n += 1
    return p.with_name(f"{p.stem}_{n}{p.suffix}")


# ---------- search (preview) ----------
def fetch_info(url, ytdlp, ffmpeg):
    """Look the video up and grab a small thumbnail. Raises AppError if not found."""
    out = run([str(ytdlp), "--no-playlist", "--skip-download", "--no-warnings",
               "--encoding", "utf-8", *deno_args(), "--dump-single-json", url],
              log_stdout=False)   # stdout is one huge JSON blob; not useful in the log
    try:
        data = json.loads(out)
    except ValueError:
        raise AppError("err_read_details")
    info = {
        "title": data.get("title") or "Untitled",
        "channel": data.get("uploader") or data.get("channel") or "",
        "duration": data.get("duration"),
        "live": bool(data.get("is_live")),
        "thumb_png": None,
    }
    thumb_url = data.get("thumbnail")
    if thumb_url and ffmpeg:
        tmp = tempfile.mkdtemp()
        try:
            raw = Path(tmp) / "thumb_src"
            with urllib.request.urlopen(thumb_url, timeout=15, context=ssl_context()) as r:
                raw.write_bytes(r.read())
            png = Path(tmp) / "thumb.png"
            run([ffmpeg, "-y", "-i", str(raw), "-vf", f"scale={THUMB_WIDTH}:-2", str(png)])
            info["thumb_png"] = png.read_bytes()
        except Exception:
            pass  # a missing thumbnail is not an error
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return info


# ---------- processing ----------
def separate(video, stems, ffmpeg):
    """Remove the vocals in-process with audio-separator; writes the instrumental WAV to `stems`."""
    # Convert video audio track to WAV first so soundfile/audio-separator reads it natively
    wav_in = video.with_name("input_audio.wav")
    run([ffmpeg, "-y", "-i", str(video), "-vn", "-acodec", "pcm_s16le", "-ar", "44100", "-ac", "2", str(wav_in)])

    # audio-separator finds ffmpeg through PATH, so put our copy first
    os.environ["PATH"] = str(Path(ffmpeg).parent) + os.pathsep + os.environ.get("PATH", "")
    from audio_separator.separator import Separator   # imported late: it is slow (torch)

    handler = QueueLogHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logging.getLogger("audio_separator").addHandler(handler)
    try:
        sep = Separator(output_dir=str(stems), output_format="WAV",
                        output_single_stem="Instrumental",
                        model_file_dir=str(models_dir()),
                        log_level=logging.INFO)
        sep.load_model(model_filename=MODEL_FILE)
        sep.separate(str(wav_in))
    finally:
        logging.getLogger("audio_separator").removeHandler(handler)


def process(url, out_dir, ytdlp, ffmpeg, status):
    """`status(step_number, translation_key)` is called as each step begins."""
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        dl = Path(tmp) / "download"
        stems = Path(tmp) / "stems"
        dl.mkdir()
        stems.mkdir()

        status(1, "step_download")
        run([str(ytdlp), "--no-playlist", *(["--windows-filenames"] if IS_WIN else []), *deno_args(),
             "--ffmpeg-location", str(Path(ffmpeg).parent),
             "-f", "bv*[ext=mp4]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b",
             "--merge-output-format", "mp4",
             "-o", str(dl / "%(title).120B.%(ext)s"), url])
        vids = [p for p in dl.iterdir() if p.suffix.lower() in VIDEO_EXTS]
        if not vids:
            raise AppError("err_no_video")
        downloaded = max(vids, key=lambda p: p.stat().st_size)
        title = downloaded.stem
        video = downloaded.with_name("input" + downloaded.suffix)  # plain name for the separator
        downloaded.rename(video)

        status(2, "step_uvr")
        separate(video, stems, ffmpeg)
        found = list(stems.glob("*(Instrumental)*")) or list(stems.glob("*.wav"))
        if not found:
            raise AppError("err_no_instrumental")

        status(3, "step_mux")
        out_video = unique_path(out_dir / f"{title}_instrumental.mp4")
        run([ffmpeg, "-y", "-i", str(video), "-i", str(found[0]),
             "-map", "0:v:0", "-map", "1:a:0",
             "-c:v", "copy", "-c:a", "aac", "-b:a", "320k",
             "-shortest", str(out_video)])
    return out_video


# ---------- GUI ----------
class App:
    def __init__(self, root):
        self.root = root
        root.geometry(f"{WIN_W}x{BASE_H}")
        root.resizable(False, False)

        ico = resource_dir() / "icon.ico"
        if IS_WIN and ico.is_file():     # macOS takes the icon from the .app bundle (.icns)
            root.iconbitmap(default=str(ico))

        self.tools = None          # (ytdlp, ffmpeg) once found
        self.valid_url = None      # set after a successful Search
        self.running = False
        self.searching = False
        self.step = 1
        self.step_key = "step_starting"
        self.step_start = 0.0
        self.thumb_img = None
        # What the preview / status line currently show. They are stored as keys or
        # functions (not finished text) so they can be re-translated when the language flips.
        self.preview_msg = "preview_placeholder"   # translation key, or None while showing a video
        self.preview_info = None
        self.status_fn = lambda: tr("status_paste")
        self.log_open = False

        self.url = tk.StringVar()
        self.out_dir = tk.StringVar(
            value=load_cfg().get("out_dir") or str(documents_dir() / "Instrumental"))
        self.status = tk.StringVar()

        # link label + language toggle
        top = ttk.Frame(root)
        top.pack(fill="x", padx=16, pady=(16, 2))
        self.link_label = ttk.Label(top)
        self.link_label.pack(side="left")
        self.lang_btn = ttk.Button(top, width=6, command=self.toggle_language)
        self.lang_btn.pack(side="right")

        # link + search
        row1 = ttk.Frame(root)
        row1.pack(fill="x", padx=16)
        self.entry = ttk.Entry(row1, textvariable=self.url)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda e: self.search())
        self.search_btn = ttk.Button(row1, command=self.search)
        self.search_btn.pack(side="left", padx=(8, 0))
        self.url.trace_add("write", self.on_url_change)

        # preview
        self.preview_box = ttk.LabelFrame(root)
        self.preview_box.pack(fill="x", padx=16, pady=(14, 4))
        self.thumb_label = ttk.Label(self.preview_box)
        self.thumb_label.pack(pady=(8, 4))
        self.title_label = ttk.Label(self.preview_box, wraplength=500, justify="center",
                                     font=(UI_FONT, 11 if IS_MAC else 10, "bold"))
        self.title_label.pack(padx=8)
        self.meta_label = ttk.Label(self.preview_box, wraplength=500, justify="center")
        self.meta_label.pack(padx=8, pady=(2, 10))

        # output folder
        self.save_label = ttk.Label(root)
        self.save_label.pack(anchor="w", padx=16, pady=(10, 2))
        row2 = ttk.Frame(root)
        row2.pack(fill="x", padx=16)
        ttk.Entry(row2, textvariable=self.out_dir, state="readonly").pack(
            side="left", fill="x", expand=True)
        self.folder_btn = ttk.Button(row2, command=self.pick_folder)
        self.folder_btn.pack(side="left", padx=(8, 0))

        # start + progress
        self.start_btn = ttk.Button(root, command=self.start)
        self.start_btn.pack(pady=(16, 8), ipadx=16, ipady=3)
        self.start_btn.state(["disabled"])
        ttk.Label(root, textvariable=self.status, wraplength=520,
                  justify="center").pack(padx=16)
        self.bar = ttk.Progressbar(root, mode="determinate", maximum=TOTAL_STEPS, length=420)
        self.bar.pack(pady=10)

        self.deno_label = None
        if not find_deno():
            self.deno_label = ttk.Label(root, foreground="#a15c00", wraplength=500,
                                        justify="center")
            self.deno_label.pack(padx=16)

        # optional command log (collapsed by default)
        self.log_btn = ttk.Button(root, command=self.toggle_log)
        self.log_btn.pack(anchor="w", padx=16, pady=(6, 4))
        self.log_frame = ttk.Frame(root)
        self.log_text = tk.Text(self.log_frame, height=8, wrap="char", state="disabled",
                                font=(MONO_FONT, 10 if IS_MAC else 9), background="#1e1e1e",
                                foreground="#d4d4d4", borderwidth=0)
        scroll = ttk.Scrollbar(self.log_frame, orient="vertical", command=self.log_text.yview)
        self.log_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)
        self.drain_log()

        self.apply_language()

    # ----- language -----
    def apply_language(self):
        """Set the text of every widget in the current language."""
        self.root.title(tr("title"))
        self.lang_btn.configure(text=tr("lang_switch"))
        self.link_label.configure(text=tr("link_label"))
        self.search_btn.configure(text=tr("search"))
        self.preview_box.configure(text=tr("preview"))
        self.save_label.configure(text=tr("save_to"))
        self.folder_btn.configure(text=tr("change"))
        self.start_btn.configure(text=tr("start"))
        self.log_btn.configure(text=tr("log_hide" if self.log_open else "log_show"))
        if self.deno_label:
            self.deno_label.configure(text=tr("deno_note"))
        self.render_preview_text()
        self.render_status()

    def toggle_language(self):
        global LANG
        LANG = "zh" if LANG == "en" else "en"
        set_cfg("lang", LANG)
        self.apply_language()

    # ----- command log -----
    def toggle_log(self):
        self.log_open = not self.log_open
        if self.log_open:
            self.root.geometry(f"{WIN_W}x{BASE_H + LOG_H}")
            self.log_frame.pack(fill="both", expand=True, padx=16, pady=(0, 12))
            self.log_text.see("end")
        else:
            self.log_frame.pack_forget()
            self.root.geometry(f"{WIN_W}x{BASE_H}")
        self.log_btn.configure(text=tr("log_hide" if self.log_open else "log_show"))

    def drain_log(self):
        """Move queued log lines into the text box (runs every 150 ms, even while collapsed)."""
        lines = []
        try:
            while True:
                lines.append(LOG_QUEUE.get_nowait())
        except queue.Empty:
            pass
        if lines:
            at_bottom = self.log_text.yview()[1] >= 0.999   # don't yank the view if scrolled up
            self.log_text.configure(state="normal")
            self.log_text.insert("end", "\n".join(lines) + "\n")
            extra = int(self.log_text.index("end-1c").split(".")[0]) - MAX_LOG_LINES
            if extra > 0:
                self.log_text.delete("1.0", f"{extra + 1}.0")
            self.log_text.configure(state="disabled")
            if at_bottom:
                self.log_text.see("end")
        self.root.after(150, self.drain_log)

    # ----- status line -----
    def set_status(self, fn):
        self.status_fn = fn
        self.render_status()

    def render_status(self):
        self.status.set(self.status_fn())

    def running_text(self):
        secs = int(time.time() - self.step_start)
        label = tr("step_fmt", step=self.step, total=TOTAL_STEPS, text=tr(self.step_key))
        return f"{label}... ({secs // 60}:{secs % 60:02d})"

    # ----- preview helpers -----
    def render_preview_text(self):
        info = self.preview_info
        if info:
            length = tr("live") if info["live"] else format_duration(info["duration"])
            bits = [info["channel"], length]
            self.meta_label.configure(text="   |   ".join(b for b in bits if b))
        else:
            self.meta_label.configure(text=tr(self.preview_msg))

    def show_preview_message(self, key):
        self.preview_msg = key
        self.preview_info = None
        self.thumb_img = None
        self.thumb_label.configure(image="")
        self.title_label.configure(text="")
        self.render_preview_text()

    def show_preview(self, info):
        self.preview_msg = None
        self.preview_info = info
        if info["thumb_png"]:
            self.thumb_img = tk.PhotoImage(data=base64.b64encode(info["thumb_png"]))
            self.thumb_label.configure(image=self.thumb_img)
        else:
            self.thumb_img = None
            self.thumb_label.configure(image="")
        self.title_label.configure(text=info["title"])
        self.render_preview_text()

    def on_url_change(self, *_):
        if self.running:
            return
        self.valid_url = None
        self.start_btn.state(["disabled"])
        self.show_preview_message("preview_placeholder")
        self.set_status(lambda: tr("status_paste"))

    # ----- tools -----
    def get_tools(self):
        if self.tools and all(Path(str(t)).is_file() for t in self.tools):
            return self.tools
        ytdlp = find_ytdlp()
        if not ytdlp:
            return None
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            messagebox.showerror(tr("dlg_ffmpeg_title"), tr("dlg_ffmpeg_msg"))
            return None
        self.tools = (ytdlp, ffmpeg)
        return self.tools

    def pick_folder(self):
        start = self.out_dir.get()
        d = filedialog.askdirectory(
            title=tr("pick_folder"),
            initialdir=start if Path(start).exists() else str(documents_dir()))
        if d:
            self.out_dir.set(str(Path(d)))
            set_cfg("out_dir", self.out_dir.get())

    # ----- search -----
    def search(self):
        if self.running or self.searching:
            return
        url = self.url.get().strip()
        if not url.lower().startswith(("http://", "https://")):
            messagebox.showwarning(tr("dlg_link_needed_title"), tr("dlg_link_needed_msg"))
            return
        tools = self.get_tools()
        if not tools:
            return
        ytdlp, ffmpeg = tools
        self.searching = True
        self.search_btn.state(["disabled"])
        self.start_btn.state(["disabled"])
        self.show_preview_message("preview_searching")
        self.set_status(lambda: tr("status_looking"))
        threading.Thread(target=self.search_work, args=(url, ytdlp, ffmpeg),
                         daemon=True).start()

    def search_work(self, url, ytdlp, ffmpeg):
        try:
            info = fetch_info(url, ytdlp, ffmpeg)
            self.root.after(0, lambda: self.search_done(url, info, None))
        except Exception as e:
            # `e` is deleted when this except block ends, so pass it in as a default arg
            self.root.after(0, lambda e=e: self.search_done(url, None, e))

    def search_done(self, url, info, err):
        self.searching = False
        self.search_btn.state(["!disabled"])
        if url != self.url.get().strip():
            return  # the link was edited while searching; ignore the stale result
        if err:
            self.valid_url = None
            self.show_preview_message("preview_notfound")
            self.set_status(lambda: short_error(err))
            return
        self.valid_url = url
        self.show_preview(info)
        self.set_status(lambda: tr("status_found"))
        self.start_btn.state(["!disabled"])

    # ----- processing -----
    def set_step(self, step, key):
        def apply():
            self.step = step
            self.step_key = key
            self.step_start = time.time()
            self.bar["value"] = step - 1
            log(f"--- {tr('step_fmt', step=step, total=TOTAL_STEPS, text=tr(key))} ---")
            self.render_status()
        self.root.after(0, apply)

    def tick(self):
        """Updates the elapsed time every second so the app never looks frozen."""
        if not self.running:
            return
        self.render_status()
        self.root.after(1000, self.tick)

    def set_controls(self, enabled):
        state = ["!disabled"] if enabled else ["disabled"]
        self.entry.state(state)
        self.search_btn.state(state)
        self.folder_btn.state(state)
        self.start_btn.state(state)

    def start(self):
        if not self.valid_url:
            messagebox.showinfo(tr("dlg_search_first_title"), tr("dlg_search_first_msg"))
            return
        tools = self.get_tools()
        if not tools:
            return
        ytdlp, ffmpeg = tools
        self.set_controls(False)
        self.bar["value"] = 0
        self.step = 1
        self.step_key = "step_starting"
        self.step_start = time.time()
        self.running = True
        self.status_fn = self.running_text
        self.tick()
        out_dir = Path(self.out_dir.get())
        threading.Thread(target=self.work, args=(self.valid_url, out_dir, ytdlp, ffmpeg),
                         daemon=True).start()

    def work(self, url, out_dir, ytdlp, ffmpeg):
        try:
            out = process(url, out_dir, ytdlp, ffmpeg, self.set_step)
            self.root.after(0, lambda: self.done(out, None))
        except Exception as e:
            self.root.after(0, lambda e=e: self.done(None, e))

    def done(self, out, err):
        self.running = False
        self.set_controls(True)
        if err:
            self.set_status(lambda: tr("status_error"))
            messagebox.showerror(tr("dlg_error"), str(err))
        else:
            self.bar["value"] = TOTAL_STEPS
            name = out.name
            log(f"[done] {out}")
            self.set_status(lambda: tr("status_done", step=TOTAL_STEPS,
                                       total=TOTAL_STEPS, name=name))
            if messagebox.askyesno(tr("dlg_done"), tr("dlg_done_msg", path=out)):
                reveal_file(out)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    try:
        import pyi_splash
        pyi_splash.update_text("Loading...")
        pyi_splash.close()
    except (ImportError, KeyError, RuntimeError):
        pass
    root = tk.Tk()
    App(root)
    root.mainloop()
