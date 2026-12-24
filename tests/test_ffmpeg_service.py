"""FFmpeg 指令組合（不需要 FFmpeg）與實際合成（找不到 FFmpeg 時略過）。"""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from services.ffmpeg_service import FfmpegService

FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
needs_ffmpeg = pytest.mark.skipif(not (FFMPEG and FFPROBE), reason="ffmpeg / ffprobe not installed")


def values_after(cmd: list[str], flag: str) -> list[str]:
    return [cmd[i + 1] for i, part in enumerate(cmd) if part == flag]


@pytest.fixture
def media(tmp_path: Path, make_file) -> dict[str, str]:
    return {
        "video": str(make_file(tmp_path / "影片 A.mp4")),
        "vocal": str(make_file(tmp_path / "vocals.mp3")),
        "instrumental": str(make_file(tmp_path / "instrumental.mp3")),
    }


@pytest.fixture
def recorded(monkeypatch, logs):
    """回傳 (service, commands)；指令只記錄不執行。"""
    svc = FfmpegService(Path("ffmpeg.exe"), logs.append)
    commands: list[list[str]] = []

    def fake_run(cmd, _label):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "", "")

    monkeypatch.setattr(svc, "_run", fake_run)
    return svc, commands


def build(svc: FfmpegService, media: dict[str, str], output: Path, **overrides):
    args = {
        "subtitle": None,
        "fmt": "mkv",
        "track_mode": "dual",
        "vocal_mix": 0.3,
        "force_1080p": False,
    } | overrides
    return svc.build_ktv_video(**media, output=str(output), **args)


def test_dual_track_command(recorded, media, tmp_path):
    svc, commands = recorded
    result = build(svc, media, tmp_path / "out.mkv")
    cmd = commands[0]

    assert result.success and result.path == str(tmp_path / "out.mkv")
    assert values_after(cmd, "-i") == [media["video"], media["vocal"], media["instrumental"]]
    assert values_after(cmd, "-map") == ["0:v", "[mix]", "2:a"]
    assert "weights='0.30 0.70'" in values_after(cmd, "-filter_complex")[0]
    assert values_after(cmd, "-metadata:s:a:0") == ["title=導唱 (人聲30% + 伴奏70%)"]
    assert values_after(cmd, "-metadata:s:a:1") == ["title=伴唱 (純伴奏)"]
    assert values_after(cmd, "-c:v") == ["copy"]
    assert cmd[-1] == str(tmp_path / "out.mkv")


def test_left_instrumental_right_vocal_command(recorded, media, tmp_path):
    svc, commands = recorded
    build(svc, media, tmp_path / "out.mkv", track_mode="lr")
    cmd = commands[0]

    # amerge 依輸入順序決定左右聲道，所以伴奏必須排在人聲前面
    assert values_after(cmd, "-i") == [media["video"], media["instrumental"], media["vocal"]]
    assert "[inst_mono][voc_mono]amerge=inputs=2" in values_after(cmd, "-filter_complex")[0]
    assert values_after(cmd, "-map") == ["0:v", "[lr]"]
    assert values_after(cmd, "-ac") == ["2"]


@pytest.mark.parametrize("track_mode", ["dual", "lr"])
@pytest.mark.parametrize(("fmt", "codec"), [("mkv", "srt"), ("mp4", "mov_text")])
def test_subtitle_uses_its_own_input(recorded, media, tmp_path, make_file, track_mode, fmt, codec):
    svc, commands = recorded
    srt = str(make_file(tmp_path / "字幕.srt"))
    build(svc, media, tmp_path / f"out.{fmt}", subtitle=srt, fmt=fmt, track_mode=track_mode)
    cmd = commands[0]

    subtitle_index = values_after(cmd, "-i").index(srt)
    assert f"{subtitle_index}:0" in values_after(cmd, "-map")
    assert values_after(cmd, "-c:s") == [codec]
    assert ("+faststart" in cmd) == (fmt == "mp4")


def test_missing_subtitle_is_skipped(recorded, media, tmp_path):
    svc, commands = recorded
    result = build(svc, media, tmp_path / "out.mkv", subtitle=str(tmp_path / "none.srt"))
    assert result.success
    assert "-c:s" not in commands[0]
    assert len(values_after(commands[0], "-i")) == 3


