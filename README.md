<div align="center">

<h1>VocalForge KTV Studio 🎤</h1>

<p align="center">
  <img src="https://img.shields.io/badge/%E7%B3%BB%E7%B5%B1-Windows%2010%20%C2%B7%2011-0078d4?style=for-the-badge" alt="系統: Windows 10 · 11">
  <img src="https://img.shields.io/badge/python-3.11%2B-3776ab?style=for-the-badge" alt="python: 3.11+">
  <img src="https://img.shields.io/badge/%E7%89%88%E6%9C%AC-2.12.0-e0245e?style=for-the-badge" alt="版本: 2.12.0">
  <img src="https://img.shields.io/badge/%E6%8E%88%E6%AC%8A-MIT-30363d?style=for-the-badge" alt="授權: MIT">
</p>

<h3><a href="README.en.md">English</a> | 繁體中文</h3>

把 YouTube 或自己的影片變成 <b>KTV 伴唱影片</b>：<br>
下載、AI 分離人聲、升降 Key、加字幕，一個視窗做完。

<br>

![主畫面的「YouTube 一鍵轉 KTV」分頁：貼上網址，選輸出資料夾、運算裝置、AI 模型和影片格式](docs/images/youtube-to-ktv.png)

<i>截圖是在 Linux 上拍的，Windows 上的字型和底色會不一樣。</i>

</div>

## 功能特色 🎯

- [x] **YouTube 一鍵製作** KTV 影片，也可以只下載 MP3／MP4
- [x] **本地影片批次轉 KTV**，支援自動或手動帶入 SRT 字幕
- [x] **本地音檔批次分離**人聲與伴奏
- [x] **升降 Key**：±6 個半音，速度不變，同一首歌可以保留多個 key 的版本
- [x] **不必重跑 AI**：換 key、導唱比例、音軌模式或影片格式時，沿用已分離的音軌
- [x] **MKV 或 MP4**，可以封裝 YouTube CC 字幕
- [x] **CPU 與 NVIDIA GPU** 都能跑
- [x] **自動準備環境**，壞了可以一鍵修復

## 四個分頁 📺

| 分頁 | 用途 |
| :-- | :-- |
| YouTube 一鍵轉 KTV | 貼上網址，直接做成伴唱影片 |
| YouTube 下載 | 只下載 MP3、MP4，可以順便分離人聲 |
| 本地影片轉 KTV | 一次加入多支影片，帶入字幕 |
| 本地音檔分離 | 把歌曲拆成人聲和伴奏 |

![「YouTube 下載」分頁：選 MP3、MP4 和畫質](docs/images/download.png)

![「本地影片轉 KTV」分頁：加入影片或資料夾，選 SRT 字幕](docs/images/local-video.png)

## 環境需求 📦

| 需要 | 用途 |
| :-- | :-- |
| Windows 10 或 11，64 位元 | 執行 |
| 網路和磁碟空間 | 第一次啟動會下載 FFmpeg、可攜式 Python 和 AI 套件，CPU 版約 800 MB，裝完約佔 2 GB |
| NVIDIA 顯示卡 | 選用，分離人聲比較快 |
| Python 3.11 以上（或 `py` launcher）和 `customtkinter` 套件 | 只有從原始碼執行或自己打包時需要 |

## 快速開始 🚀

