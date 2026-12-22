"""流程測試：以假服務記錄呼叫順序與參數，不需要 GUI、網路、FFmpeg 或 AI 模型。"""
from dataclasses import replace
from pathlib import Path

import pytest

from services.task_result import TaskResult
from services.workflow_service import CANCELLED, WorkflowService, WorkflowSettings

URL = "https://youtu.be/abcdefghijk"


class FakeServices:
    """同時扮演下載、分離與 FFmpeg 服務。fail 內的步驟會失敗。"""

    def __init__(self, out: Path):
        self.out = out
        self.fail: set[str] = set()
        self.calls: list[tuple[str, dict]] = []
        self.last_downloaded_subtitle: str | None = None
        self.after_separation = lambda: None

    def steps(self) -> list[str]:
        return [name for name, _ in self.calls]

    def kwargs(self, step: str) -> list[dict]:
        return [kwargs for name, kwargs in self.calls if name == step]

    def _record(self, name: str, **kwargs) -> bool:
        self.calls.append((name, kwargs))
        return name not in self.fail

    # DownloadService
    def extract_youtube_video_id(self, _url):
        return "abcdefghijk"

    def download_youtube(self, url, output_dir, mode, download_subtitles):
        if not self._record("download", url=url, mode=mode, subtitles=download_subtitles):
            return None
        video = Path(output_dir) / "Song.mp4"
        video.touch()
        if download_subtitles:
            subtitle = Path(output_dir) / "Song.srt"
            subtitle.touch()
            self.last_downloaded_subtitle = str(subtitle)
        return str(video)

    def pure_download_file(self, url, output_dir, file_type, quality, video_id):
        ok = self._record(f"download_{file_type}", quality=quality, video_id=video_id)
        return TaskResult(success=ok, path=str(Path(output_dir) / f"Song.{file_type}") if ok else None)

    def align_subtitle_filename(self, subtitle, target):
        self._record("align_subtitle", target=target)
        return subtitle

    # SeparationService
    def run_audio_separator(self, input_file, output_dir, **kwargs):
        ok = self._record("separate", input=Path(input_file).name, **kwargs)
        self.after_separation()
        return TaskResult(success=ok)

    def consolidate_stems(self, _audio, _video, _output_dir, fmt):
        ok = self._record("consolidate", fmt=fmt)
        return ("voc", "inst" if ok else None)

    # FfmpegService
    def extract_audio(self, video, output):
        return TaskResult(success=self._record("extract", output=Path(output).name))

    def build_ktv_video(self, **kwargs):
        return TaskResult(success=self._record("mux", **kwargs))


@pytest.fixture
def out(tmp_path) -> Path:
    return tmp_path / "out"


@pytest.fixture
def services(out) -> FakeServices:
    return FakeServices(out)


@pytest.fixture
def settings(out) -> dict:
    """可在測試中途替換的設定，模擬使用者改動介面。"""
    return {
        "value": WorkflowSettings(
            output_dir=str(out), output_format="mp3", device="cpu", model="a.onnx", overlap=0.5, denoise=True,
            video_format="mkv", track_mode="dual", vocal_mix=0.3, force_1080p=False,
            subtitle_mode="none", local_subtitle="",
            download_type="both", download_quality="1080", separate_download=False,
            download_sep_format="wav", download_sep_model="b.onnx",
        )
    }


@pytest.fixture
def change(settings):
    def _change(**overrides) -> None:
        settings["value"] = replace(settings["value"], **overrides)

    return _change


@pytest.fixture
def workflow(services, settings, logs, cancel_event) -> WorkflowService:
    return WorkflowService(
        ffmpeg_svc=services, dl_svc=services, sep_svc=services,
        settings_fn=lambda: settings["value"],
        log_fn=logs.append, progress_fn=lambda *_: None, cancel_event=cancel_event,
    )


# ---------------------------------------------------------------------------
# YouTube 一鍵轉 KTV
# ---------------------------------------------------------------------------


def test_youtube_ktv_runs_every_step(workflow, services, out):
    result = workflow.youtube_ktv(URL)

    assert result == TaskResult(success=True, path=str(out))
    assert services.steps() == ["download", "extract", "separate", "consolidate", "mux"]
    separate = services.kwargs("separate")[0]
    assert separate == {
        "input": "Song_audio.mp3", "fmt": "mp3", "device_str": "cpu",
        "model": "a.onnx", "overlap": 0.5, "denoise": True,
    }
    mux = services.kwargs("mux")[0]
    assert mux["output"] == str(out / "Song_KTV.mkv")
    assert mux["subtitle"] is None
    assert (mux["track_mode"], mux["vocal_mix"], mux["force_1080p"]) == ("dual", 0.3, False)


@pytest.mark.parametrize("step", ["download", "extract", "separate", "consolidate", "mux"])
def test_youtube_ktv_stops_at_the_failed_step(workflow, services, step):
    services.fail = {step}
    assert not workflow.youtube_ktv(URL).success
    assert services.steps()[-1] == step


