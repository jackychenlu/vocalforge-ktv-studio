<div align="center">

<h1>VocalForge KTV Studio 🎤</h1>

<p align="center">
  <img src="https://img.shields.io/badge/system-Windows%2010%20%C2%B7%2011-0078d4?style=for-the-badge" alt="system: Windows 10 · 11">
  <img src="https://img.shields.io/badge/python-3.11%2B-3776ab?style=for-the-badge" alt="python: 3.11+">
  <img src="https://img.shields.io/badge/version-2.12.0-e0245e?style=for-the-badge" alt="version: 2.12.0">
  <img src="https://img.shields.io/badge/license-MIT-30363d?style=for-the-badge" alt="license: MIT">
</p>

<h3>English | <a href="README.md">繁體中文</a></h3>

Turn a YouTube video or your own file into a <b>KTV (karaoke) sing-along video</b>:<br>
download, AI vocal separation, key changes and subtitles, all in one window.

<br>

![The main window on the "YouTube to KTV" tab: paste a URL, then pick the output folder, device, AI model and video format](docs/images/youtube-to-ktv.png)

<i>The app's interface is in Traditional Chinese. The tables below give the English for the labels you need.<br>The screenshots were taken on Linux, so fonts and background colours look different on Windows.</i>

</div>

## Features 🎯

- [x] **Make a KTV video from YouTube in one click**, or just download the MP3 or MP4
- [x] **Turn local videos into KTV videos in batches**, with SRT subtitles matched automatically or picked by hand
- [x] **Split local audio files in batches** into vocals and accompaniment
- [x] **Change the key** by up to ±6 semitones without changing the speed, and keep the same song in several keys
- [x] **No need to run the AI again**: the separated tracks are reused when you change the key, guide vocal level, track mode or video format
- [x] **MKV or MP4**, with optional YouTube CC subtitles
- [x] Runs on **CPU or NVIDIA GPU**
- [x] **Sets up its own environment**, with a one-click repair if it breaks

## The four tabs 📺

| Tab | Label in the app | What it does |
| :-- | :-- | :-- |
| YouTube to KTV | YouTube 一鍵轉 KTV | Paste a URL and get a sing-along video |
| YouTube download | YouTube 下載 | Only downloads the MP3 or MP4, and can separate the vocals too |
| Local video to KTV | 本地影片轉 KTV | Add several videos at once, with subtitles |
| Local audio separation | 本地音檔分離 | Splits songs into vocals and accompaniment |

![The "YouTube download" tab: choose MP3, MP4 and the video quality](docs/images/download.png)

![The "Local video to KTV" tab: add videos or a folder, and choose an SRT subtitle file](docs/images/local-video.png)

<details>
<summary>Other labels you will see</summary>

| Label in the app | English |
| :-- | :-- |
| 輸出目錄 | Output folder |
| YouTube Cookie | The browser whose YouTube sign-in is used |
| 運算裝置 | Device (CPU or GPU) |
| 檢測 GPU 環境 | Check the GPU environment |
| AI 模型 | AI model |
| 輸出格式 | Audio output format |
| KTV 影片格式 | KTV video format |
| 伴唱帶音軌 | Audio tracks in the video: two tracks (accompaniment and vocals), or accompaniment left and vocals right |
| 導唱混合比例 | Guide vocal level |
| 升降 Key | Change key |
| 取消任務 | Cancel |
| 一鍵修復/初始化環境 | Repair or set up the environment in one click |

</details>

## Requirements 📦

| You need | What for |
| :-- | :-- |
| Windows 10 or 11, 64-bit | Running the app |
| Internet access and disk space | The first start downloads FFmpeg, a portable Python and the AI packages, about 800 MB for the CPU version, which takes about 2 GB once installed |
| An NVIDIA graphics card | Optional. Makes vocal separation faster |
| Python 3.11 or later (or the `py` launcher) and the `customtkinter` package | Only for running from source or building it yourself |

## Quick start 🚀

