"""X、YouTube、m3u8のURLから動画を保存するツール"""
import queue
import re
import shutil
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

try:
    import yt_dlp
except ImportError:
    yt_dlp = None

URL_PATTERN = re.compile(r"^https?://\S+$")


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

        self.button = ttk.Button(frame, text="ダウンロード", command=self.start)
        self.button.grid(row=13, column=0, columnspan=2, sticky="ew", pady=(12, 8))
        self.progress = ttk.Progressbar(frame, maximum=100)
        self.progress.grid(row=14, column=0, columnspan=2, sticky="ew")
        self.status = tk.StringVar(value="URLを貼り付けてください。")
        ttk.Label(frame, textvariable=self.status, wraplength=480).grid(
            row=15, column=0, columnspan=2, sticky="w", pady=(8, 0))

        self.root.after(100, self.poll)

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
        if yt_dlp is None:
            self.status.set("yt-dlpがありません。pip install -U yt-dlp を実行してください。")
        elif not URL_PATTERN.match(url):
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
        if shutil.which("ffmpeg"):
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
            else:
                self.status.set(value)
                self.button.config(state="normal")
                if value.startswith("保存"):
                    self.progress["value"] = 100
        self.root.after(100, self.poll)


if __name__ == "__main__":
    window = tk.Tk()
    App(window)
    window.mainloop()
