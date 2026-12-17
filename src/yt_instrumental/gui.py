"""The tkinter window. All the work happens in pipeline.py; this only shows it."""

import base64
import queue
import threading
import time
import tkinter as tk
from datetime import timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from loguru import logger

from .config import Settings
from .errors import short_error
from .i18n import tr, translator
from .pipeline import TOTAL_STEPS, VideoInfo, fetch_info, process
from .platform_utils import IS_MAC, IS_WIN, MONO_FONT, UI_FONT, exe, reveal_file
from .runner import LOG_QUEUE
from .tools import find_deno, find_ffmpeg, find_ytdlp

LOG_H = 210
MAX_LOG_LINES = 5000


def format_duration(sec) -> str:
    return str(timedelta(seconds=int(sec))).removeprefix("0:") if sec else ""


class App:
    def __init__(self, root: tk.Tk, settings: Settings):
        self.root = root
        self.settings = settings

        self.tools = None
        self.valid_url = None
        self.running = False
        self.searching = False
        self.step = 1
        self.step_key = "step_starting"
        self.step_start = 0.0
        self.thumb_img = None
        self.preview_msg = "preview_placeholder"
        self.preview_info: VideoInfo | None = None
        self.status_fn = lambda: tr("status_paste")
        self.log_open = False

        self.url = tk.StringVar()
        self.out_dir = tk.StringVar(value=str(settings.out_dir))
        self.status = tk.StringVar()

        body = self._make_scrollable(root)

        # link label + language toggle
        top = ttk.Frame(body)
        top.pack(fill="x", padx=16, pady=(16, 2))
        self.link_label = ttk.Label(top)
        self.link_label.pack(side="left")
        self.lang_btn = ttk.Button(top, width=6, command=self.toggle_language)
        self.lang_btn.pack(side="right")

        self.entry, self.search_btn = self._entry_row(body, self.url, self.search)
        self.entry.bind("<Return>", lambda _e: self.search())
        self.url.trace_add("write", self.on_url_change)

        # preview
        self.preview_box = ttk.LabelFrame(body)
        self.preview_box.pack(fill="x", padx=16, pady=(14, 4))

        inner = ttk.Frame(self.preview_box)
        inner.pack(side="left", fill="both", expand=True)

        self.thumb_label = ttk.Label(inner)
        self.thumb_label.pack(pady=(8, 4))
        self.title_label = ttk.Label(
            inner,
            wraplength=500,
            justify="center",
            font=(UI_FONT, 11 if IS_MAC else 10, "bold"),
        )
        self.title_label.pack(padx=8)
        self.meta_label = ttk.Label(inner, wraplength=500, justify="center")
        self.meta_label.pack(padx=8, pady=(2, 10))

        # output folder
        self.save_label = ttk.Label(body)
        self.save_label.pack(anchor="w", padx=16, pady=(10, 2))
        _, self.folder_btn = self._entry_row(
            body, self.out_dir, self.pick_folder, readonly=True
        )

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

        # optional command log
        self.log_btn = ttk.Button(body, command=self.toggle_log)
        self.log_btn.pack(anchor="w", padx=16, pady=(6, 16))
        self.log_frame = ttk.Frame(body)
        self.log_text = tk.Text(
            self.log_frame,
            height=10,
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

        self.wrapped = [self.status_label, self.title_label, self.meta_label]
        if self.deno_label:
            self.wrapped.append(self.deno_label)
        root.bind("<Configure>", self.on_resize)

        self.apply_language()
        self.root.update_idletasks()
        w = max(body.winfo_reqwidth(), 580)
        # Add ~180px for the 16:9 thumbnail (320px wide) + ~24px for a 2-line done status
        h = body.winfo_reqheight() + 180 + 24
        self.root.minsize(440, 320)
        self.root.geometry(f"{w}x{h}")
        self.root.after_idle(self._sync_canvas)

    def _entry_row(self, parent, var, cmd, readonly: bool = False):
        row = ttk.Frame(parent)
        row.pack(fill="x", padx=16)
        entry = ttk.Entry(
            row, textvariable=var, state="readonly" if readonly else "normal"
        )
        entry.pack(side="left", fill="x", expand=True)
        btn = ttk.Button(row, command=cmd)
        btn.pack(side="left", padx=(8, 0))
        return entry, btn

    # ----- scrolling -----
    def _make_scrollable(self, root):
        container = ttk.Frame(root)
        container.pack(fill="both", expand=True)

        self.canvas = tk.Canvas(container, highlightthickness=0, bd=0)
        self.vscroll = ttk.Scrollbar(
            container, orient="vertical", command=self.canvas.yview
        )
        self.canvas.configure(yscrollcommand=self.vscroll.set)

        self.vscroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)

        self.body = ttk.Frame(self.canvas)
        self.body_id = self.canvas.create_window((0, 0), window=self.body, anchor="nw")

        self.canvas.bind("<Configure>", lambda _e: self._sync_canvas())
        self.body.bind("<Configure>", lambda _e: self._sync_canvas())
        self.root.bind_all("<MouseWheel>", self._on_wheel)
        self.root.bind_all("<Button-4>", self._on_wheel)
        self.root.bind_all("<Button-5>", self._on_wheel)
        return self.body

    def _sync_canvas(self):
        cw, ch = self.canvas.winfo_width(), self.canvas.winfo_height()
        if cw <= 1 or ch <= 1:
            return
        self.canvas.itemconfigure(self.body_id, width=cw)
        self.body.update_idletasks()
        h = max(ch, self.body.winfo_reqheight())
        self.canvas.itemconfigure(self.body_id, height=h)
        self.canvas.configure(scrollregion=(0, 0, cw, h))

    def _on_wheel(self, event):
        if self.root.winfo_containing(event.x_root, event.y_root) is self.log_text:
            return
        if self.body.winfo_reqheight() <= self.canvas.winfo_height():
            return
        step = (
            -1
            if event.num == 4
            else 1
            if event.num == 5
            else (-event.delta if IS_MAC else -event.delta // 120)
        )
        if step:
            self.canvas.yview_scroll(step, "units")

    def on_resize(self, event):
        if event.widget is self.root:
            wrap = max(200, event.width - 70)
            for label in self.wrapped:
                label.configure(wraplength=wrap)

    # ----- language & log -----
    def apply_language(self):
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
        self._render_preview_text()
        self.status.set(self.status_fn())

    def toggle_language(self):
        self.settings.lang = translator.toggle()
        self.apply_language()

    def toggle_log(self):
        self.log_open = not self.log_open
        w, h = self.root.winfo_width(), self.root.winfo_height()
        max_h = self.root.winfo_screenheight() - 120
        if self.log_open:
            self.log_frame.pack(fill="both", expand=True, padx=16, pady=(0, 16))
            self.log_text.see("end")
            nh = min(h + LOG_H, max_h)
        else:
            self.log_frame.pack_forget()
            nh = max(320, h - LOG_H)
        self.root.geometry(f"{w}x{nh}")
        self.log_btn.configure(text=tr("log_hide" if self.log_open else "log_show"))
        self._sync_canvas()

    def drain_log(self):
        lines = []
        try:
            while True:
                lines.append(LOG_QUEUE.get_nowait())
        except queue.Empty:
            pass
        if lines:
            at_bottom = self.log_text.yview()[1] >= 0.999
            self.log_text.configure(state="normal")
            self.log_text.insert("end", "\n".join(lines) + "\n")
            extra = int(self.log_text.index("end-1c").split(".")[0]) - MAX_LOG_LINES
            if extra > 0:
                self.log_text.delete("1.0", f"{extra + 1}.0")
            self.log_text.configure(state="disabled")
            if at_bottom:
                self.log_text.see("end")
        self.root.after(150, self.drain_log)

    # ----- status & preview -----
    def _set_status(self, fn):
        self.status_fn = fn
        self.status.set(fn())

    def _running_text(self):
        secs = int(time.time() - self.step_start)
        label = tr(
            "step_fmt", step=self.step, total=TOTAL_STEPS, text=tr(self.step_key)
        )
        return f"{label}... ({secs // 60}:{secs % 60:02d})"

    def _render_preview_text(self):
        if info := self.preview_info:
            length = tr("live") if info.live else format_duration(info.duration)
            self.meta_label.configure(
                text="   |   ".join(b for b in (info.channel, length) if b)
            )
        else:
            self.meta_label.configure(text=tr(self.preview_msg))

    def _set_preview(
        self, info: VideoInfo | None = None, msg_key: str = "preview_placeholder"
    ):
        self.preview_info = info
        self.preview_msg = msg_key
        self.thumb_img = (
            tk.PhotoImage(data=base64.b64encode(info.thumb_png))
            if info and info.thumb_png
            else None
        )
        self.thumb_label.configure(image=self.thumb_img or "")
        self.title_label.configure(text=info.title if info else "")
        self._render_preview_text()
        self.root.after_idle(self._sync_canvas)

    def on_url_change(self, *_):
        if not self.running:
            self.valid_url = None
            self.start_btn.state(["disabled"])
            self._set_preview(msg_key="preview_placeholder")
            self._set_status(lambda: tr("status_paste"))

    # ----- tools -----
    def get_tools(self):
        if self.tools and all(t.is_file() for t in self.tools):
            return self.tools
        ytdlp = find_ytdlp(self.settings)
        if not ytdlp:
            messagebox.showinfo(tr("dlg_find_ytdlp_title"), tr("dlg_find_ytdlp_msg"))
            p = filedialog.askopenfilename(
                title=tr("pick_ytdlp"),
                filetypes=[("yt-dlp", exe("yt-dlp"))] if IS_WIN else [],
            )
            if not p:
                return None
            self.settings.yt_dlp = p
            ytdlp = Path(p)
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            messagebox.showerror(tr("dlg_ffmpeg_title"), tr("dlg_ffmpeg_msg"))
            return None
        self.tools = (ytdlp, ffmpeg)
        return self.tools

    def pick_folder(self):
        start = self.out_dir.get()
        if d := filedialog.askdirectory(
            title=tr("pick_folder"),
            initialdir=start if Path(start).exists() else str(Path.home()),
        ):
            self.settings.out_dir = Path(d)
            self.out_dir.set(str(self.settings.out_dir))

    # ----- background tasks -----
    def _run_bg(self, fn, on_done):
        def target():
            try:
                res = fn()
                self.root.after(0, lambda: on_done(res, None))
            except Exception as e:
                self.root.after(0, lambda e=e: on_done(None, e))

        threading.Thread(target=target, daemon=True).start()

    def search(self):
        if self.running or self.searching:
            return
        url = self.url.get().strip()
        if not url.lower().startswith(("http://", "https://")):
            messagebox.showwarning(
                tr("dlg_link_needed_title"), tr("dlg_link_needed_msg")
            )
            return
        if not (tools := self.get_tools()):
            return
        self.searching = True
        self.search_btn.state(["disabled"])
        self.start_btn.state(["disabled"])
        self._set_preview(msg_key="preview_searching")
        self._set_status(lambda: tr("status_looking"))
        self._run_bg(
            lambda: fetch_info(url, *tools),
            lambda info, err: self._search_done(url, info, err),
        )

    def _search_done(self, url, info, err):
        self.searching = False
        self.search_btn.state(["!disabled"])
        if url != self.url.get().strip():
            return
        if err:
            self.valid_url = None
            self._set_preview(msg_key="preview_notfound")
            self._set_status(lambda: short_error(err))
            return
        self.valid_url = url
        self._set_preview(info=info)
        self._set_status(lambda: tr("status_found"))
        self.start_btn.state(["!disabled"])

    def set_step(self, step, key, sub_progress: float = 0.0):
        def apply():
            is_new = (step != self.step) or (sub_progress == 0.0)
            self.step, self.step_key = step, key
            self.bar["value"] = (step - 1) + sub_progress
            if is_new:
                self.step_start = time.time()
                logger.info(
                    f"--- {tr('step_fmt', step=step, total=TOTAL_STEPS, text=tr(key))} ---"
                )
                self.status.set(self.status_fn())

        self.root.after(0, apply)

    def _tick(self):
        if self.running:
            self.status.set(self.status_fn())
            self.root.after(1000, self._tick)

    def _set_controls(self, enabled: bool):
        state = ["!disabled"] if enabled else ["disabled"]
        for w in (self.entry, self.search_btn, self.folder_btn, self.start_btn):
            w.state(state)

    def start(self):
        if not self.valid_url:
            messagebox.showinfo(
                tr("dlg_search_first_title"), tr("dlg_search_first_msg")
            )
            return
        if not (tools := self.get_tools()):
            return
        self._set_controls(False)
        self.bar["value"] = 0
        self.step, self.step_key, self.step_start = 1, "step_starting", time.time()
        self.running = True
        self.status_fn = self._running_text
        self._tick()
        duration = self.preview_info.duration if self.preview_info else None
        out_dir = Path(self.out_dir.get())
        self._run_bg(
            lambda: process(
                self.valid_url, out_dir, *tools, self.set_step, duration=duration
            ),
            self._done,
        )

    def _done(self, out, err):
        self.running = False
        self._set_controls(True)
        if err:
            self._set_status(lambda: tr("status_error"))
            self.root.update_idletasks()
            messagebox.showerror(tr("dlg_error"), str(err))
        else:
            self.bar["value"] = TOTAL_STEPS
            name = out.name
            logger.info(f"[done] {out}")
            self._set_status(
                lambda: tr(
                    "status_done", step=TOTAL_STEPS, total=TOTAL_STEPS, name=name
                )
            )
            self.root.update_idletasks()
            if messagebox.askyesno(tr("dlg_done"), tr("dlg_done_msg", path=out)):
                reveal_file(out)
