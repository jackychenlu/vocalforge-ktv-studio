"""用假的 audio_separator 套件執行真正的子程序，不需要 AI 模型。"""
import sys
from pathlib import Path

import pytest

from services.separation_service import SeparationService
from services.task_result import TaskResult

# 行為由模型名稱決定，輸出檔內容是收到的參數
FAKE_CLI = """
import re
import sys
from pathlib import Path

def sanitize(name):  # audio-separator 的 CommonSeparator.sanitize_filename
    return re.sub(r"_+", "_", re.sub(r'[<>:"/\\\\|?*]', "_", name)).strip("_. ")

def main():
    args = sys.argv[1:]
    opts = {args[i]: args[i + 1] for i in range(1, len(args) - 1) if args[i].startswith("-")}
    model = opts["-m"]
    if model.startswith("broken"):
        print("Unsupported Model File: parameters for MD5 hash " + "a" * 32 + " could not be found")
        sys.exit(1)
    if model.startswith("crash"):
        sys.exit(3)
    if model.startswith("silent"):
        return
    if model.startswith("newgpu"):
        print("RuntimeError: no kernel image is available for execution")
        return
    stems = ["Vocals", "Bass", "Drums", "Other"] if model.endswith(".yaml") else ["Vocals", "Instrumental"]
    for stem in stems:
        name = f"{sanitize(Path(args[0]).stem)}_({stem})_{Path(model).stem}.{opts['--output_format']}"
        Path(opts["--output_dir"], name).write_text(" ".join(args), encoding="utf-8")
"""


class FakeEnv:
    def __init__(self, lib_dir: Path, ready: bool = True):
        self.lib_dir = lib_dir
        self.ready = ready

    def fix_python_pth(self) -> None:
        pass

    def ensure_runtime_stack_ready(self, device: str) -> tuple[bool, str, Path]:
        return self.ready, device, self.lib_dir

    def build_python_env(self, lib_dir: Path, include_gpu_runtime: bool = False) -> dict:
        import os

        return os.environ | {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}


class FakeFfmpeg:
    def __init__(self, succeed: bool = True):
        self.succeed = succeed
        self.merged: list[str] = []

    def merge_stems(self, stems: list[str], output: str) -> TaskResult:
        self.merged = sorted(Path(s).name for s in stems)
        if not self.succeed:
            return TaskResult(success=False, error="boom")
        Path(output).write_bytes(b"merged")
        return TaskResult(success=True, path=output)


@pytest.fixture
def lib_dir(tmp_path: Path) -> Path:
    package = tmp_path / "lib" / "audio_separator" / "utils"
    package.mkdir(parents=True)
    (package.parent / "__init__.py").touch()
    (package / "__init__.py").touch()
    (package / "cli.py").write_text(FAKE_CLI, encoding="utf-8")
    return tmp_path / "lib"


@pytest.fixture
def make_service(tmp_path, lib_dir, logs, cancel_event):
    def _make(ready: bool = True, ffmpeg: FakeFfmpeg | None = None) -> SeparationService:
        return SeparationService(
            local_python=Path(sys.executable),
            models_dir=tmp_path / "models",
            log_fn=logs.append,
            cancel_event=cancel_event,
            subp_flags=0,
            env_service=FakeEnv(lib_dir, ready),
            ffmpeg_svc=ffmpeg or FakeFfmpeg(),
        )

    return _make


@pytest.fixture
def out(tmp_path: Path) -> Path:
    path = tmp_path / "輸出 dir"
    path.mkdir()
    return path


def separate(svc: SeparationService, audio: Path, out: Path, model: str, **overrides) -> TaskResult:
    args = {"fmt": "mp3", "device_str": "cpu", "overlap": 0.5, "denoise": True} | overrides
    return svc.run_audio_separator(str(audio), str(out), model=model, **args)


def test_mdx_arguments(make_service, make_file, out):
    audio = make_file(out / "歌曲_audio.mp3")
    assert separate(make_service(), audio, out, "UVR_HQ_3.onnx (推薦)").success

    args = (out / "歌曲_audio_(Vocals)_UVR_HQ_3.mp3").read_text(encoding="utf-8")
    assert "-m UVR_HQ_3.onnx --model_file_dir" in args
    assert "--mdx_overlap 0.5" in args
    assert "--mdx_batch_size 1" in args
    assert "--mdx_enable_denoise" in args
    assert "--demucs" not in args
    assert "--use_autocast" not in args


def test_demucs_arguments_on_gpu(make_service, make_file, out):
    audio = make_file(out / "song.mp3")
    assert separate(make_service(), audio, out, "htdemucs.yaml", device_str="gpu").success
    args = (out / "song_(Vocals)_htdemucs.mp3").read_text(encoding="utf-8")
    assert "--demucs_shifts 2" in args
    assert "--use_autocast" in args
    assert "--mdx" not in args


def test_unsupported_mdx_model_falls_back_to_demucs(make_service, make_file, out):
    audio = make_file(out / "song.mp3")
    assert separate(make_service(), audio, out, "broken.onnx").success
    assert (out / "song_(Vocals)_htdemucs.mp3").exists()


