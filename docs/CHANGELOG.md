# Changelog

## 2.12.0

第一個提供下載檔的版本。

### 新功能

- 升降 Key：KTV 影片可調 ±6 個半音，速度不變，人聲與伴奏一起變調；變調版另存成 `_KTV_+2key` 這類檔名。
- 換 key、導唱比例、音軌模式或影片格式時，沿用輸出資料夾裡已分離的音軌，不再重跑 AI 分離。

### 變更

- 批次處理有檔案失敗時會列出檔名，不再一律顯示「已完成」；取消時不再跳出完成訊息。

- 下載內建 Python 後會比對釘選的 SHA-256，不符就停止安裝。
- 最低 Python 版本統一為 3.11，內建 Python 改為下載 3.11.9（備用 3.12.7）。已安裝 3.10 的電腦按「一鍵修復/初始化環境」時會更換，並重新安裝 AI 組件與 yt-dlp。

### 修正

- Demucs 多音軌合併成伴奏時音量不再變小（原本 4 音軌模型約小 10 dB）。
- MDX 模型不相容時會真的改用 `htdemucs.yaml` 重試（原本引用不存在的變數而中止）。
- 歌名含有 Piano、Bass、(Vocals) 等字樣時，不再把原始音檔混進伴奏或誤認成人聲。
- 檔名含連續底線或以底線開頭時（YouTube 影片 ID 可能如此），能找到 audio-separator 改寫過檔名的輸出。
- 檢測 GPU 環境時，沒有安裝套件會提示「一鍵修復」，不再誤報成 CPU 版本。
- 清洗字幕時保留 `I <3 you` 這類文字，不再連同時間軸一起刪除。
- 純下載分頁補上 yt-dlp 的 `--remote-components ejs:github`。

### 開發

- 四個分頁的處理流程移到 `services/workflow_service.py`，GPU 檢測移到 `EnvironmentService.diagnose_gpu()`，主程式只負責畫面與事件。
- `EnvironmentService` 不再匯入 Tkinter：確認與選擇安裝模式改由 `confirm_fn`、`choose_install_mode_fn` 傳入。
- 新增下載、分離、合成與任務管理的測試，不需要 GUI、網路或 AI 模型。
- 新增 GitHub Actions：在 Windows 上執行 pytest 與 ruff；ruff 規則寫在 `ruff.toml`。
- 新增發佈流程：打包 EXE 並試跑第一次啟動，推送版本標籤時放進草稿 release。打包不再使用 UPX，減少防毒軟體誤判。

## 2.11.0

架構重構版。主程式由單一 3300 行大類別拆分為服務層架構。

### 架構

- `VocalForgeStudioApp` 精簡至約 1270 行，只保留 GUI 建構與事件入口。
- 新增 `services/ffmpeg_service.py`：所有 FFmpeg 操作集中管理，字幕 input index 改為動態計算。
- 新增 `services/download_service.py`：yt-dlp 下載、字幕下載、JS runtime 偵測、cookie 設定。
- 新增 `services/separation_service.py`：audio-separator 執行、多音軌合併、暫存檔清理。
- 新增 `services/environment_service.py`：可攜式環境部署、AI 套件安裝、GPU 偵測與修復。
- 所有服務方法統一回傳 `TaskResult`。

### 新功能

- Tab 3（本地影片轉 KTV）新增字幕導入列：可手動選擇 `.srt`，或自動比對影片同名 `.srt`。

### 改善

- 環境安裝 pip 寫入階段新增 heartbeat log（每 20 秒），避免使用者誤判卡死。
- `_start_async_setup` 改用 `runner.start()`，背景執行緒統一由 TaskRunner 管理。
- 移除未使用的 import（`ttk`、`threading`、`urllib.request`、`zipfile`、`shutil` 等）。

## 2.10.1

- 專案產品化命名為 VocalForge KTV Studio。
- 主程式改名為 `vocalforge_ktv_studio.py`。
- 打包輸出名稱改為 `VocalForgeKTVStudio.exe`。
- 新增 `README.md` 與 `docs/FUNCTION_OVERVIEW.md`。
- `TaskResult` 移至 `services/task_result.py`，作為後續服務層共用結果物件。
- 修正純下載流程的成功/失敗判斷。
- 修正 `download_youtube` MP3 下載 tuple 判斷問題。
- 純下載分頁的彈窗與開啟資料夾流程改由 Tkinter 主執行緒執行。

## 2.10.0

- 整合 YouTube 下載、AI 音訊分離與 KTV 影片合成。
- 支援 CPU / NVIDIA GPU 運算環境。
- 支援 MKV / MP4 與 YouTube CC 字幕封裝。
