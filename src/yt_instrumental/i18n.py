"""UI strings (English / 中文) and the translator that looks them up."""

from .platform_utils import EXE, FILE_MANAGER

DEFAULT_LANG = "en"

# Display names for platform_utils.FILE_MANAGER, which is only an id.
FILE_MANAGER_NAMES = {
    "en": {"explorer": "Explorer", "finder": "Finder", "files": "your file manager"},
    "zh": {"explorer": "资源管理器", "finder": "访达", "files": "文件管理器"},
}

STRINGS = {
    "en": {
        "title": "YouTube Instrumental",
        "lang_switch": "中文",  # the button shows the language you will switch TO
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


class Translator:
    """Holds the current language and looks strings up in it."""

    def __init__(self, lang: str | None = None):
        self._lang = DEFAULT_LANG
        self.lang = lang

    @property
    def lang(self) -> str:
        return self._lang

    @lang.setter
    def lang(self, value: str | None) -> None:
        # Unknown or missing values (e.g. a hand-edited config) fall back to English.
        self._lang = value if value in STRINGS else DEFAULT_LANG

    def toggle(self) -> str:
        """Switch between English and Chinese. Returns the new language code."""
        self.lang = "zh" if self._lang == "en" else "en"
        return self._lang

    def t(self, key: str, **kw) -> str:
        """Look up a string in the current language (falls back to English)."""
        text = STRINGS[self._lang].get(key) or STRINGS[DEFAULT_LANG][key]
        fm = FILE_MANAGER_NAMES[self._lang][FILE_MANAGER]
        return text.format(exe=EXE, fm=fm, **kw)


# The app uses one shared translator. main() sets its language from the saved settings.
translator = Translator()
tr = translator.t
