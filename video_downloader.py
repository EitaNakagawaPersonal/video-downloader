"""X、YouTube、m3u8のURLから動画を保存するツール"""
import json
import os
import queue
import re
import shutil
import ssl
import sys
import threading
import time
import tkinter as tk
import urllib.request
import zipfile
from pathlib import Path
from tkinter import filedialog, ttk

URL_PATTERN = re.compile(r"^https?://\S+$")

# yt-dlpは起動のたびに最新版を取得して使う(配布物に入っている版は予備)
APP_DIR = Path.home() / ".video_downloader"
YTDLP_ZIP = APP_DIR / "yt-dlp.zip"
YTDLP_TAG = APP_DIR / "yt-dlp.version"
LATEST_API = "https://api.github.com/repos/yt-dlp/yt-dlp/releases/latest"
DOWNLOAD_URL = "https://github.com/yt-dlp/yt-dlp/releases/download/{tag}/yt-dlp"

yt_dlp = None


def _ssl_context():
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def update_ytdlp():
    """最新のyt-dlpを取得して保存する。成功したらTrue、失敗したら(オフラインなど)False"""
    try:
        APP_DIR.mkdir(parents=True, exist_ok=True)
        context = _ssl_context()
        request = urllib.request.Request(LATEST_API, headers={"User-Agent": "video-downloader"})
        with urllib.request.urlopen(request, timeout=10, context=context) as r:
            tag = json.load(r)["tag_name"]
        if YTDLP_ZIP.exists() and YTDLP_TAG.exists() and YTDLP_TAG.read_text().strip() == tag:
            return True
        request = urllib.request.Request(DOWNLOAD_URL.format(tag=tag),
                                         headers={"User-Agent": "video-downloader"})
        tmp = YTDLP_ZIP.with_suffix(".tmp")
        with urllib.request.urlopen(request, timeout=60, context=context) as r, open(tmp, "wb") as f:
            shutil.copyfileobj(r, f)
        if not zipfile.is_zipfile(tmp):
            tmp.unlink()
            return False
        os.replace(tmp, YTDLP_ZIP)
        YTDLP_TAG.write_text(tag)
        return True
    except Exception:
        return False


def load_ytdlp():
    """保存済みの最新版があればそれを、なければ同梱版のyt-dlpを読み込む"""
    global yt_dlp
    if YTDLP_ZIP.exists():
        sys.path.insert(0, str(YTDLP_ZIP))
    try:
        import yt_dlp as module
    except Exception:
        # 取得した版が壊れていたら捨てて、同梱版に戻す
        sys.path[:] = [p for p in sys.path if p != str(YTDLP_ZIP)]
        for name in [n for n in sys.modules if n == "yt_dlp" or n.startswith("yt_dlp.")]:
            del sys.modules[name]
        YTDLP_ZIP.unlink(missing_ok=True)
        YTDLP_TAG.unlink(missing_ok=True)
        try:
            import yt_dlp as module
        except Exception:
            return None
    yt_dlp = module
    return module.version.__version__


def find_ffmpeg():
    """(使えるか, yt-dlpに渡す場所) を返す。PC内のffmpegを優先し、なければ同梱のものを使う"""
    if shutil.which("ffmpeg"):
        return True, None
    try:
        import imageio_ffmpeg
        source = Path(imageio_ffmpeg.get_ffmpeg_exe())
        target = APP_DIR / "bin" / ("ffmpeg.exe" if os.name == "nt" else "ffmpeg")
        if not target.exists() or target.stat().st_size != source.stat().st_size:
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            target.chmod(0o755)
        return True, str(target.parent)
    except Exception:
        return False, None