1. 到[最新的 release](https://github.com/jackychenlu/vocalforge-ktv-studio/releases/latest) 下載 `VocalForgeKTVStudio-windows-x64.zip`。
2. 解壓縮到一個專用的資料夾，例如 `C:\VocalForge`。路徑不要有中文，程式下載的東西和做好的影片都會放在這裡。
3. 點兩下 `VocalForgeKTVStudio.exe`。第一次啟動會問要不要安裝執行環境，按 **是**，等它下載完。

如果 Windows 或防毒軟體擋下它，請看[常見問題](#-windows-或防毒軟體擋下下載檔)。

想從原始碼執行的話：

```powershell
git clone https://github.com/jackychenlu/vocalforge-ktv-studio.git
cd vocalforge-ktv-studio
py -m pip install customtkinter
py vocalforge_ktv_studio.py
```

## 運作方式 🧭

```mermaid
flowchart TD
    Y["YouTube 網址"] -->|"yt-dlp"| V["影片和 CC 字幕"]
    L["自己的影片<br>和 SRT"] --> V
    V -->|"FFmpeg"| A["音訊"]
    A -->|"audio-separator<br>AI 模型"| S["人聲"]
    A -->|"audio-separator<br>AI 模型"| B["伴奏"]
    S --> K["升降 Key<br>導唱比例"]
    B --> K
    K --> M["合成 KTV 影片<br>MKV 或 MP4"]
    V --> M
    S -.->|"下次直接沿用"| X["已分離的音軌"]
    B -.-> X
    X -.-> K
```

## 換成自己的 key 🎼

1. 在「YouTube 一鍵轉 KTV」或「本地影片轉 KTV」分頁把 **升降 Key** 拉到想要的位置，再開始製作。檔名會加上 key，例如 `歌名_KTV_-3key.mkv`。
2. 想再試別的 key，到「本地影片轉 KTV」分頁加入同一支影片（YouTube 下載的 MP4 在輸出資料夾），改 key 後再按開始。來源影片、AI 模型與輸出資料夾沒變時會直接沿用上次的人聲與伴奏，只重新合成。

## 專案結構 📁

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
  download_integrity.py       下載檔的 TLS、SHA-256 檢查與安全解壓縮
  workflow_service.py         四個分頁的處理流程（不依賴 GUI）
  stem_index.py               記錄已分離的音軌，供重新合成沿用
docs/
  CHANGELOG.md                版本記錄
  FUNCTION_OVERVIEW.md        功能與架構說明
  TODO.md                     未實作項目追蹤
```

## 打包成執行檔 📦

```powershell
py -m pip install --upgrade pyinstaller
py -m PyInstaller --clean VocalForgeKTVStudio.spec
```

請用 spec 檔打包，它保留了 hiddenimports 與路徑設定。輸出在 `dist/VocalForgeKTVStudio.exe`。

## 常見問題 🤔

### ❓ Windows 或防毒軟體擋下下載檔

下載檔沒有用付費憑證簽章，所以 Windows 不知道是誰做的。檔案由 GitHub 直接用這個 repo 的程式碼打包，release 裡的 `SHA256SUMS.txt` 列出檢查碼。

- **Windows 已保護您的電腦：** 按 **其他資訊**，再按 **仍要執行**。
- **[智慧型應用程式控制](https://support.microsoft.com/windows/smart-app-control-faq-285ea03d-fa88-4d56-882e-6698afdb7003)：** 開著時會擋下沒有簽章的程式，也不能只放行其中一個。
- **防毒軟體誤判：** 用 PyInstaller 打包的程式有時會被誤判。請先核對檢查碼，不放心就從原始碼執行，不要為了它關掉防毒軟體。

### ❓ 怎麼移除？

把整個資料夾刪掉就好，做好的影片如果還放在裡面，請先移走。安裝 AI 套件時，pip 還會在 `%LOCALAPPDATA%\pip\Cache` 留下快取，也可以一起刪掉。

### ❓ 啟動時出現 `No module named 'customtkinter'`

從原始碼執行時才會遇到。執行 `py -m pip install customtkinter`，再啟動一次。

### ❓ YouTube 下載出現 429

YouTube 暫時擋下了請求。在「YouTube Cookie」選你目前登入 YouTube 的瀏覽器，再試一次。

### ❓ 分離人聲很慢

用 CPU 跑本來就慢。有 NVIDIA 顯示卡的話，按「檢測 GPU 環境」，再把運算裝置改成 GPU。

### ❓ 環境壞掉，按開始沒反應

按「一鍵修復/初始化環境」重新安裝。

## 安全注意事項 🔒

首次執行會下載 Python embed、FFmpeg 與 pip 並執行；下載走 HTTPS 並啟用 TLS 憑證驗證，解壓縮拒絕 zip-slip 路徑。Python embed 會比對釘選的 SHA-256，不符就停止安裝；FFmpeg／get-pip.py 為上游滾動版本、未釘選 SHA-256，請在可信網路下初始化。下載 YouTube 內容請遵守其服務條款與著作權法。漏洞回報見 [SECURITY.md](SECURITY.md)。

## 開發 🛠️

```powershell
py -m pip install pytest
py -m pytest tests -q
```

測試不需要 GUI、網路或 AI 模型。實際合成影片的測試需要 PATH 中有 `ffmpeg` 與 `ffprobe`，找不到時會略過。

- [docs/FUNCTION_OVERVIEW.md](docs/FUNCTION_OVERVIEW.md)：功能流程與服務架構說明
- [docs/CHANGELOG.md](docs/CHANGELOG.md)：版本記錄
- [docs/TODO.md](docs/TODO.md)：未實作項目追蹤

## 授權 📝

MIT，見 [LICENSE](LICENSE)。第三方元件（FFmpeg、yt-dlp、audio-separator 等）依各自授權。
