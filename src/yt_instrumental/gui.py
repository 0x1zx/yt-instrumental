"""The tkinter window. All the work happens in pipeline.py; this only shows it."""

import base64
import queue
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from loguru import logger

from .config import Settings, resource_dir
from .errors import short_error
from .i18n import tr, translator
from .pipeline import TOTAL_STEPS, VideoInfo, fetch_info, process
from .platform_utils import IS_MAC, IS_WIN, MONO_FONT, UI_FONT, exe, reveal_file
from .runner import LOG_QUEUE
from .tools import find_deno, find_ffmpeg, find_ytdlp

WIN_W = 560
SCREEN_MARGIN = 120  # px kept free for the title bar + taskbar
MIN_H = 320  # smallest window height; content scrolls below this
LOG_H = 230  # extra height added when the log is expanded
MAX_LOG_LINES = 5000  # oldest log lines are dropped beyond this


def format_duration(sec) -> str:
    if not sec:
        return ""
    sec = int(sec)
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


class App:
    def __init__(self, root: tk.Tk, settings: Settings):
        self.root = root
        self.settings = settings
        root.resizable(True, True)  # size is set by fit_window() once the widgets exist

        ico = resource_dir() / "icon.ico"
        if (
            IS_WIN and ico.is_file()
        ):  # macOS takes the icon from the .app bundle (.icns)
            root.iconbitmap(default=str(ico))

        self.tools = None  # (ytdlp, ffmpeg) once found
        self.valid_url = None  # set after a successful Search
        self.running = False
        self.searching = False
        self.step = 1
        self.step_key = "step_starting"
        self.step_start = 0.0
        self.thumb_img = None
        # Stored as keys or functions (not finished text) so they re-translate when the language flips.
        self.preview_msg = (
            "preview_placeholder"  # translation key, or None while showing a video
        )
        self.preview_info: VideoInfo | None = None
        self.status_fn = lambda: tr("status_paste")
        self.log_open = False

        self.url = tk.StringVar()
        self.out_dir = tk.StringVar(value=str(settings.out_dir))
        self.status = tk.StringVar()

        body = self.make_scrollable(root)  # all widgets live in this scrollable frame

        # link label + language toggle
        top = ttk.Frame(body)
        top.pack(fill="x", padx=16, pady=(16, 2))
        self.link_label = ttk.Label(top)
        self.link_label.pack(side="left")
        self.lang_btn = ttk.Button(top, width=6, command=self.toggle_language)
        self.lang_btn.pack(side="right")

        # link + search
        row1 = ttk.Frame(body)
        row1.pack(fill="x", padx=16)
        self.entry = ttk.Entry(row1, textvariable=self.url)
        self.entry.pack(side="left", fill="x", expand=True)
        self.entry.bind("<Return>", lambda e: self.search())
        self.search_btn = ttk.Button(row1, command=self.search)
        self.search_btn.pack(side="left", padx=(8, 0))
        self.url.trace_add("write", self.on_url_change)

        # preview
        self.preview_box = ttk.LabelFrame(body)
        self.preview_box.pack(fill="x", padx=16, pady=(14, 4))
        self.thumb_label = ttk.Label(self.preview_box)
        self.thumb_label.pack(pady=(8, 4))
        self.title_label = ttk.Label(
            self.preview_box,
            wraplength=500,
            justify="center",
            font=(UI_FONT, 11 if IS_MAC else 10, "bold"),
        )
        self.title_label.pack(padx=8)
        self.meta_label = ttk.Label(self.preview_box, wraplength=500, justify="center")
        self.meta_label.pack(padx=8, pady=(2, 10))

        # output folder
        self.save_label = ttk.Label(body)
        self.save_label.pack(anchor="w", padx=16, pady=(10, 2))
        row2 = ttk.Frame(body)
        row2.pack(fill="x", padx=16)
        ttk.Entry(row2, textvariable=self.out_dir, state="readonly").pack(
            side="left", fill="x", expand=True
        )
        self.folder_btn = ttk.Button(row2, command=self.pick_folder)
        self.folder_btn.pack(side="left", padx=(8, 0))

        # start + progress
        self.start_btn = ttk.Button(body, command=self.start)
        self.start_btn.pack(pady=(16, 8), ipadx=16, ipady=3)
        self.start_btn.state(["disabled"])
        self.status_label = ttk.Label(
            body, textvariable=self.status, wraplength=520, justify="center"
        )
        self.status_label.pack(padx=16)
        self.bar = ttk.Progressbar(body, mode="determinate", maximum=TOTAL_STEPS)
        self.bar.pack(pady=10, padx=16, fill="x")

        self.deno_label = None
        if not find_deno():
            self.deno_label = ttk.Label(
                body, foreground="#a15c00", wraplength=500, justify="center"
            )
            self.deno_label.pack(padx=16)

        # optional command log (collapsed by default)
        self.log_btn = ttk.Button(body, command=self.toggle_log)
        self.log_btn.pack(anchor="w", padx=16, pady=(6, 4))
        self.log_frame = ttk.Frame(body)
        self.log_text = tk.Text(
            self.log_frame,
            height=8,
            wrap="char",
            state="disabled",
            font=(MONO_FONT, 10 if IS_MAC else 9),
            background="#1e1e1e",
            foreground="#d4d4d4",
            borderwidth=0,
        )
        scroll = ttk.Scrollbar(
            self.log_frame, orient="vertical", command=self.log_text.yview
        )
        self.log_text.configure(yscrollcommand=scroll.set)
        scroll.pack(side="right", fill="y")
        self.log_text.pack(side="left", fill="both", expand=True)
        self.drain_log()

        # labels whose wrap width follows the window width
        self.wrapped = [self.status_label, self.title_label, self.meta_label]
        if self.deno_label:
            self.wrapped.append(self.deno_label)
        root.bind("<Configure>", self.on_resize)

        self.apply_language()
        self.fit_window()

    # ----- scrolling -----
    def make_scrollable(self, root: tk.Tk) -> ttk.Frame:
        """Canvas + scrollbar; returns the inner frame that every widget is placed in."""
        outer = ttk.Frame(root)
        outer.pack(fill="both", expand=True)

        bg = ttk.Style().lookup("TFrame", "background") or root.cget("bg")
        self.canvas = tk.Canvas(
            outer, highlightthickness=0, borderwidth=0, background=bg
        )
        self.vscroll = ttk.Scrollbar(
            outer, orient="vertical", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=self._on_scroll_set)
        self.canvas.pack(side="left", fill="both", expand=True)

        body = ttk.Frame(self.canvas)
        self.body = body
        self.body_id = self.canvas.create_window((0, 0), window=body, anchor="nw")
        body.bind("<Configure>", self._sync_body)
        self.canvas.bind("<Configure>", self._sync_body)

        root.bind_all("<MouseWheel>", self._on_wheel)  # Windows / macOS
        root.bind_all("<Button-4>", self._on_wheel)  # Linux
        root.bind_all("<Button-5>", self._on_wheel)
        return body

    def _sync_body(self, _event=None):
        # The body is at least as tall as the window (so the log can still expand)
        # and taller when the content doesn't fit (so it scrolls).
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        h = max(ch, self.body.winfo_reqheight())
        self.canvas.itemconfigure(self.body_id, width=cw, height=h)
        self.canvas.configure(scrollregion=(0, 0, cw, h))

    def _on_scroll_set(self, lo, hi):
        self.vscroll.set(lo, hi)
        if float(lo) <= 0 and float(hi) >= 1:  # everything visible: hide the bar
            self.vscroll.pack_forget()
        elif not self.vscroll.winfo_ismapped():
            self.vscroll.pack(side="right", fill="y", before=self.canvas)

    def _on_wheel(self, event):
        if self.root.winfo_containing(event.x_root, event.y_root) is self.log_text:
            return  # the log box scrolls itself
        if event.num == 4:
            step = -1
        elif event.num == 5:
            step = 1
        elif IS_MAC:
            step = -event.delta
        else:
            step = -event.delta // 120
        self.canvas.yview_scroll(step, "units")

    # ----- resizing -----
    def fit_window(self):
        """Size the window to its content, capped to the screen, and centre it."""
        self.root.update_idletasks()
        # a Canvas does not report its content's size, so hand it over explicitly
        self.canvas.configure(
            width=self.body.winfo_reqwidth(), height=self.body.winfo_reqheight()
        )
        self.root.update_idletasks()
        sw, sh = self.root.winfo_screenwidth(), self.root.winfo_screenheight()
        self.max_h = sh - SCREEN_MARGIN
        w = min(max(WIN_W, self.root.winfo_reqwidth()), sw - 40)
        self.base_h = min(self.root.winfo_reqheight(), self.max_h)
        self.root.minsize(w, min(self.base_h, MIN_H))  # shorter is fine: it scrolls
        x = (sw - w) // 2
        y = max(0, (sh - self.base_h) // 2 - 20)
        self.root.geometry(f"{w}x{self.base_h}+{x}+{y}")

    def on_resize(self, event):
        if event.widget is not self.root:  # Configure also fires for every child widget
            return
        wrap = max(200, event.width - 60)
        for label in self.wrapped:
            label.configure(wraplength=wrap)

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
        self.settings.lang = translator.toggle()
        self.apply_language()

    # ----- command log -----
    def toggle_log(self):
        self.log_open = not self.log_open
        w, h = self.root.winfo_width(), self.root.winfo_height()
        x, y = self.root.winfo_x(), self.root.winfo_y()
        if self.log_open:
            nh = min(h + LOG_H, self.max_h)
            self.log_frame.pack(fill="both", expand=True, padx=16, pady=(0, 12))
            self.log_text.see("end")
        else:
            nh = max(self.base_h, h - LOG_H)
            self.log_frame.pack_forget()
        y = max(0, min(y, self.max_h - nh + 30))  # keep the bottom edge off the taskbar
        self.root.geometry(f"{w}x{nh}+{x}+{y}")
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
            at_bottom = (
                self.log_text.yview()[1] >= 0.999
            )  # don't yank the view if scrolled up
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
        label = tr(
            "step_fmt", step=self.step, total=TOTAL_STEPS, text=tr(self.step_key)
        )
        return f"{label}... ({secs // 60}:{secs % 60:02d})"

    # ----- preview helpers -----
    def render_preview_text(self):
        info = self.preview_info
        if info:
            length = tr("live") if info.live else format_duration(info.duration)
            bits = [info.channel, length]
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

    def show_preview(self, info: VideoInfo):
        self.preview_msg = None
        self.preview_info = info
        if info.thumb_png:
            self.thumb_img = tk.PhotoImage(data=base64.b64encode(info.thumb_png))
            self.thumb_label.configure(image=self.thumb_img)
        else:
            self.thumb_img = None
            self.thumb_label.configure(image="")
        self.title_label.configure(text=info.title)
        self.render_preview_text()

    def on_url_change(self, *_):
        if self.running:
            return
        self.valid_url = None
        self.start_btn.state(["disabled"])
        self.show_preview_message("preview_placeholder")
        self.set_status(lambda: tr("status_paste"))

    # ----- tools (the only place that asks the user for a file) -----
    def ask_for_ytdlp(self) -> Path | None:
        messagebox.showinfo(tr("dlg_find_ytdlp_title"), tr("dlg_find_ytdlp_msg"))
        p = filedialog.askopenfilename(
            title=tr("pick_ytdlp"),
            filetypes=[("yt-dlp", exe("yt-dlp"))] if IS_WIN else [],
        )
        if not p:
            return None
        self.settings.yt_dlp = p
        return Path(p)

    def get_tools(self):
        if self.tools and all(t.is_file() for t in self.tools):
            return self.tools
        ytdlp = find_ytdlp(self.settings) or self.ask_for_ytdlp()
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
            initialdir=start if Path(start).exists() else str(Path.home()),
        )
        if d:
            self.settings.out_dir = Path(d)
            self.out_dir.set(str(self.settings.out_dir))

    # ----- search -----
    def search(self):
        if self.running or self.searching:
            return
        url = self.url.get().strip()
        if not url.lower().startswith(("http://", "https://")):
            messagebox.showwarning(
                tr("dlg_link_needed_title"), tr("dlg_link_needed_msg")
            )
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
        threading.Thread(
            target=self.search_work, args=(url, ytdlp, ffmpeg), daemon=True
        ).start()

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
            logger.info(
                f"--- {tr('step_fmt', step=step, total=TOTAL_STEPS, text=tr(key))} ---"
            )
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
            messagebox.showinfo(
                tr("dlg_search_first_title"), tr("dlg_search_first_msg")
            )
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
        threading.Thread(
            target=self.work, args=(self.valid_url, out_dir, ytdlp, ffmpeg), daemon=True
        ).start()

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
            logger.info(f"[done] {out}")
            self.set_status(
                lambda: tr(
                    "status_done", step=TOTAL_STEPS, total=TOTAL_STEPS, name=name
                )
            )
            if messagebox.askyesno(tr("dlg_done"), tr("dlg_done_msg", path=out)):
                reveal_file(out)