def test_force_1080p_reencodes_with_padding(recorded, media, tmp_path):
    svc, commands = recorded
    build(svc, media, tmp_path / "out.mkv", force_1080p=True)
    cmd = commands[0]
    assert values_after(cmd, "-c:v") == ["libx264"]
    vf = values_after(cmd, "-vf")[0]
    assert "scale=1920:1080:force_original_aspect_ratio=decrease" in vf
    assert "pad=1920:1080" in vf


@pytest.mark.parametrize("track_mode", ["dual", "lr"])
@pytest.mark.parametrize(("filters", "expected"), [(" ..C rubberband  A->A ", "rubberband=pitch="), ("", "asetrate=")])
def test_key_change_command(monkeypatch, media, tmp_path, logs, track_mode, filters, expected):
    svc = FfmpegService(Path("ffmpeg.exe"), logs.append)
    commands: list[list[str]] = []

    def fake_run(cmd, _label):
        commands.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, filters, "")

    monkeypatch.setattr(svc, "_run", fake_run)
    assert build(svc, media, tmp_path / "out.mkv", track_mode=track_mode, pitch_shift=-2).success
    assert values_after(commands[-1], "-filter_complex")[0].count(expected) == 2  # 人聲與伴奏都要變調
    assert "降 2 key" in values_after(commands[-1], "-metadata:s:a:0")[0]


def test_missing_input_does_not_run_ffmpeg(recorded, media, tmp_path):
    svc, commands = recorded
    Path(media["vocal"]).unlink()
    result = build(svc, media, tmp_path / "out.mkv")
    assert not result.success
    assert result.error == "missing_files"
    assert commands == []


def test_ffmpeg_failure_reports_last_error_line(monkeypatch, media, tmp_path, logs):
    svc = FfmpegService(Path("ffmpeg.exe"), logs.append)
    monkeypatch.setattr(
        svc, "_run", lambda cmd, _label: subprocess.CompletedProcess(cmd, 1, "", "banner\nInvalid data\n\n")
    )
    result = build(svc, media, tmp_path / "out.mkv")
    assert not result.success
    assert result.error == "Invalid data"


# ---------------------------------------------------------------------------
# 實際執行 FFmpeg；素材全部由 lavfi 合成
# ---------------------------------------------------------------------------


def run_ffmpeg(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run([FFMPEG, "-y", "-v", "error", *args], check=True, capture_output=True)


def probe(path: Path) -> list[dict]:
    out = subprocess.run(
        [FFPROBE, "-v", "error", "-show_streams", "-of", "json", str(path)],
        check=True, capture_output=True, encoding="utf-8",
    ).stdout
    return json.loads(out)["streams"]


def band_level(path: Path, stream: int, channel: int, freq: int) -> float:
    """指定音軌、聲道在 freq 附近的平均音量（dB）。"""
    out = subprocess.run(
        [
            FFMPEG, "-hide_banner", "-i", str(path), "-map", f"0:a:{stream}",
            "-af", f"pan=mono|c0=c{channel},bandpass=f={freq}:w=50,bandpass=f={freq}:w=50,volumedetect",
            "-f", "null", "-",
        ],
        check=True, capture_output=True, encoding="utf-8",
    ).stderr
    return float(out.split("mean_volume:")[1].split("dB")[0])


VOCAL_HZ = 1000
INST_HZ = 300


@pytest.fixture
def real_media(tmp_path: Path) -> dict[str, str]:
    video = tmp_path / "影片 & 測試.mp4"
    run_ffmpeg("-f", "lavfi", "-i", "testsrc=s=320x240:r=10:d=2", "-pix_fmt", "yuv420p", str(video))
    paths = {"video": str(video)}
    for name, freq in (("vocal", VOCAL_HZ), ("instrumental", INST_HZ)):
        out = tmp_path / f"{name}.wav"
        run_ffmpeg("-f", "lavfi", "-i", f"sine=f={freq}:d=2:r=44100", "-ac", "2", str(out))
        paths[name] = str(out)
    return paths


@needs_ffmpeg
@pytest.mark.parametrize(("fmt", "subtitle_codec"), [("mkv", "subrip"), ("mp4", "mov_text")])
def test_real_dual_track_with_subtitle(real_media, tmp_path, logs, fmt, subtitle_codec):
    srt = tmp_path / "字幕.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:01,000\n你好\n", encoding="utf-8")
    out = tmp_path / f"成品_KTV.{fmt}"
    result = build(FfmpegService(Path(FFMPEG), logs.append), real_media, out, subtitle=str(srt), fmt=fmt)

    assert result.success, result.error
    streams = probe(out)
    assert [s["codec_type"] for s in streams] == ["video", "audio", "audio", "subtitle"]
    assert streams[3]["codec_name"] == subtitle_codec
    assert band_level(out, 0, 0, VOCAL_HZ) > -40
    assert band_level(out, 0, 0, INST_HZ) > -40
    assert band_level(out, 1, 0, INST_HZ) - band_level(out, 1, 0, VOCAL_HZ) > 30


