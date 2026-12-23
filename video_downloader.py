"""X、YouTube、m3u8のURLから動画を保存するツール"""
import json
import os
import queue
import re
import shutil
import ssl
import subprocess
import sys
import threading
import time
import tkinter as tk
import urllib.request
import zipfile
from pathlib import Path
from tkinter import filedialog, ttk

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


WAITING, RUNNING, CANCELING, DONE, FAILED, CANCELED = (
    "待機中", "ダウンロード中", "中止中…", "完了", "失敗", "中止")
URL_FINDER = re.compile(r"https?://[^\s\"'<>]+")


class Cancelled(Exception):
    pass


class Item:
    """リストの1行(1本の動画)"""

    def __init__(self, number, url, folder, browser, referer):
        self.number = number
        self.url = url
        self.folder = folder
        self.browser = browser
        self.referer = referer
        self.state = WAITING
        self.percent = 0.0
        self.title = ""
        self.message = ""
        self.cancel = threading.Event()


class App:
    def __init__(self, root):
        self.root = root
        self.events = queue.Queue()
        self.items = {}
        self.counter = 0
        self.ready = False
        self.ffmpeg = (False, None)
        root.title("動画ダウンローダー")
        root.geometry("860x560")
        root.minsize(680, 440)
        root.columnconfigure(0, weight=1)
        root.rowconfigure(0, weight=1)

        frame = ttk.Frame(root, padding=12)
        frame.grid(sticky="nsew")
        frame.columnconfigure(0, weight=1)
        frame.rowconfigure(4, weight=1)

        # URL入力
        top = ttk.Frame(frame)
        top.grid(row=0, sticky="ew")
        top.columnconfigure(0, weight=1)
        ttk.Label(top, text="動画のURL(X / YouTube / m3u8)  Enterで追加。複数まとめて貼り付けもできます").grid(
            row=0, column=0, columnspan=3, sticky="w")
        self.url = tk.StringVar()
        entry = ttk.Entry(top, textvariable=self.url)
        entry.grid(row=1, column=0, sticky="ew", pady=4)
        entry.bind("<Return>", lambda _: self.add_from_entry())
        entry.bind("<<Paste>>", self.on_paste_event)
        ttk.Button(top, text="貼り付けて追加", command=self.paste).grid(row=1, column=1, padx=(8, 0))
        ttk.Button(top, text="追加", command=self.add_from_entry).grid(row=1, column=2, padx=(8, 0))

        # 保存先
        folder_row = ttk.Frame(frame)
        folder_row.grid(row=1, sticky="ew", pady=(4, 0))
        folder_row.columnconfigure(1, weight=1)
        ttk.Label(folder_row, text="保存先").grid(row=0, column=0, padx=(0, 8))
        self.folder = tk.StringVar(value=str(Path.home() / "Downloads"))
        ttk.Entry(folder_row, textvariable=self.folder).grid(row=0, column=1, sticky="ew")
        ttk.Button(folder_row, text="変更", command=self.choose).grid(row=0, column=2, padx=(8, 0))

        # 詳細設定(折りたたみ)
        self.toggle = ttk.Button(frame, text="▸ 詳細設定", command=self.toggle_details)
        self.toggle.grid(row=2, sticky="w", pady=(8, 0))
        self.details = ttk.Frame(frame)
        self.details.grid(row=3, sticky="ew")
        self.details.columnconfigure(1, weight=1)
        ttk.Label(self.details, text="ログインが必要な場合に使うブラウザ").grid(row=0, column=0, sticky="w", pady=2)
        self.browser = tk.StringVar(value="なし")
        ttk.Combobox(self.details, textvariable=self.browser, state="readonly", width=10,
                     values=["なし", "firefox", "chrome", "edge", "safari"]).grid(
            row=0, column=1, sticky="w", padx=8)
        ttk.Label(self.details, text="参照元ページのURL(m3u8が403で失敗する場合)").grid(
            row=1, column=0, sticky="w", pady=2)
        self.referer = tk.StringVar()
        ttk.Entry(self.details, textvariable=self.referer).grid(row=1, column=1, sticky="ew", padx=8)
        self.details.grid_remove()

        # ダウンロード一覧
        table = ttk.Frame(frame)
        table.grid(row=4, sticky="nsew", pady=(8, 0))
        table.columnconfigure(0, weight=1)
        table.rowconfigure(0, weight=1)
        self.tree = ttk.Treeview(table, columns=("state", "name", "progress"),
                                 show="headings", selectmode="extended")
        self.tree.heading("state", text="状態")
        self.tree.heading("name", text="タイトル / URL")
        self.tree.heading("progress", text="進捗")
        self.tree.column("state", width=110, stretch=False)
        self.tree.column("name", width=520)
        self.tree.column("progress", width=70, anchor="e", stretch=False)
        self.tree.grid(row=0, column=0, sticky="nsew")
        scroll = ttk.Scrollbar(table, orient="vertical", command=self.tree.yview)
        scroll.grid(row=0, column=1, sticky="ns")
        self.tree.configure(yscrollcommand=scroll.set)
        self.tree.bind("<<TreeviewSelect>>", lambda _: self.show_selected())
        self.tree.bind("<Delete>", lambda _: self.remove_selected())

        # 操作ボタン
        bar = ttk.Frame(frame)
        bar.grid(row=5, sticky="ew", pady=(8, 0))
        for text, command in (("選択を中止", self.cancel_selected), ("選択を再試行", self.retry_selected),
                              ("フォルダを開く", self.open_folder), ("完了を消去", self.clear_finished)):
            ttk.Button(bar, text=text, command=command).pack(side="left", padx=(0, 6))
        self.limit = tk.StringVar(value="3")
        ttk.Combobox(bar, textvariable=self.limit, state="readonly", width=3,
                     values=["1", "2", "3", "4", "5", "6"]).pack(side="right")
        ttk.Label(bar, text="同時ダウンロード数").pack(side="right", padx=(0, 6))

        self.status = tk.StringVar(value="yt-dlpを最新版に更新しています…(その間もURLを追加できます)")
        ttk.Label(frame, textvariable=self.status, wraplength=800).grid(row=6, sticky="w", pady=(8, 0))

        self.root.after(100, self.poll)
        threading.Thread(target=self.prepare, daemon=True).start()

    # ---- 準備 ----
    def prepare(self):
        updated = update_ytdlp()
        version = load_ytdlp()
        if version is None:
            self.events.put(("fatal", "", "yt-dlpを読み込めません。インターネットに接続して再起動してください。"))
            return
        self.ffmpeg = find_ffmpeg()
        note = "" if updated else "(更新の確認に失敗したため保存済みの版を使用)"
        self.events.put(("ready", "", f"準備完了(yt-dlp {version}){note}。"))

    # ---- URLの追加 ----
    def toggle_details(self):
        if self.details.winfo_ismapped():
            self.details.grid_remove()
            self.toggle.config(text="▸ 詳細設定")
        else:
            self.details.grid()
            self.toggle.config(text="▾ 詳細設定")

    def choose(self):
        path = filedialog.askdirectory(initialdir=self.folder.get())
        if path:
            self.folder.set(path)

    def on_paste_event(self, _event):
        # 複数のURLが入ったテキストを貼り付けたときは、まとめて追加する
        try:
            urls = URL_FINDER.findall(self.root.clipboard_get())
        except tk.TclError:
            return None
        if len(urls) > 1:
            self.add_urls(urls)
            return "break"
        return None

    def paste(self):
        try:
            urls = URL_FINDER.findall(self.root.clipboard_get())
        except tk.TclError:
            urls = []
        if urls:
            self.add_urls(urls)
        else:
            self.status.set("クリップボードにURLがありません。")

    def add_from_entry(self):
        urls = URL_FINDER.findall(self.url.get())
        if urls:
            self.add_urls(urls)
            self.url.set("")
        else:
            self.status.set("http(s)で始まるURLを入力してください。")

    def add_urls(self, urls):
        active = {i.url for i in self.items.values() if i.state in (WAITING, RUNNING, CANCELING)}
        added = skipped = 0
        for url in urls:
            if url in active:
                skipped += 1
                continue
            active.add(url)
            self.counter += 1
            item = Item(self.counter, url, self.folder.get(), self.browser.get(), self.referer.get().strip())
            iid = str(self.counter)
            self.items[iid] = item
            self.tree.insert("", "end", iid=iid, values=("", "", ""))
            self.refresh(iid)
            added += 1
        message = f"{added}件を追加しました。"
        if skipped:
            message += f"(すでに追加済みの{skipped}件は除外)"
        self.status.set(message)

    # ---- 一覧の操作 ----
    def refresh(self, iid):
        item = self.items[iid]
        progress = f"{item.percent:.0f}%" if item.state in (RUNNING, CANCELING, DONE) else ""
        self.tree.item(iid, values=(item.state, item.title or item.url, progress))

    def show_selected(self):
        selected = self.tree.selection()
        if len(selected) == 1:
            item = self.items[selected[0]]
            self.status.set(item.message or item.url)

    def cancel_selected(self):
        for iid in self.tree.selection():
            item = self.items[iid]
            if item.state == WAITING:
                item.state = CANCELED
            elif item.state == RUNNING:
                item.state = CANCELING
                item.cancel.set()
            self.refresh(iid)

    def retry_selected(self):
        for iid in self.tree.selection():
            item = self.items[iid]
            if item.state in (FAILED, CANCELED):
                item.cancel = threading.Event()
                item.state, item.percent, item.message = WAITING, 0.0, ""
                self.refresh(iid)

    def remove_selected(self):
        for iid in self.tree.selection():
            if self.items[iid].state not in (RUNNING, CANCELING):
                self.tree.delete(iid)
                del self.items[iid]

    def clear_finished(self):
        for iid in list(self.items):
            if self.items[iid].state in (DONE, CANCELED):
                self.tree.delete(iid)
                del self.items[iid]

    def open_folder(self):
        selected = self.tree.selection()
        folder = self.items[selected[0]].folder if selected else self.folder.get()
        if not Path(folder).is_dir():
            self.status.set(f"フォルダが見つかりません:{folder}")
        elif sys.platform == "win32":
            os.startfile(folder)
        else:
            subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", folder])

    # ---- ダウンロード ----
    def schedule(self):
        """同時実行数の上限まで、待機中のものを順番に開始する"""
        if not self.ready:
            return
        running = sum(1 for i in self.items.values() if i.state in (RUNNING, CANCELING))
        limit = int(self.limit.get())
        for iid in self.tree.get_children():
            if running >= limit:
                break
            item = self.items[iid]
            if item.state == WAITING:
                item.state = RUNNING
                self.refresh(iid)
                threading.Thread(target=self.download, args=(iid, item), daemon=True).start()
                running += 1

    def make_hook(self, iid, item):
        title_sent = []

        def hook(d):
            if item.cancel.is_set():
                raise Cancelled()
            title = (d.get("info_dict") or {}).get("title")
            if title and not title_sent:
                title_sent.append(True)
                self.events.put(("title", iid, title))
            if d["status"] == "downloading":
                total = d.get("total_bytes") or d.get("total_bytes_estimate")
                if total:
                    self.events.put(("progress", iid, d.get("downloaded_bytes", 0) / total * 100))
            elif d["status"] == "finished":
                self.events.put(("progress", iid, 100))
        return hook

    def download(self, iid, item):
        if ".m3u8" in item.url:
            template = f"video_{time.strftime('%Y%m%d_%H%M%S')}_{item.number}.%(ext)s"
        else:
            template = "%(title).80s_%(id)s.%(ext)s"
        options = {
            "outtmpl": str(Path(item.folder) / template),
            "progress_hooks": [self.make_hook(iid, item)],
            "windowsfilenames": True,
            "quiet": True,
            "no_color": True,
            "noplaylist": True,
        }
        # ffmpegがない場合は、映像と音声が1つになっている形式を選ぶ
        has_ffmpeg, ffmpeg_location = self.ffmpeg
        if ffmpeg_location:
            options["ffmpeg_location"] = ffmpeg_location
        if has_ffmpeg:
            options["format"] = "bv*[vcodec^=avc1]+ba[ext=m4a]/b[ext=mp4]/bv*+ba/b"
            options["merge_output_format"] = "mp4"
        else:
            options["format"] = "b[protocol^=http][ext=mp4]/b"
        if item.referer:
            options["http_headers"] = {"Referer": item.referer}
        if item.browser != "なし":
            options["cookiesfrombrowser"] = (item.browser,)
        try:
            with yt_dlp.YoutubeDL(options) as ydl:
                ydl.download([item.url])
            self.events.put(("done", iid, ""))
        except Exception as e:
            if item.cancel.is_set():
                self.events.put(("canceled", iid, ""))
            else:
                self.events.put(("failed", iid, str(e)))

    def poll(self):
        while not self.events.empty():
            kind, iid, value = self.events.get()
            if kind == "ready":
                self.ready = True
                self.status.set(value)
            elif kind == "fatal":
                self.status.set(value)
            elif iid in self.items:
                item = self.items[iid]
                if kind == "title":
                    item.title = value
                elif kind == "progress":
                    item.percent = value
                elif kind == "done":
                    item.state, item.percent = DONE, 100.0
                elif kind == "canceled":
                    item.state = CANCELED
                elif kind == "failed":
                    item.state, item.message = FAILED, value
                self.refresh(iid)
                if kind == "failed" and self.tree.selection() == (iid,):
                    self.status.set(value)
        self.schedule()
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