class App:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        root.title("動画ダウンローダー")
        root.columnconfigure(0, weight=1)

        frame = ttk.Frame(root, padding=16)
        frame.grid(sticky="nsew")
        frame.columnconfigure(0, weight=1)

        ttk.Label(frame, text="動画のURL(X / YouTube / m3u8)").grid(sticky="w")
        self.url = tk.StringVar()
        entry = ttk.Entry(frame, textvariable=self.url, width=60)
        entry.grid(row=1, column=0, sticky="ew", pady=4)
        entry.bind("<Return>", lambda _: self.start())
        ttk.Button(frame, text="貼り付け", command=self.paste).grid(row=1, column=1, padx=(8, 0))

        ttk.Label(frame, text="保存先").grid(row=2, sticky="w", pady=(8, 0))
        self.folder = tk.StringVar(value=str(Path.home() / "Downloads"))
        ttk.Entry(frame, textvariable=self.folder).grid(row=3, column=0, sticky="ew", pady=4)
        ttk.Button(frame, text="変更", command=self.choose).grid(row=3, column=1, padx=(8, 0))

        ttk.Label(frame, text="ログインが必要な場合に使うブラウザ(通常は「なし」)").grid(
            row=4, sticky="w", pady=(8, 0))
        self.browser = tk.StringVar(value="なし")
        ttk.Combobox(frame, textvariable=self.browser, state="readonly",
                     values=["なし", "firefox", "chrome", "edge", "safari"]).grid(
            row=5, sticky="w", pady=4)

        ttk.Label(frame, text="ファイル名(任意・拡張子は不要)").grid(row=9, sticky="w", pady=(8, 0))
        self.name = tk.StringVar()
        ttk.Entry(frame, textvariable=self.name).grid(row=10, column=0, sticky="ew", pady=4)
        ttk.Label(frame, text="参照元ページのURL(任意・m3u8が403で失敗する場合)").grid(
            row=11, sticky="w", pady=(8, 0))
        self.referer = tk.StringVar()
        ttk.Entry(frame, textvariable=self.referer).grid(row=12, column=0, sticky="ew", pady=4)

        self.button = ttk.Button(frame, text="ダウンロード", command=self.start, state="disabled")
        self.button.grid(row=13, column=0, columnspan=2, sticky="ew", pady=(12, 8))
        self.progress = ttk.Progressbar(frame, maximum=100)
        self.progress.grid(row=14, column=0, columnspan=2, sticky="ew")
        self.status = tk.StringVar(value="yt-dlpを最新版に更新しています…")
        ttk.Label(frame, textvariable=self.status, wraplength=480).grid(
            row=15, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.root.after(100, self.poll)
        threading.Thread(target=self.prepare, daemon=True).start()

    def prepare(self):
        updated = update_ytdlp()
        version = load_ytdlp()
        if version is None:
            self.events.put(("fatal", "yt-dlpを読み込めません。インターネットに接続して再起動してください。"))
            return
        note = "" if updated else "(更新の確認に失敗したため保存済みの版を使用)"
        self.events.put(("ready", f"準備完了(yt-dlp {version}){note}。URLを貼り付けてください。"))

    def paste(self):
        try:
            self.url.set(self.root.clipboard_get().strip())
        except tk.TclError:
            self.status.set("クリップボードが空です。")

    def choose(self):
        path = filedialog.askdirectory(initialdir=self.folder.get())
        if path:
            self.folder.set(path)

    def start(self):
        if str(self.button["state"]) == "disabled":
            return
        url = self.url.get().strip()
        if not URL_PATTERN.match(url):
            self.status.set("http(s)で始まるURLを入力してください。")
        else:
            self.button.config(state="disabled")
            self.progress["value"] = 0
            self.status.set("動画の情報を取得しています…")
            args = (url, self.folder.get(), self.browser.get(),
                    self.name.get().strip(), self.referer.get().strip())
            threading.Thread(target=self.download, args=args, daemon=True).start()

    def hook(self, d):
        if d["status"] == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate")
            if total:
                self.events.put(("progress", d.get("downloaded_bytes", 0) / total * 100))

    def download(self, url, folder, browser, name, referer):
        # ファイル名に使えない文字を置き換える
        name = re.sub(r'[\\/:*?"<>|]', "_", name).replace("%", "%%")
        if name:
            template = name + ".%(ext)s"
        elif ".m3u8" in url:
            template = "video_" + time.strftime("%Y%m%d_%H%M%S") + ".%(ext)s"
        else:
            template = "%(title).80s_%(id)s.%(ext)s"
        options = {
            "outtmpl": str(Path(folder) / template),
            "progress_hooks": [self.hook],
            "windowsfilenames": True,
            "quiet": True,
            "no_color": True,
            "noplaylist": True,
        }
        # ffmpegがない場合は、映像と音声が1つになっている形式を選ぶ
        has_ffmpeg, ffmpeg_location = find_ffmpeg()
        if ffmpeg_location:
            options["ffmpeg_location"] = ffmpeg_location
        if has_ffmpeg:
            options["format"] = "bv*[vcodec^=avc1]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"
            options["merge_output_format"] = "mp4"
        else:
            options["format"] = "b[protocol^=http][ext=mp4]/b"
        if referer:
            options["http_headers"] = {"Referer": referer}
        if browser != "なし":
            options["cookiesfrombrowser"] = (browser,)
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                ydl.download([url])
            self.events.put(("done", f"保存が完了しました:{folder}"))
        except Exception as e:
            self.events.put(("done", f"失敗しました:{e}"))

    def poll(self):
        while not self.events.empty():
            kind, value = self.events.get()
            if kind == "progress":
                self.progress["value"] = value
                self.status.set(f"ダウンロード中… {value:.0f}%")
            elif kind == "ready":
                self.status.set(value)
                self.button.config(state="normal")
            elif kind == "fatal":
                self.status.set(value)
            else:
                self.status.set(value)
                self.button.config(state="normal")
                if value.startswith("保存"):
                    self.progress["value"] = 100
        self.root.after(100, self.poll)


if __name__ == "__main__":
    if "--check" in sys.argv:  # 動作確認用: 更新とffmpegの状態を表示して終了
        print("updated:", update_ytdlp())
        print("yt-dlp:", load_ytdlp(), getattr(yt_dlp, "__file__", None))
        print("ffmpeg:", find_ffmpeg())
        sys.exit(0)
    window = tk.Tk()
    App(window)
    window.mainloop()