@pytest.mark.parametrize("model", ["a.onnx", "htdemucs.yaml"])
@pytest.mark.parametrize("name", ["Song__abcdefghi_", "_intro", "a__b", "___"])
def test_names_rewritten_by_audio_separator(make_service, make_file, out, name, model):
    audio = make_file(out / f"{name}_audio.mp3")
    keep = make_file(out / "其他檔案.mp3")
    ffmpeg = FakeFfmpeg()
    svc = make_service(ffmpeg=ffmpeg)

    assert separate(svc, audio, out, model).success
    voc, inst = svc.consolidate_stems(str(audio), f"{name}.mp4", str(out), "mp3")

    assert voc and inst
    assert {p.name for p in out.iterdir()} == {Path(voc).name, Path(inst).name, keep.name}


@pytest.mark.parametrize(
    ("model", "error"),
    [
        ("broken.yaml", "unsupported_model"),
        ("crash.onnx", "process_failed"),
        ("silent.onnx", "missing_output"),
        ("newgpu.onnx", "gpu_kernel"),
    ],
)
def test_failures_are_reported(make_service, make_file, out, model, error):
    result = separate(make_service(), make_file(out / "song.mp3"), out, model)
    assert not result.success
    assert result.error == error


def test_runtime_not_ready_stops_before_running(make_service, make_file, out):
    result = separate(make_service(ready=False), make_file(out / "song.mp3"), out, "a.onnx")
    assert result.error == "runtime_not_ready"
    assert [p.name for p in out.iterdir()] == ["song.mp3"]


def test_cancelled(make_service, make_file, out, cancel_event):
    cancel_event.set()
    result = separate(make_service(), make_file(out / "song.mp3"), out, "broken.onnx")
    assert result.error == "cancelled"


def test_consolidate_mdx_renames_and_cleans(make_service, make_file, out):
    audio = make_file(out / "Song_ID_audio.mp3")
    make_file(out / "Song_ID_audio_(Vocals)_m.mp3", b"voc")
    make_file(out / "Song_ID_audio_(Instrumental)_m.mp3", b"inst")
    make_file(out / "Song_ID_vocals.mp3", b"old")
    video = make_file(out / "Song_ID.mp4")
    other = make_file(out / "Another.mp3")

    voc, inst = make_service().consolidate_stems(str(audio), str(video), str(out), "mp3")

    assert Path(voc).read_bytes() == b"voc"
    assert Path(inst).read_bytes() == b"inst"
    assert {p.name for p in out.iterdir()} == {
        "Song_ID_vocals.mp3", "Song_ID_instrumental.mp3", video.name, other.name,
    }


def test_consolidate_demucs_merges_stems(make_service, make_file, out):
    audio = make_file(out / "song_audio.wav")
    for stem in ("Vocals", "Bass", "Drums", "Other"):
        make_file(out / f"song_audio_({stem})_htdemucs.wav")
    ffmpeg = FakeFfmpeg()

    voc, inst = make_service(ffmpeg=ffmpeg).consolidate_stems(str(audio), "song.mp4", str(out), "wav")

    assert ffmpeg.merged == [f"song_audio_({s})_htdemucs.wav" for s in ("Bass", "Drums", "Other")]
    assert {p.name for p in out.iterdir()} == {Path(voc).name, Path(inst).name}


@pytest.mark.parametrize("title", ["My_Piano_Cover", "Song_(Other)_ver", "Take_Bass_2"])
def test_demucs_merge_ignores_stem_words_in_the_title(make_service, make_file, out, title):
    audio = make_file(out / f"{title}_audio.mp3")
    for stem in ("Vocals", "Bass", "Drums", "Other"):
        make_file(out / f"{title}_audio_({stem})_htdemucs.mp3")
    ffmpeg = FakeFfmpeg()

    make_service(ffmpeg=ffmpeg).consolidate_stems(str(audio), f"{title}.mp4", str(out), "mp3")

    assert ffmpeg.merged == [f"{title}_audio_({s})_htdemucs.mp3" for s in ("Bass", "Drums", "Other")]


def test_vocals_and_instrumental_words_in_the_title(make_service, make_file, out):
    title = "Song_(Vocals)_(Instrumental)"
    audio = make_file(out / f"{title}_audio.mp3", b"source")
    make_file(out / f"{title}_audio_(Vocals)_m.mp3", b"voc")
    make_file(out / f"{title}_audio_(Instrumental)_m.mp3", b"inst")

    voc, inst = make_service().consolidate_stems(str(audio), f"{title}.mp4", str(out), "mp3")

    assert Path(voc).read_bytes() == b"voc"
    assert Path(inst).read_bytes() == b"inst"


def test_consolidate_reports_missing_stems(make_service, make_file, out):
    audio = make_file(out / "song_audio.mp3")
    assert make_service().consolidate_stems(str(audio), "song.mp4", str(out), "mp3") == (None, None)


def test_consolidate_reports_failed_merge(make_service, make_file, out):
    audio = make_file(out / "song_audio.mp3")
    make_file(out / "song_audio_(Vocals)_htdemucs.mp3")
    make_file(out / "song_audio_(Bass)_htdemucs.mp3")
    voc, inst = make_service(ffmpeg=FakeFfmpeg(succeed=False)).consolidate_stems(
        str(audio), "song.mp4", str(out), "mp3"
    )
    assert voc is not None
    assert inst is None


@pytest.mark.parametrize(
    ("stem", "expected"),
    [('a/b:c*?"<>|d', "a_b_c_d"), ("  __ ", "audio"), ("中文 歌名", "中文_歌名"), ("x" * 100, "x" * 60)],
)
def test_sanitize_filename(stem, expected):
    assert SeparationService._sanitize_filename(stem) == expected
