# 動画ダウンローダー

X / YouTube / m3u8 のURLから動画を保存するGUIツール(`video_downloader.py` 1本で全対応)。

## 使い方(Windows)
1. Python 3 をインストール(「Add python.exe to PATH」にチェック)
2. このリポジトリをクローン
3. `setup.bat` を実行(初回のみ)
4. `run.bat` をダブルクリックで起動

## 補足
- ffmpeg があると高画質(映像+音声の結合)で保存できます: `winget install ffmpeg`
- 動かなくなったら: `.venv\Scripts\pip install -U yt-dlp`
- 著作権・各サイトの利用規約に従って、自分に権利のある動画のみ保存してください。
