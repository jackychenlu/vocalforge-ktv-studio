"""四個分頁的處理流程，不依賴 Tkinter。

流程只負責依序呼叫各服務並回報 log 與進度；彈窗、開啟資料夾與按鈕狀態由介面處理。
"""
from __future__ import annotations

import os
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

from services.stem_index import StemIndex
from services.task_result import TaskResult

if TYPE_CHECKING:
    from services.download_service import DownloadService
    from services.ffmpeg_service import FfmpegService
    from services.separation_service import SeparationService

CANCELLED = "cancelled"


@dataclass(frozen=True)
class WorkflowSettings:
    output_dir: str
    # 分離
    output_format: str
    device: str
    model: str
    overlap: float
    denoise: bool
    # KTV 影片
    video_format: str
    track_mode: str
    vocal_mix: float
    force_1080p: bool
    subtitle_mode: str  # none / srt_only / mux
    local_subtitle: str
    pitch_shift: int  # 半音，-6 到 6；0 為原 key
    # 純下載
    download_type: str  # both / mp3 / mp4
    download_quality: str
    separate_download: bool
    download_sep_format: str
    download_sep_model: str


class WorkflowService:
    """所有流程回傳 TaskResult；成功時 path 是輸出資料夾。"""

    def __init__(
        self,
        ffmpeg_svc: FfmpegService,
        dl_svc: DownloadService,
        sep_svc: SeparationService,
        settings_fn: Callable[[], WorkflowSettings],
        log_fn: Callable[[str], None],
        progress_fn: Callable[[int, str], None],
        cancel_event: threading.Event,
    ):
        self._ffmpeg = ffmpeg_svc
        self._dl = dl_svc
        self._sep = sep_svc
        # 每個步驟都重新讀取：使用者可以在批次途中改設定，GPU 失敗時裝置也會被改成 CPU
        self._settings = settings_fn
        self.log = log_fn
        self._progress = progress_fn
        self.cancel_event = cancel_event

    # ------------------------------------------------------------------
    # 共用步驟
    # ------------------------------------------------------------------

    def _separate(
        self, audio: str, output_dir: str, fmt: str | None = None, model: str | None = None
    ) -> TaskResult:
        s = self._settings()
        return self._sep.run_audio_separator(
            audio, output_dir,
            fmt=fmt or s.output_format,
            device_str=s.device,
            model=model or s.model,
            overlap=s.overlap,
            denoise=s.denoise,
        )

    def _consolidate(self, audio: str, video: str, output_dir: str) -> tuple[str | None, str | None]:
        return self._sep.consolidate_stems(audio, video, output_dir, fmt=self._settings().output_format)

    def _build_video(
        self, video: str, vocal: str, instrumental: str, subtitle: str | None, output: Path, fmt: str
    ) -> TaskResult:
        s = self._settings()
        return self._ffmpeg.build_ktv_video(
            video=video, vocal=vocal, instrumental=instrumental,
            subtitle=subtitle, output=str(output), fmt=fmt,
            track_mode=s.track_mode, vocal_mix=s.vocal_mix, force_1080p=s.force_1080p,
            pitch_shift=s.pitch_shift,
        )

    def _output_file(self, output_dir: str, stem: str, fmt: str) -> Path:
        """變調版另外命名，同一首歌可以同時保留好幾個 key。"""
        shift = self._settings().pitch_shift
        suffix = f"_{shift:+d}key" if shift else ""
        return Path(output_dir) / f"{stem}_KTV{suffix}.{fmt}"

    def _separation_options(self) -> dict[str, object]:
        s = self._settings()
        return {"format": s.output_format, "model": s.model, "overlap": s.overlap, "denoise": s.denoise}

    # ------------------------------------------------------------------
    # YouTube 一鍵轉 KTV
    # ------------------------------------------------------------------

    def youtube_ktv(self, url: str) -> TaskResult:
        settings = self._settings()
        output_dir = settings.output_dir
        subtitle_mode = settings.subtitle_mode
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        self._dl.last_downloaded_subtitle = None

        self.log(f"--- 正在處理 YouTube 影片: {url} ---")
        self._progress(10, "正在獲取影片資訊")
        if subtitle_mode == "srt_only":
            self.log("📝 字幕模式：只抓 SRT，不封裝進成品")
        elif subtitle_mode == "mux":
            self.log("📝 字幕模式：抓字幕並合成到成品")

        # 1. 僅下載 MP4 (影像+音訊)，節省頻寬
        video_file = cast("str | None", self._dl.download_youtube(
            url, output_dir, mode="mp4",
            download_subtitles=(subtitle_mode in ("srt_only", "mux")),
        ))
        if not video_file:
            self.log("❌ YouTube 影片下載失敗。")
            return TaskResult(success=False, error="download_failed")

        # 2. 從 MP4 中擷取 MP3 音訊進行分離，避免二次下載
        self._progress(30, "正在從影片擷取音訊")
        self.log("  > 正在從下載的影片中擷取音訊...")
        video_path = Path(video_file)
        audio_file = str(video_path.parent / f"{video_path.stem}_audio.mp3")
        extracted = self._ffmpeg.extract_audio(video_file, audio_file)
        if not extracted.success:
            self.log(f"  ❌ 音訊擷取失敗: {extracted.error}")
            return TaskResult(success=False, error="extract_failed")
        self.log(f"  ✅ 音訊擷取完成: {os.path.basename(audio_file)}")

        # 3. 執行分離
        self._progress(40, "正在分離人聲與伴奏")
        options = self._separation_options()
        if not self._separate(audio_file, output_dir).success:
            self.log("❌ 音訊分離失敗。")
            return TaskResult(success=False, error="separation_failed")
        self.log("📦 正在整理並重新命名產出檔案...")
        vocal, instrumental = self._consolidate(audio_file, video_file, output_dir)
        if not (vocal and instrumental):
            self.log("❌ 找不到分離後的必要檔案 (人聲或伴奏)。")
            return TaskResult(success=False, error="missing_stems")
        StemIndex(output_dir, self.log).remember(video_file, options, vocal, instrumental)

        # 4. 合成 KTV 影片
        fmt = self._settings().video_format
        self._progress(80, f"正在合成 {fmt.upper()} 伴唱帶")
        output_file = self._output_file(output_dir, video_path.stem, fmt)
        subtitle = self._dl.last_downloaded_subtitle if subtitle_mode == "mux" else None
        if not self._build_video(video_file, vocal, instrumental, subtitle, output_file, fmt).success:
            self.log(f"❌ {fmt.upper()} 合成失敗。")
            return TaskResult(success=False, error="mux_failed")

        self.log(f"✅ 成功生成 {fmt.upper()} 伴唱帶: {output_file.name}")
        self._finish_subtitle(output_file, muxed_in_mkv=bool(subtitle) and fmt.upper() == "MKV")
        self._progress(100, "處理完成")
        return TaskResult(success=True, path=output_dir)

    def _finish_subtitle(self, output_file: Path, muxed_in_mkv: bool) -> None:
        srt_path = self._dl.last_downloaded_subtitle
        if not srt_path:
            return
        if not muxed_in_mkv:
            self._dl.last_downloaded_subtitle = self._dl.align_subtitle_filename(srt_path, str(output_file))
            return
        # 字幕已封裝進 MKV，刪除旁掛 SRT 避免播放器重複載入兩條字幕
        try:
            if os.path.exists(srt_path):
                os.remove(srt_path)
                self.log(f"  🗑️ 字幕已封裝於 MKV 內，移除旁掛 SRT：{os.path.basename(srt_path)}")
        except OSError as e:
            self.log(f"  ⚠️ 移除旁掛 SRT 失敗：{e}")
        self._dl.last_downloaded_subtitle = None

    # ------------------------------------------------------------------
    # 本地影片轉 KTV
    # ------------------------------------------------------------------

    def local_ktv_batch(
        self, videos: Sequence[str], on_item: Callable[[int], None] = lambda _index: None
    ) -> TaskResult:
        """有影片沒完成時 success 為 False：取消時 error 是 CANCELLED，否則是失敗的檔名。"""
        output_dir = self._settings().output_dir
        os.makedirs(output_dir, exist_ok=True)
        total = len(videos)
        failed: list[str] = []
        for i, video in enumerate(videos):
            if self.cancel_event.is_set():
                self.log("🛑 批次處理已中止。")
                break
            self.log(f"\n--- 正在處理 ({i + 1}/{total}): {os.path.basename(video)} ---")
            on_item(i)
            if not self._local_ktv(video, output_dir, i, total):
                failed.append(os.path.basename(video))

        if self.cancel_event.is_set():
            return TaskResult(success=False, path=output_dir, error=CANCELLED)
        self._progress(100, "批次處理完成")
        self.log("\n✨ 所有影片批次處理任務已結束！")
        return self._batch_result(failed, output_dir)

    def _batch_result(self, failed: list[str], output_dir: str) -> TaskResult:
        if failed:
            self.log(f"⚠️ {len(failed)} 個檔案沒有完成：{', '.join(failed)}")
            return TaskResult(success=False, path=output_dir, error="\n".join(failed))
        return TaskResult(success=True, path=output_dir)

    def _local_ktv(self, video: str, output_dir: str, index: int, total: int) -> bool:
        def progress(fraction: float, text: str) -> None:
            self._progress(int(index / total * 100) + int(int(100 / total) * fraction), f"{text} ({index + 1}/{total})")

        stem = Path(video).stem
        if not os.path.exists(video):
            self.log(f"⚠️ 找不到檔案: {video}")
            return False

        stems = StemIndex(output_dir, self.log)
        options = self._separation_options()
        reusable = stems.find(video, options)
        if reusable:
            self.log("  ⚡ 這支影片已經分離過，直接沿用人聲與伴奏，只重新合成影片。")
            vocal, instrumental = reusable
        else:
            separated = self._separate_local_video(video, output_dir, progress)
            if not separated:
                return False
            vocal, instrumental = separated
            stems.remember(video, options, vocal, instrumental)

        fmt = self._settings().video_format
        progress(0.8, f"正在合成 {fmt.upper()}")
        output_file = self._output_file(output_dir, stem, fmt)
        subtitle = self._find_local_subtitle(video)
        if subtitle:
            self.log(f"  > 套用字幕: {os.path.basename(subtitle)}")
        if not self._build_video(video, vocal, instrumental, subtitle, output_file, fmt).success:
            self.log(f"❌ {stem} {fmt.upper()} 合成失敗。")
            return False
        self.log(f"✅ 成功生成 {fmt.upper()}: {output_file.name}")
        return True

    def _separate_local_video(
        self, video: str, output_dir: str, progress: Callable[[float, str], None]
    ) -> tuple[str, str] | None:
        stem = Path(video).stem
        temp_audio = str(Path(output_dir) / f"{stem}_temp_audio.mp3")

        # 1. 擷取音訊
        progress(0.1, "正在擷取音訊")
        self.log("  > 正在從影片擷取音訊...")
        extracted = self._ffmpeg.extract_audio(video, temp_audio)
        if not extracted.success:
            self.log(f"  ❌ 音訊擷取失敗: {extracted.error}")
            return None

        # 2. 執行分離
        progress(0.3, "正在 AI 分離")
        if not self._separate(temp_audio, output_dir).success:
            self.log(f"❌ {stem} 音訊分離失敗。")
            return None
        self.log("  > 正在整理產出檔案...")
        vocal, instrumental = self._consolidate(temp_audio, video, output_dir)
        if not (vocal and instrumental):
            self.log(f"❌ {stem} 找不到分離後的必要檔案。")
            return None
        return vocal, instrumental

    def _find_local_subtitle(self, video: str) -> str | None:
        """優先使用手動選擇的字幕；否則自動比對影片同名 .srt。"""
        manual = self._settings().local_subtitle.strip()
        if manual and os.path.exists(manual):
            return manual
        auto = Path(video).parent / f"{Path(video).stem}.srt"
        return str(auto) if auto.exists() else None

    # ------------------------------------------------------------------
    # YouTube 純下載
    # ------------------------------------------------------------------

    def pure_download(self, url: str) -> TaskResult:
        """失敗時 error 是下載失敗的格式（例如 "MP4, MP3"），取消時是 CANCELLED。"""
        s = self._settings()
        output_dir = s.output_dir
        os.makedirs(output_dir, exist_ok=True)
        self.log(
            f"🚀 開始下載任務 (格式: {s.download_type.upper()}，畫質: {s.download_quality}，"
            f"音訊分離: {'是' if s.separate_download else '否'})..."
        )

        # 檔名包含影片 ID，避免同名影片撞名或誤拿舊檔
        video_id = self._dl.extract_youtube_video_id(url)
        results: dict[str, TaskResult] = {}
        for file_type in ("mp4", "mp3"):
            if s.download_type in ("both", file_type):
                self.log(f"  > 正在下載 {file_type.upper()}...")
                results[file_type] = self._dl.pure_download_file(
                    url, output_dir, file_type, s.download_quality, video_id=video_id
                )

        if self.cancel_event.is_set():
            self.log("\n🛑 任務已取消。")
            return TaskResult(success=False, error=CANCELLED)

        if s.separate_download:
            self._separate_downloaded_mp3(results.get("mp3"), output_dir)

        failed = ", ".join(name.upper() for name, result in results.items() if not result.success)
        if failed:
            self.log(f"\n⚠️ 部分任務未完成：{failed} 下載失敗，請查看日誌。")
            return TaskResult(success=False, error=failed)
        self.log("\n✅ 所有任務已全部完成！")
        return TaskResult(success=True, path=output_dir)

    def _separate_downloaded_mp3(self, mp3: TaskResult | None, output_dir: str) -> None:
        if mp3 is None:
            self.log("\n⚠️ 音訊分離需要 MP3 檔案。請選擇「MP3 + MP4」或「僅 MP3」以啟用分離。")
            return
        self.log("\n🎵 開始 AI 音訊分離（人聲／伴奏）...")
        # 僅使用本次下載回傳的明確路徑，避免拿到輸出資料夾內的舊 MP3
        if not (mp3.success and mp3.path):
            self.log("  ⚠️ 找不到剛下載的 MP3 檔案，跳過音訊分離。")
            return
        self.log(f"  > 正在分離: {Path(mp3.path).name}")
        s = self._settings()
        if self._separate(mp3.path, output_dir, fmt=s.download_sep_format, model=s.download_sep_model).success:
            self.log("  ✅ 音訊分離完成！")
        else:
            self.log("  ❌ 音訊分離失敗，請檢查日誌。")

    # ------------------------------------------------------------------
    # 本地音檔批量分離
    # ------------------------------------------------------------------

    def separate_batch(self, files: Sequence[str]) -> TaskResult:
        output_dir = self._settings().output_dir
        Path(output_dir).mkdir(parents=True, exist_ok=True)
        total = len(files)
        failed: list[str] = []
        for i, input_file in enumerate(files):
            if self.cancel_event.is_set():
                self.log("🛑 批次分離已中止。")
                break
            if not os.path.exists(input_file):
                self.log(f"⚠️ 找不到檔案: {input_file}")
                failed.append(os.path.basename(input_file))
                continue
            name = os.path.basename(input_file)
            self.log(f"--- 正在處理 ({i + 1}/{total}): {name} ---")
            self._progress(int(i / total * 100), f"正在處理 {i + 1}/{total}")
            if self._separate(input_file, output_dir).success:
                self.log(f"✅ 檔案處理完成: {name}")
            else:
                self.log(f"❌ 檔案處理失敗: {name}，請檢查上方日誌。")
                failed.append(name)

        if self.cancel_event.is_set():
            return TaskResult(success=False, error=CANCELLED)
        self._progress(100, "全部完成")
        return self._batch_result(failed, output_dir)
