# 動画ダウンローダー

X / YouTube / m3u8 のURLから動画を保存するGUIツール。Python・ffmpeg のインストールは不要です。

## 使い方
[Releases](../../releases) から自分のPC用のファイルをダウンロードして起動するだけです。

| OS | ファイル | 起動方法 |
|---|---|---|
| Windows | `VideoDownloader-windows.zip` | 解凍して、中の `VideoDownloader.exe` をダブルクリック(「PCが保護されました」と出たら「詳細情報」→「実行」) |
| Mac (M1/M2/M3...) | `VideoDownloader-mac-apple-silicon.zip` | 解凍して、アプリを**右クリック→開く** |
| Mac (Intel) | `VideoDownloader-mac-intel.zip` | 同上 |

Macで「壊れている」と出る場合は、ターミナルで `xattr -cr VideoDownloader.app` を実行してください。

- 複数のURLを追加して同時にダウンロードできます(URLを貼ってEnter、複数まとめて貼り付けも可。同時数は右下で1〜6、既定は3)。一覧では、行ごとの進捗確認、中止、再試行、フォルダを開く操作ができます。
- 起動のたびに yt-dlp を最新版へ自動更新します(オフラインのときは保存済みの版を使います)。更新ファイルは `~/.video_downloader/` に保存されます。
- ffmpeg は同梱されています。

## 新しい版を出す(開発者向け)
```bash
git tag v1.0
git push origin v1.0
```
GitHub Actions が Windows / Mac 用をビルドして Releases に載せます(Actions タブから手動実行も可)。

## ソースから動かす(開発者向け)
`setup.bat`(初回のみ)→ `run.bat`。または `pip install -r requirements.txt` のあと `python video_downloader.py`。

## 注意
著作権・各サイトの利用規約に従って、自分に権利のある動画のみ保存してください。
