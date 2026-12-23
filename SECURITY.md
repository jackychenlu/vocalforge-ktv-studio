# 安全政策 / Security Policy

## 回報漏洞
請透過 GitHub Security Advisories（repo 的 Security 分頁）私下回報，不要公開開 issue 貼出可利用細節或任何密鑰。

## 下載完整性
本工具會在首次執行時下載 Python embed、FFmpeg 與 pip 並執行。所有下載都走 HTTPS 且啟用 TLS 憑證與主機名驗證（`services/download_integrity.py`）；解壓縮會拒絕跳出目標目錄的 zip 條目（zip-slip）。

- **Python embed**：釘選版本與 SHA-256（`services/environment_service.py` 的 `PYTHON_EMBED_BUILDS`），不符就停止安裝。
- **FFmpeg 與 get-pip.py**：維護者選擇自動下載上游最新版，不釘選固定版本（2026-12-23，見 #6）。內容會變動，所以無法比對 SHA-256，只依賴 TLS。使用者應只在可信網路下進行首次環境初始化。

## 注意
- 下載 YouTube 內容請遵守 YouTube 服務條款與著作權法，僅處理你有權使用的內容。
- 不要把 cookie、token 或任何憑證提交進 repo。