1. Download `VocalForgeKTVStudio-windows-x64.zip` from the [latest release](https://github.com/jackychenlu/vocalforge-ktv-studio/releases/latest).
2. Unpack it into a folder of its own, for example `C:\VocalForge`. Use a path with only plain English letters. Everything the app downloads, and the videos it makes, go here.
3. Double-click `VocalForgeKTVStudio.exe`. The first time, it asks whether to install the runtime environment. Choose **Yes** and wait for the download to finish.

If Windows or your antivirus blocks it, see [the FAQ](#-windows-or-my-antivirus-blocks-the-download).

To run it from source instead:

```powershell
git clone https://github.com/jackychenlu/vocalforge-ktv-studio.git
cd vocalforge-ktv-studio
py -m pip install customtkinter
py vocalforge_ktv_studio.py
```

## How it works 🧭

```mermaid
flowchart TD
    Y["YouTube URL"] -->|"yt-dlp"| V["Video and CC subtitles"]
    L["Your own video<br>and SRT"] --> V
    V -->|"FFmpeg"| A["Audio"]
    A -->|"audio-separator<br>AI model"| S["Vocals"]
    A -->|"audio-separator<br>AI model"| B["Accompaniment"]
    S --> K["Key change<br>Guide vocal level"]
    B --> K
    K --> M["Build the KTV video<br>MKV or MP4"]
    V --> M
    S -.->|"reused next time"| X["Separated tracks"]
    B -.-> X
    X -.-> K
```

## Singing in your own key 🎼

1. On the "YouTube to KTV" or "Local video to KTV" tab, move **升降 Key** (Change key) to where you want it, then start. The key is added to the file name, for example `SongTitle_KTV_-3key.mkv`.
2. To try another key, add the same video on the "Local video to KTV" tab (an MP4 downloaded from YouTube is in the output folder), change the key and start again. As long as the source video, AI model and output folder are the same, the vocals and accompaniment from last time are reused and only the final video is rebuilt.

## Project layout 📁

```text
vocalforge_ktv_studio.py      Main program and Tkinter GUI
VocalForgeKTVStudio.spec      PyInstaller build settings
services/
  task_result.py              TaskResult data class
  task_runner.py              Manages the task thread's life cycle
  ffmpeg_service.py           Wraps the FFmpeg operations
  download_service.py         yt-dlp downloads and subtitle handling
  separation_service.py       Runs audio-separator and sorts the tracks
  environment_service.py      Sets up the portable environment and manages the GPU version
  download_integrity.py       TLS and SHA-256 checks on downloads, and safe unzipping
  workflow_service.py         The steps behind the four tabs (no GUI dependency)
  stem_index.py               Remembers separated tracks so they can be reused
docs/
  CHANGELOG.md                Version history
  FUNCTION_OVERVIEW.md        Features and architecture
  TODO.md                     Items not done yet
```

## Building an executable 📦

```powershell
py -m pip install --upgrade pyinstaller
py -m PyInstaller --clean VocalForgeKTVStudio.spec
```

Build with the spec file, because it holds the hiddenimports and path settings. The result is `dist/VocalForgeKTVStudio.exe`.

## FAQ 🤔

### ❓ Windows or my antivirus blocks the download

The files are not signed with a paid certificate, so Windows does not know who made them. GitHub builds them straight from the code in this repo, and `SHA256SUMS.txt` in the release lists the checksum.

- **Windows protected your PC:** choose **More info**, then **Run anyway**.
- **[Smart App Control](https://support.microsoft.com/windows/smart-app-control-faq-285ea03d-fa88-4d56-882e-6698afdb7003):** when it is on, it blocks unsigned programs and allows no exception for a single one.
- **A false alarm from your antivirus:** programs built with PyInstaller sometimes get flagged. Compare the checksum first, and run it from source if you're not sure. Don't turn your antivirus off for it.

### ❓ How do I remove it?

Delete the whole folder. Move your finished videos out first if they are still in there. Installing the AI packages also leaves pip's cache in `%LOCALAPPDATA%\pip\Cache`, which you can delete too.

### ❓ It says `No module named 'customtkinter'` when starting

This only happens when you run it from source. Run `py -m pip install customtkinter` and start it again.

### ❓ YouTube downloads fail with 429

YouTube is blocking requests for the moment. Under "YouTube Cookie", choose the browser you are signed in to YouTube with, and try again.

### ❓ Separating the vocals is slow

It is slow on a CPU. If you have an NVIDIA card, click **檢測 GPU 環境** (Check the GPU environment), then switch 運算裝置 (Device) to GPU.

### ❓ The environment is broken, and nothing happens when I press start

Click **一鍵修復/初始化環境** (Repair or set up the environment) to reinstall it.

## Security notes 🔒

The first run downloads and runs the Python embeddable package, FFmpeg and pip. Downloads use HTTPS with TLS certificate checks, and unzipping refuses zip-slip paths. The Python package is checked against a pinned SHA-256, and the installation stops if it doesn't match. FFmpeg and get-pip.py are rolling upstream versions with no pinned SHA-256, so do the setup on a network you trust. When you download from YouTube, follow its terms of service and copyright law. To report a vulnerability, see [SECURITY.md](SECURITY.md) (mostly Chinese).

## Development 🛠️

```powershell
py -m pip install pytest
py -m pytest tests -q
```

The tests need no GUI, network or AI models. The ones that really build a video need `ffmpeg` and `ffprobe` on PATH, and are skipped when those are missing.

These documents are in Traditional Chinese:

- [docs/FUNCTION_OVERVIEW.md](docs/FUNCTION_OVERVIEW.md): how each feature works, and the service architecture
- [docs/CHANGELOG.md](docs/CHANGELOG.md): version history
- [docs/TODO.md](docs/TODO.md): items not done yet

## License 📝

MIT, see [LICENSE](LICENSE). Third-party components (FFmpeg, yt-dlp, audio-separator and others) come under their own licences.