@needs_ffmpeg
def test_real_left_right_channels(real_media, tmp_path, logs):
    out = tmp_path / "lr.mkv"
    result = build(FfmpegService(Path(FFMPEG), logs.append), real_media, out, track_mode="lr")

    assert result.success, result.error
    assert band_level(out, 0, 0, INST_HZ) - band_level(out, 0, 0, VOCAL_HZ) > 30
    assert band_level(out, 0, 1, VOCAL_HZ) - band_level(out, 0, 1, INST_HZ) > 30


@needs_ffmpeg
def test_real_force_1080p(real_media, tmp_path, logs):
    out = tmp_path / "hd.mp4"
    result = build(FfmpegService(Path(FFMPEG), logs.append), real_media, out, fmt="mp4", force_1080p=True)

    assert result.success, result.error
    video = probe(out)[0]
    assert (video["width"], video["height"]) == (1920, 1080)


@needs_ffmpeg
def test_real_extract_and_merge(real_media, tmp_path, logs):
    svc = FfmpegService(Path(FFMPEG), logs.append)
    merged = tmp_path / "merged.mp3"
    assert svc.merge_stems([real_media["vocal"], real_media["instrumental"]], str(merged)).success
    assert band_level(merged, 0, 0, VOCAL_HZ) > -40
    assert band_level(merged, 0, 0, INST_HZ) > -40

    extracted = tmp_path / "extracted.mp3"
    assert svc.extract_audio(str(merged), str(extracted)).success
    assert probe(extracted)[0]["codec_name"] == "mp3"

    failed = svc.extract_audio(str(tmp_path / "none.mp4"), str(tmp_path / "x.mp3"))
    assert not failed.success
    assert failed.error


SEMITONE = 2 ** (1 / 12)


@needs_ffmpeg
@pytest.mark.parametrize("has_rubberband", [None, False])  # None：由 FFmpeg 自己回報；False：強制走備用方式
@pytest.mark.parametrize("track_mode", ["dual", "lr"])
@pytest.mark.parametrize("shift", [-5, 4])
def test_real_key_change(real_media, tmp_path, logs, has_rubberband, track_mode, shift):
    svc = FfmpegService(Path(FFMPEG), logs.append)
    svc._has_rubberband = has_rubberband
    out = tmp_path / "key.mkv"
    result = build(svc, real_media, out, track_mode=track_mode, pitch_shift=shift)
    assert result.success, result.error

    voc, inst = (round(freq * SEMITONE**shift) for freq in (VOCAL_HZ, INST_HZ))
    voc_channel = 1 if track_mode == "lr" else 0
    assert band_level(out, 0, voc_channel, voc) - band_level(out, 0, voc_channel, VOCAL_HZ) > 15
    inst_stream = 0 if track_mode == "lr" else 1
    assert band_level(out, inst_stream, 0, inst) - band_level(out, inst_stream, 0, INST_HZ) > 15

    duration = float(subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(out)],
        check=True, capture_output=True, encoding="utf-8",
    ).stdout)
    assert duration == pytest.approx(2, abs=0.15)


@needs_ffmpeg
def test_real_merge_keeps_the_original_loudness(tmp_path, logs):
    freqs = (300, 1000, 3000)
    stems = []
    for freq in freqs:
        stems.append(str(tmp_path / f"{freq}.wav"))
        run_ffmpeg("-f", "lavfi", "-i", f"sine=f={freq}:d=2:r=44100", "-ac", "2", stems[-1])
    merged = tmp_path / "merged.wav"
    assert FfmpegService(Path(FFMPEG), logs.append).merge_stems(stems, str(merged)).success
    for freq, stem in zip(freqs, stems):
        assert band_level(merged, 0, 0, freq) == pytest.approx(band_level(Path(stem), 0, 0, freq), abs=1)
