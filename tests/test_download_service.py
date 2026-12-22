"""用假的 yt-dlp 腳本執行真正的子程序，不連網。"""
import json
import sys
from pathlib import Path

import pytest

from services.download_service import DownloadService

URL = "https://www.youtube.com/watch?v=abcdefghijk"
VIDEO_ID = "abcdefghijk"

# 依 config.json 決定行為，並把收到的參數逐行寫進 calls.jsonl
FAKE_YTDLP = """
import json, sys
from pathlib import Path

here = Path(__file__).parent
config = json.loads((here / "config.json").read_text(encoding="utf-8"))
args = sys.argv[1:]
with open(here / "calls.jsonl", "a", encoding="utf-8") as fh:
    fh.write(json.dumps(args) + "\\n")

def opt(name):
    return args[args.index(name) + 1] if name in args else None

if "--print" in args:
    print(config.get("title", ""))
elif "--dump-single-json" in args:
    print(json.dumps(config.get("metadata", {})))
elif "--sub-langs" in args:
    lang = opt("--sub-langs")
    if lang in config.get("subtitles", {}):
        path = Path(opt("-o").replace("%(ext)s", f"{lang}.srt"))
        path.write_text(config["subtitles"][lang], encoding="utf-8")
else:
    if config.get("fail_primary") and "--recode-video" not in args:
        print("ERROR: Requested format is not available")
        sys.exit(1)
    print("[download]  50.0% of 1.00MiB")
    ext = "mp3" if "-x" in args else "mp4"
    Path(opt("-o").replace("%(ext)s", ext).replace("%(title).80s", "title")).write_bytes(b"media")
"""


@pytest.fixture
def fake_dir(tmp_path: Path) -> Path:
    path = tmp_path / "fake"
    path.mkdir()
    (path / "ytdlp.py").write_text(FAKE_YTDLP, encoding="utf-8")
    return path


@pytest.fixture
def out(tmp_path: Path) -> Path:
    path = tmp_path / "輸出 dir"
    path.mkdir()
    return path


@pytest.fixture
def make_service(monkeypatch, tmp_path, fake_dir, logs, cancel_event):
    def _make(cookie: str = "none", **config) -> DownloadService:
        (fake_dir / "config.json").write_text(json.dumps(config), encoding="utf-8")
        svc = DownloadService(
            py_dir=tmp_path / "py",
            lib_dir=tmp_path / "lib",
            bin_dir=tmp_path / "bin",
            log_fn=logs.append,
            progress_fn=lambda *_: None,
            cancel_event=cancel_event,
            subp_flags=0,
            cookie_browser_fn=lambda: cookie,
        )
        monkeypatch.setenv("PYTHONUTF8", "1")
        monkeypatch.setattr(svc, "_get_ytdlp_command_base", lambda: [sys.executable, str(fake_dir / "ytdlp.py")])
        return svc

    return _make


@pytest.fixture
def calls(fake_dir):
    def _calls() -> list[list[str]]:
        lines = (fake_dir / "calls.jsonl").read_text(encoding="utf-8").splitlines()
        return [json.loads(line) for line in lines]

    return _calls


def test_download_names_file_after_title(make_service, out):
    path = make_service(title="歌曲: 測試 [MV]").download_youtube(URL, str(out), mode="mp4")
    assert Path(path) == out / f"歌曲_測試_(MV)_{VIDEO_ID}.mp4"
    assert Path(path).read_bytes() == b"media"


def test_download_without_title_uses_video_id(make_service, out):
    path = make_service().download_youtube(URL, str(out), mode="mp4")
    assert Path(path).name == f"{VIDEO_ID}_{VIDEO_ID}.mp4"


def test_download_both_returns_video_and_audio(make_service, out):
    video, audio = make_service(title="Song").download_youtube(URL, str(out), mode="both")
    assert Path(video).name == f"Song_{VIDEO_ID}.mp4"
    assert Path(audio).name == f"Song_{VIDEO_ID}_audio.mp3"


def test_download_retries_in_compatible_mode(make_service, out, calls):
    path = make_service(title="Song", fail_primary=True).download_youtube(URL, str(out), mode="mp4")
    assert Path(path).exists()
    assert "--recode-video" in calls()[-1]


def test_download_failure_returns_none(make_service, out):
    svc = make_service(title="Song", fail_primary=True)
    assert svc.download_youtube(URL, str(out), mode="mp3") is None


def test_cancelled_download(make_service, out, cancel_event):
    cancel_event.set()
    result = make_service().pure_download_file(URL, str(out), "mp4", video_id=VIDEO_ID)
    assert result.error == "cancelled"


