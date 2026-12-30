把 YouTube 或自己的影片變成 KTV 伴唱影片：下載、AI 分離人聲、升降 Key、加字幕，一個視窗做完。這是第一個提供下載檔的版本。

English below.

## 下載和使用

1. 下載 `VocalForgeKTVStudio-windows-x64.zip`（Windows 10 或 11，64 位元）。
2. 解壓縮到一個專用的資料夾，例如 `C:\VocalForge`，路徑不要有中文。
3. 點兩下 `VocalForgeKTVStudio.exe`，問要不要安裝執行環境時按 **是**。

**第一次啟動還要下載約 800 MB**（FFmpeg、可攜式 Python 和 AI 套件），裝完約佔 2 GB，AI 模型和做好的影片另計。有 NVIDIA 顯示卡、選 GPU 版的話會更大。

## 先知道這些

- 檔案**沒有簽章**，Windows 可能會警告，防毒軟體也可能誤判。[處理方式在這裡](https://github.com/jackychenlu/vocalforge-ktv-studio#-windows-或防毒軟體擋下下載檔)
- 這個程式在 GitHub 的 Windows 電腦上打開過、裝完 CPU 版環境，也用那個環境分離過一段測試音檔。那台電腦沒有 NVIDIA 顯示卡，GPU 版沒有測。
- 下載 YouTube 內容請遵守它的服務條款與著作權法。

## 2.12.0 的重點

- **升降 Key：** ±6 個半音，速度不變。
- **不用重跑 AI：** 換 key、導唱比例或影片格式時，沿用已分離的音軌。
- **更清楚的錯誤：** 批次處理有檔案失敗時會列出檔名。

其他修正見 [CHANGELOG](https://github.com/jackychenlu/vocalforge-ktv-studio/blob/main/docs/CHANGELOG.md)。

---

Turn YouTube videos or your own into karaoke videos: download, split off the vocals with AI, change the key and add subtitles in one window. This is the first version with a download. The app's own text is in Traditional Chinese, and the [README](https://github.com/jackychenlu/vocalforge-ktv-studio/blob/main/README.en.md) explains it in English.

Download `VocalForgeKTVStudio-windows-x64.zip` (Windows 10 or 11, 64-bit), unpack it into a folder of its own such as `C:\VocalForge`, and double-click `VocalForgeKTVStudio.exe`. When it asks whether to install the runtime environment, choose **Yes**.

**The first start downloads about 800 MB more** (FFmpeg, a portable Python and the AI packages), and takes about 2 GB once installed, not counting AI models and your videos. The version for NVIDIA cards is larger.

- The files are **not signed**, so Windows may warn and an antivirus may raise a false alarm. [What to do then](https://github.com/jackychenlu/vocalforge-ktv-studio/blob/main/README.en.md#-windows-or-my-antivirus-blocks-the-download)
- The app was started on one of GitHub's Windows computers, finished setting up the CPU version there, and a short test sound was separated with it. That computer has no NVIDIA card, so the GPU version was not tested.
- When you download from YouTube, follow its terms of service and copyright law.
