# VocalForge KTV Studio

VocalForge KTV Studio 是一套 Windows 桌面工具，用於 YouTube 下載、AI 人聲/伴奏分離，以及 KTV 伴唱影片製作。

## 核心功能

- YouTube 一鍵製作 KTV 影片
- YouTube MP3 / MP4 純下載
- 本地音檔批次分離人聲與伴奏
- 本地影片批次轉 KTV 影片（支援自動或手動帶入 SRT 字幕）
- 升降 Key（±6 個半音，速度不變），同一首歌可以保留多個 key 的版本
- 換 key、導唱比例、音軌模式或影片格式時沿用已分離的音軌，不必重跑 AI 分離
- 支援 MKV / MP4 輸出
- 支援 YouTube CC 字幕下載與封裝
- 支援 CPU 與 NVIDIA GPU 運算環境
- 內建環境初始化與一鍵修復流程

## 專案結構

```text
vocalforge_ktv_studio.py      主程式與 Tkinter GUI
VocalForgeKTVStudio.spec      PyInstaller 打包設定
services/
  task_result.py              TaskResult 資料類別
  task_runner.py              任務執行緒生命週期管理
  ffmpeg_service.py           FFmpeg 操作封裝
  download_service.py         yt-dlp 下載與字幕處理
  separation_service.py       audio-separator 執行與音軌整理
  environment_service.py      可攜式環境部署與 GPU 管理
  workflow_service.py         四個分頁的處理流程（不依賴 GUI）
  stem_index.py               記錄已分離的音軌，供重新合成沿用
docs/
  CHANGELOG.md                版本記錄
  FUNCTION_OVERVIEW.md        功能與架構說明
  TODO.md                     未實作項目追蹤
```

## 開發環境

- Windows 10 / 11
- Python 3.11+ 或 `py` launcher
- PyInstaller

安裝打包工具：

```powershell
py -m pip install --upgrade pyinstaller
```

## 執行

```powershell
py vocalforge_ktv_studio.py
```

### 換成自己的 key

1. 在「YouTube 一鍵製作」或「本地影片轉 KTV」分頁把 **升降 Key** 拉到想要的位置，再開始製作。檔名會加上 key，例如 `歌名_KTV_-3key.mkv`。
2. 想再試別的 key，到「本地影片轉 KTV」分頁加入同一支影片（YouTube 下載的 MP4 在輸出資料夾），改 key 後再按開始。來源影片、AI 模型與輸出資料夾沒變時會直接沿用上次的人聲與伴奏，只重新合成。

## 打包

使用 spec 檔打包（保留 hiddenimports 與路徑設定）：

```powershell
py -m PyInstaller --clean VocalForgeKTVStudio.spec
```

輸出檔：

```text
dist/VocalForgeKTVStudio.exe
```

## 維護文件

- [docs/FUNCTION_OVERVIEW.md](docs/FUNCTION_OVERVIEW.md) — 功能流程與服務架構說明
- [docs/CHANGELOG.md](docs/CHANGELOG.md) — 版本記錄
- [docs/TODO.md](docs/TODO.md) — 未實作項目追蹤

## 安全注意事項

首次執行會下載 Python embed、FFmpeg 與 pip 並執行；下載走 HTTPS 並啟用 TLS 憑證驗證，解壓縮拒絕 zip-slip 路徑。Python embed 會比對釘選的 SHA-256，不符就停止安裝；FFmpeg／get-pip.py 為上游滾動版本、未釘選 SHA-256，請在可信網路下初始化。下載 YouTube 內容請遵守其服務條款與著作權法。漏洞回報見 [SECURITY.md](SECURITY.md)。

## 測試

```powershell
py -m pip install pytest
py -m pytest tests -q
```

測試不需要 GUI、網路或 AI 模型。實際合成影片的測試需要 PATH 中有 `ffmpeg` 與 `ffprobe`，找不到時會略過。

## 授權

MIT，見 [LICENSE](LICENSE)。第三方元件（FFmpeg、yt-dlp、audio-separator 等）依各自授權。

## English summary

VocalForge KTV Studio is a Windows desktop tool that downloads YouTube media, separates vocals/accompaniment with AI models, and builds KTV sing-along videos (MKV/MP4, optional SRT/CC subtitles). It bootstraps a portable Python + FFmpeg runtime on first run; downloads use verified HTTPS. Run with `py vocalforge_ktv_studio.py` on Windows 10/11. MIT licensed.