@pytest.mark.parametrize(("file_type", "expected"), [("mp3", "-x"), ("mp4", "--merge-output-format")])
def test_pure_download(make_service, out, calls, file_type, expected):
    result = make_service().pure_download_file(URL, str(out), file_type, "720", video_id=VIDEO_ID)
    assert result.success
    assert Path(result.path) == out / f"title_{VIDEO_ID}.{file_type}"
    assert expected in calls()[-1]


def test_pure_download_limits_height(make_service, out, calls):
    make_service().pure_download_file(URL, str(out), "mp4", "480", video_id=VIDEO_ID)
    cmd = calls()[-1]
    assert "[height<=480]" in cmd[cmd.index("-f") + 1]


def test_pure_download_failure(make_service, out):
    result = make_service(fail_primary=True).pure_download_file(URL, str(out), "mp4", video_id=VIDEO_ID)
    assert not result.success
    assert result.error == "exit code 1"


def test_every_command_enables_the_js_challenge_solver(make_service, out, calls):
    svc = make_service(title="Song", metadata={"subtitles": {"en": []}})
    svc.download_youtube(URL, str(out), mode="both", download_subtitles=True)
    svc.pure_download_file(URL, str(out), "mp4", video_id=VIDEO_ID)
    svc.pure_download_file(URL, str(out), "mp3", video_id=VIDEO_ID)
    for cmd in calls():
        assert "--remote-components" in cmd, cmd


def test_cookies_come_from_the_selected_browser(make_service, out, calls):
    make_service(cookie="firefox").pure_download_file(URL, str(out), "mp3", video_id=VIDEO_ID)
    cmd = calls()[-1]
    assert cmd[cmd.index("--cookies-from-browser") + 1] == "firefox"


# ---------------------------------------------------------------------------
# 字幕
# ---------------------------------------------------------------------------

SRT = "1\n00:00:00,000 --> 00:00:01,000\n{}\n"


def test_subtitle_prefers_traditional_chinese(make_service, out):
    svc = make_service(
        title="Song",
        metadata={"subtitles": {"en": [], "zh-TW": []}, "automatic_captions": {"ja": []}},
        subtitles={"en": SRT.format("hi"), "zh-TW": SRT.format("你好")},
    )
    svc.download_youtube(URL, str(out), mode="mp4", download_subtitles=True)

    subtitle = Path(svc.last_downloaded_subtitle)
    assert subtitle == out / f"Song_{VIDEO_ID}.srt"
    assert "你好" in subtitle.read_text(encoding="utf-8")


def test_no_subtitle_available(make_service, out):
    svc = make_service(metadata={"subtitles": {"en": []}})
    assert svc.download_youtube_subtitle(URL, str(out), VIDEO_ID) is None


def clean(svc: DownloadService, path: Path, text: str) -> str:
    path.write_text(text, encoding="utf-8")
    svc._clean_srt_file(str(path))
    return path.read_text(encoding="utf-8")


def test_clean_srt_strips_vtt_artifacts(make_service, tmp_path):
    raw = SRT.format('<c.color>Tom</c><00:00:00.500> &amp; <i>Jerry</i> <font color="#fff">!</font>') + "\n\n\n\n"
    assert clean(make_service(), tmp_path / "a.srt", raw) == SRT.format("Tom & Jerry !")


def test_clean_srt_keeps_text_with_angle_brackets(make_service, tmp_path):
    raw = SRT.format("I <3 you") + "\n2\n00:00:01,000 --> 00:00:02,000\n1 < 2 > 0\n"
    assert clean(make_service(), tmp_path / "a.srt", raw) == raw


# ---------------------------------------------------------------------------
# 純函式
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("https://www.youtube.com/watch?v=abcdefghijk&t=1", VIDEO_ID),
        ("https://youtu.be/abcdefghijk?si=x", VIDEO_ID),
        ("https://www.youtube.com/shorts/abcdefghijk", VIDEO_ID),
        ("https://www.youtube.com/embed/abcdefghijk", VIDEO_ID),
        ("https://example.com/", None),
    ],
)
def test_extract_video_id(url, expected):
    assert DownloadService.extract_youtube_video_id(url) == expected


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ('a\\b/c:d*e?f"g<h>i|j', "a_b_c_d_e_f_g_h_i_j"),
        ("tab\tand\u200bzero", "tabandzero"),
        ("???", "video"),
        ("", "video"),
    ],
)
def test_sanitize_filename(title, expected):
    assert DownloadService.sanitize_filename(title) == expected


def test_sanitize_filename_limits_length():
    assert len(DownloadService.sanitize_filename("a" * 200)) == 80
    assert len(DownloadService.sanitize_filename("字" * 200, max_len=200).encode()) <= 180