def test_muxed_subtitle_is_removed_after_mkv(workflow, services, change, out):
    change(subtitle_mode="mux")
    assert workflow.youtube_ktv(URL).success
    assert services.kwargs("mux")[0]["subtitle"] == str(out / "Song.srt")
    assert not (out / "Song.srt").exists()
    assert services.last_downloaded_subtitle is None


@pytest.mark.parametrize(("mode", "fmt", "muxed"), [("mux", "mp4", True), ("srt_only", "mkv", False)])
def test_side_subtitle_is_kept_and_aligned(workflow, services, change, out, mode, fmt, muxed):
    change(subtitle_mode=mode, video_format=fmt)
    assert workflow.youtube_ktv(URL).success
    assert (services.kwargs("mux")[0]["subtitle"] is not None) == muxed
    assert (out / "Song.srt").exists()
    assert services.kwargs("align_subtitle") == [{"target": str(out / f"Song_KTV.{fmt}")}]


# ---------------------------------------------------------------------------
# 本地影片轉 KTV
# ---------------------------------------------------------------------------


def test_local_batch_continues_after_a_failure(workflow, services, make_file, tmp_path, logs):
    videos = [str(make_file(tmp_path / f"{n}.mp4")) for n in ("a", "b")]
    services.fail = {"extract"}
    seen = []
    assert workflow.local_ktv_batch(videos, on_item=seen.append).success
    assert seen == [0, 1]
    assert services.steps() == ["extract", "extract"]
    assert sum("音訊擷取失敗" in line for line in logs) == 2


def test_local_subtitle_prefers_manual_choice(workflow, services, change, make_file, tmp_path):
    video = str(make_file(tmp_path / "a.mp4"))
    workflow.local_ktv_batch([video])
    auto = str(make_file(tmp_path / "a.srt"))
    workflow.local_ktv_batch([video])
    manual = str(make_file(tmp_path / "manual.srt"))
    change(local_subtitle=manual)
    workflow.local_ktv_batch([video])
    assert [mux["subtitle"] for mux in services.kwargs("mux")] == [None, auto, manual]


def test_local_batch_uses_settings_changed_midway(workflow, services, change, make_file, tmp_path):
    videos = [str(make_file(tmp_path / f"{n}.mp4")) for n in ("a", "b")]
    change(device="gpu")
    services.after_separation = lambda: change(device="cpu")  # GPU 失敗時環境服務會改用 CPU
    workflow.local_ktv_batch(videos)
    assert [s["device_str"] for s in services.kwargs("separate")] == ["gpu", "cpu"]


def test_local_batch_stops_when_cancelled(workflow, services, cancel_event, make_file, tmp_path):
    videos = [str(make_file(tmp_path / f"{n}.mp4")) for n in ("a", "b")]
    services.after_separation = cancel_event.set
    workflow.local_ktv_batch(videos)
    assert services.steps().count("separate") == 1


# ---------------------------------------------------------------------------
# 純下載
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("download_type", "expected"),
    [("both", ["download_mp4", "download_mp3"]), ("mp4", ["download_mp4"]), ("mp3", ["download_mp3"])],
)
def test_pure_download_types(workflow, services, change, out, download_type, expected):
    change(download_type=download_type, download_quality="720")
    assert workflow.pure_download(URL) == TaskResult(success=True, path=str(out))
    assert services.steps() == expected
    assert services.calls[0][1] == {"quality": "720", "video_id": "abcdefghijk"}


def test_pure_download_separates_the_downloaded_mp3(workflow, services, change):
    change(separate_download=True)
    assert workflow.pure_download(URL).success
    separate = services.kwargs("separate")[0]
    assert (separate["input"], separate["fmt"], separate["model"]) == ("Song.mp3", "wav", "b.onnx")


@pytest.mark.parametrize("overrides", [{"download_type": "mp4"}, {}])
def test_pure_download_without_mp3_skips_separation(workflow, services, change, overrides):
    services.fail = {"download_mp3"}
    change(separate_download=True, **overrides)
    workflow.pure_download(URL)
    assert "separate" not in services.steps()


def test_pure_download_reports_failed_types(workflow, services):
    services.fail = {"download_mp4", "download_mp3"}
    assert workflow.pure_download(URL).error == "MP4, MP3"


def test_pure_download_cancelled(workflow, services, change, cancel_event):
    change(separate_download=True)
    cancel_event.set()
    assert workflow.pure_download(URL).error == CANCELLED
    assert "separate" not in services.steps()


# ---------------------------------------------------------------------------
# 批量分離
# ---------------------------------------------------------------------------


def test_separate_batch_skips_missing_files(workflow, services, make_file, tmp_path, out):
    files = [str(tmp_path / "gone.mp3"), str(make_file(tmp_path / "a.mp3"))]
    assert workflow.separate_batch(files) == TaskResult(success=True, path=str(out))
    assert [s["input"] for s in services.kwargs("separate")] == ["a.mp3"]


def test_separate_batch_cancelled(workflow, services, cancel_event, make_file, tmp_path):
    files = [str(make_file(tmp_path / f"{n}.mp3")) for n in ("a", "b")]
    services.after_separation = cancel_event.set
    assert workflow.separate_batch(files).error == CANCELLED
    assert len(services.kwargs("separate")) == 1
