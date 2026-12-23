"""環境服務不需要 Tkinter；彈窗、排程與硬體偵測都由測試提供。"""
import hashlib
import io
import os
import re
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from services.environment_service import (
    FFMPEG_BUILDS,
    MIN_PYTHON,
    PIP_WHEEL,
    PYTHON_EMBED_BUILDS,
    EnvironmentService,
)


class FakeScheduler:
    def __init__(self):
        self.pending: dict[str, tuple[int, object]] = {}
        self._next = 0

    def after(self, ms, func):
        self._next += 1
        self.pending[f"after#{self._next}"] = (ms, func)
        return f"after#{self._next}"

    def after_cancel(self, id):
        self.pending.pop(id)

    def run_pending(self):
        pending, self.pending = self.pending, {}
        for _ms, func in pending.values():
            func()


class Ui:
    """記錄服務向介面提出的要求，並回傳預先設定的答案。"""

    def __init__(self):
        self.scheduler = FakeScheduler()
        self.confirm_answer = True
        self.mode_answer: str | None = "both"
        self.confirms: list[str] = []
        self.mode_dialogs = 0
        self.setups: list[str] = []
        self.device = "gpu"
        self.processing = False

    def confirm(self, title: str, _message: str) -> bool:
        self.confirms.append(title)
        return self.confirm_answer

    def choose_mode(self) -> str | None:
        self.mode_dialogs += 1
        return self.mode_answer


@pytest.fixture
def ui() -> Ui:
    return Ui()


@pytest.fixture
def make_service(monkeypatch, tmp_path, logs, ui):
    def _make(has_gpu: bool = False) -> EnvironmentService:
        py_dir = tmp_path / "runtime_python"
        py_dir.mkdir()
        svc = EnvironmentService(
            app_dir=tmp_path,
            bin_dir=tmp_path / "engine_ffmpeg",
            py_dir=py_dir,
            lib_dir=tmp_path / "ai_libraries",
            gpu_lib_dir=tmp_path / "ai_libraries_gpu",
            models_dir=tmp_path / "ai_models",
            local_python=py_dir / "python.exe",
            subp_flags=0,
            log_fn=logs.append,
            progress_fn=lambda *_: None,
            status_fn=lambda *_: None,
            root=ui.scheduler,
            get_device_fn=lambda: ui.device,
            set_device_fn=lambda value: setattr(ui, "device", value),
            get_is_processing_fn=lambda: ui.processing,
            start_setup_fn=ui.setups.append,
            confirm_fn=ui.confirm,
            choose_install_mode_fn=ui.choose_mode,
        )
        monkeypatch.setattr(svc, "_is_nvidia_gpu_present", lambda: has_gpu)
        return svc

    return _make


def test_services_do_not_import_tkinter():
    code = (
        "import sys\n"
        "import services.download_service, services.environment_service, services.ffmpeg_service\n"
        "import services.separation_service, services.task_runner, services.workflow_service\n"
        "sys.exit('tkinter' in sys.modules)\n"
    )
    root = Path(__file__).parent.parent
    assert subprocess.run([sys.executable, "-c", code], cwd=root).returncode == 0


# ---------------------------------------------------------------------------
# 環境初始化的詢問流程
# ---------------------------------------------------------------------------


def test_cpu_only_machine_confirms_then_installs_cpu(make_service, ui):
    make_service().check_components()
    assert ui.confirms == ["環境部署確認"]
    assert ui.setups == ["cpu"]
    assert ui.mode_dialogs == 0


def test_declining_does_not_start_setup(make_service, ui, logs):
    ui.confirm_answer = False
    make_service().check_components()
    assert ui.setups == []
    assert any("環境不完整" in line for line in logs)


def test_gpu_machine_uses_the_chosen_mode(make_service, ui):
    make_service(has_gpu=True).check_components()
    assert ui.setups == ["both"]
    assert ui.confirms == []


def test_closing_the_mode_dialog_does_not_start_setup(make_service, ui, logs):
    ui.mode_answer = None
    make_service(has_gpu=True).check_components()
    assert ui.setups == []
    assert "已取消環境初始化。" in logs


def test_startup_prompt_is_shown_once(make_service, ui):
    svc = make_service()
    svc.check_components(prompt=False)
    svc.check_components(prompt=False)
    assert len(ui.confirms) == 1


def test_complete_environment_does_not_prompt_at_startup(make_service, make_file, monkeypatch, ui):
    svc = make_service()
    make_file(svc.local_python)
    make_file(svc.bin_dir / "ffmpeg.exe")
    (svc.lib_dir / "torch").mkdir(parents=True)
    (svc.lib_dir / "audio_separator").mkdir()
    make_file(svc.lib_dir / "onnxruntime" / "__init__.py")
    monkeypatch.setattr(svc, "_check_ytdlp", lambda: None)
    monkeypatch.setattr(svc, "_startup_ort_check", lambda: None)

    svc.check_components(prompt=False)

    assert ui.confirms == []
    assert ui.setups == []


# ---------------------------------------------------------------------------
# GPU 無法使用時的修復提示
# ---------------------------------------------------------------------------


@pytest.fixture
def gpu_broken(make_service, monkeypatch):
    svc = make_service(has_gpu=True)
    monkeypatch.setattr(
        svc, "_probe_onnxruntime_stack",
        lambda _lib_dir, expect_gpu=False: "ORT_DLL_FAIL:x" if expect_gpu else "ORT_OK_CPU",
    )
    return svc


def test_gpu_failure_falls_back_to_cpu_and_offers_repair(gpu_broken, ui):
    assert gpu_broken.ensure_runtime_stack_ready("cuda") == (True, "cpu", gpu_broken.lib_dir)

    ui.scheduler.run_pending()
    assert ui.device == "cpu"
    assert ui.confirms == ["建議修復 AI 組件"]
    assert ui.setups == ["auto"]


def test_declined_repair_is_not_offered_again(gpu_broken, ui):
    ui.confirm_answer = False
    for _ in range(2):
        gpu_broken.ensure_runtime_stack_ready("cuda")
        ui.scheduler.run_pending()
    assert len(ui.confirms) == 1
    assert ui.setups == []


def test_repair_prompt_waits_until_the_task_ends(gpu_broken, ui):
    ui.processing = True
    gpu_broken.ensure_runtime_stack_ready("cuda")
    ui.scheduler.run_pending()
    assert ui.confirms == []

    ui.processing = False
    ui.scheduler.run_pending()
    assert len(ui.confirms) == 1


FAKE_TORCH = """
import types
__version__ = "{version}"
def _zeros(_n):
    def cuda():
        if {broken}: raise RuntimeError("no kernel image")
    return types.SimpleNamespace(cuda=cuda)
zeros = _zeros
cuda = types.SimpleNamespace(is_available=lambda: {available}, get_device_name=lambda _i: "Fake GPU")
if {sm120}:
    import sys
    print("sm_120 is not compatible", file=sys.stderr)
"""


@pytest.mark.parametrize(
    ("onnx_cuda", "torch", "expected"),
    [
        (True, {"available": True}, None),
        (None, None, "尚未安裝"),
        (True, None, "尚未安裝"),
        (False, {"available": True}, "ONNX 引擎尚未完全對接"),
        (True, {"available": True, "sm120": True}, "RTX 50 系列"),
        (True, {"available": True, "broken": True}, "顯示卡太新"),
        (False, {"available": False, "version": "2.5.1+cpu"}, "可能是 CPU 版本"),
    ],
)
def test_diagnose_gpu(make_service, make_file, monkeypatch, onnx_cuda, torch, expected):
    svc = make_service(has_gpu=True)
    svc.local_python = Path(sys.executable)
    svc.gpu_lib_dir.mkdir()
    if onnx_cuda is not None:
        providers = ["CUDAExecutionProvider"] if onnx_cuda else ["CPUExecutionProvider"]
        source = f"__version__ = '1'\ndef get_available_providers(): return {providers}\n"
        make_file(svc.gpu_lib_dir / "onnxruntime.py", source.encode())
    if torch is not None:
        values = {"version": "2.5.1", "available": False, "broken": False, "sm120": False} | torch
        make_file(svc.gpu_lib_dir / "torch.py", FAKE_TORCH.format(**values).encode())

    suggestion = svc.diagnose_gpu()

    if expected is None:
        assert suggestion is None
    else:
        assert suggestion is not None
        assert expected in suggestion[1]


# ---------------------------------------------------------------------------
# 可攜式 Python 設定
# ---------------------------------------------------------------------------


def test_fix_python_pth(make_service, make_file):
    svc = make_service()
    make_file(svc.py_dir / "python311.zip")
    pth = make_file(svc.py_dir / "python311._pth", b"python311.zip\n.\n..\\ai_libraries\n\n#import site\n")
    svc.fix_python_pth()
    assert pth.read_text().splitlines() == ["python311.zip", ".", "import site", "Lib/site-packages"]


def test_build_python_env_is_isolated(make_service, monkeypatch):
    monkeypatch.setenv("PYTHONHOME", "somewhere")
    svc = make_service()
    env = svc.build_python_env(svc.lib_dir)
    assert "PYTHONHOME" not in env
    assert env["PYTHONPATH"] == str(svc.lib_dir)
    assert env["PATH"].split(os.pathsep)[:3] == [str(svc.py_dir), str(svc.bin_dir), str(svc.lib_dir)]


def test_every_download_meets_the_minimum_python():
    versions = [re.search(r"/python/(\d+)\.(\d+)\.", url) for url, _sha256 in PYTHON_EMBED_BUILDS]
    assert versions
    assert all(v and (int(v[1]), int(v[2])) >= MIN_PYTHON for v in versions)


@pytest.fixture
def setup_env(make_service, make_file, monkeypatch):
    """安裝了指定版本 Python 與全部套件的環境；下載與安裝都改成記錄。"""

    def _make(pth_name: str, download_ok: bool = True):
        svc = make_service()
        make_file(svc.local_python, b"old")
        make_file(svc.py_dir / pth_name, b"import site\n")
        make_file(svc.bin_dir / "ffmpeg.exe")
        for name in ("torch", "audio_separator", "onnxruntime", "yt_dlp"):
            make_file(svc.lib_dir / name / "__init__.py")
        make_file(svc.lib_dir / "yt_dlp" / "__main__.py")
        actions: list[str] = []

        def download():
            actions.append("python")
            svc.py_dir.mkdir(exist_ok=True)
            if download_ok:
                make_file(svc.local_python, b"new")
                make_file(svc.py_dir / "python311._pth", b"import site\n")
            return download_ok

        def run(cmd, **_kwargs):
            actions.append("yt-dlp" if "yt-dlp" in cmd else "check")
            return subprocess.CompletedProcess(cmd, 0, "CHECK_RESULT:CPU_OK", "")

        monkeypatch.setattr(svc, "download_portable_python", download)
        monkeypatch.setattr(svc, "install_packages_locally", lambda install_mode: not actions.append(f"packages:{install_mode}"))
        monkeypatch.setattr(svc, "_startup_ort_check", lambda: None)
        monkeypatch.setattr("services.environment_service.subprocess.run", run)
        return svc, actions

    return _make


def test_setup_replaces_outdated_python_and_its_packages(setup_env, tmp_path):
    svc, actions = setup_env("python310._pth")
    svc.async_setup_environment("auto")
    assert actions == ["python", "packages:auto", "yt-dlp"]
    assert svc.local_python.read_bytes() == b"new"
    assert not (svc.py_dir / "python310._pth").exists()
    assert not (tmp_path / "runtime_python_old").exists()


@pytest.mark.parametrize("mode", ["auto", "cpu", "gpu"])
def test_python_upgrade_reinstalls_both_stacks(setup_env, make_file, mode):
    svc, actions = setup_env("python310._pth")
    make_file(svc.gpu_lib_dir / "torch" / "__init__.py")
    svc.async_setup_environment(mode)
    assert actions == ["python", "packages:both", "yt-dlp"]


def test_failed_python_upgrade_keeps_the_old_one(setup_env, tmp_path):
    svc, actions = setup_env("python310._pth", download_ok=False)
    svc.async_setup_environment("auto")
    assert actions == ["python"]
    assert svc.local_python.read_bytes() == b"old"
    assert not (tmp_path / "runtime_python_old").exists()


@pytest.mark.parametrize("pth_name", ["python311._pth", "python312._pth"])
def test_setup_keeps_supported_python(setup_env, pth_name):
    svc, actions = setup_env(pth_name)
    svc.async_setup_environment("auto")
    assert actions == ["check"]
    assert svc.local_python.read_bytes() == b"old"


# ---------------------------------------------------------------------------
# 下載 Python 並驗證 SHA-256
# ---------------------------------------------------------------------------


def embed_zip(tag: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        zf.writestr("python.exe", tag * 2000)
        zf.writestr("python311._pth", "python311.zip\n.\n#import site\n")
    return buffer.getvalue()


@pytest.fixture
def download(make_service, monkeypatch):
    """每個來源給 (實際內容, 釘選的雜湊值)；內容為 None 代表連線失敗。"""

    def _run(*sources: tuple[bytes | None, str]) -> tuple[bool, EnvironmentService, list[str]]:
        requested: list[str] = []
        contents = {f"https://example.invalid/{i}.zip": body for i, (body, _) in enumerate(sources)}

        def urlretrieve(url, filename, reporthook=None):
            requested.append(url)
            if contents[url] is None:
                raise OSError("連線失敗")
            Path(filename).write_bytes(contents[url])

        monkeypatch.setattr("services.environment_service.urllib.request.urlretrieve", urlretrieve)
        monkeypatch.setattr("services.environment_service.urllib.request.install_opener", lambda _opener: None)
        monkeypatch.setattr(
            "services.environment_service.PYTHON_EMBED_BUILDS",
            [(url, sha) for url, (_, sha) in zip(contents, sources, strict=True)],
        )
        svc = make_service()
        return svc.download_portable_python(), svc, requested

    return _run


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_verified_python_is_installed(download):
    body = embed_zip("a")
    ok, svc, _ = download((body, sha256(body)))
    assert ok
    assert svc.local_python.exists()
    assert not (svc.py_dir / "py.zip").exists()


def test_checksum_mismatch_stops_the_installation(download, logs):
    body = embed_zip("a")
    ok, svc, requested = download((body, "0" * 64), (body, sha256(body)))
    assert not ok
    assert len(requested) == 1
    assert list(svc.py_dir.iterdir()) == []
    assert any("SHA-256" in line for line in logs)


def test_connection_failure_uses_the_next_source(download):
    body = embed_zip("b")
    ok, _, requested = download((None, "0" * 64), (body, sha256(body)))
    assert ok
    assert len(requested) == 2


def test_every_python_build_is_pinned():
    assert all(re.fullmatch(r"[0-9a-f]{64}", sha) for _url, sha in PYTHON_EMBED_BUILDS)


# ---------------------------------------------------------------------------
# 下載 FFmpeg 與 pip 並驗證 SHA-256
# ---------------------------------------------------------------------------


def ffmpeg_zip(tag: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as zf:
        for name in ("bin/ffmpeg.exe", "bin/avcodec-63.dll", "doc/readme.txt"):
            zf.writestr(f"ffmpeg-9.1/{name}", tag * 100)
    return buffer.getvalue()


@pytest.fixture
def download_ffmpeg(make_service, monkeypatch):
    def _run(*sources: tuple[bytes | None, str]) -> tuple[bool, list[str], int]:
        remaining = [body for body, _ in sources]

        def urlretrieve(_url, filename, reporthook=None):
            body = remaining.pop(0)
            if body is None:
                raise OSError("連線失敗")
            Path(filename).write_bytes(body)

        monkeypatch.setattr("services.environment_service.urllib.request.urlretrieve", urlretrieve)
        monkeypatch.setattr("services.environment_service.urllib.request.install_opener", lambda _opener: None)
        monkeypatch.setattr(
            "services.environment_service.FFMPEG_BUILDS",
            [(f"https://example.invalid/{i}.zip", sha) for i, (_, sha) in enumerate(sources)],
        )
        svc = make_service()
        ok = svc.download_ffmpeg()
        return ok, sorted(p.name for p in svc.bin_dir.iterdir()), len(remaining)

    return _run


def test_verified_ffmpeg_is_installed(download_ffmpeg):
    body = ffmpeg_zip("a")
    assert download_ffmpeg((body, sha256(body))) == (True, ["avcodec-63.dll", "ffmpeg.exe"], 0)


def test_ffmpeg_checksum_mismatch_stops_the_installation(download_ffmpeg, logs):
    body = ffmpeg_zip("a")
    assert download_ffmpeg((body, "0" * 64), (body, sha256(body))) == (False, [], 1)
    assert any("SHA-256" in line for line in logs)


@pytest.mark.parametrize("first", [None, b"<html>not a zip</html>"])
def test_ffmpeg_uses_the_next_source_when_the_first_is_down(download_ffmpeg, first):
    body = ffmpeg_zip("b")
    ok, files, left = download_ffmpeg((first, "0" * 64), (body, sha256(body)))
    assert ok and "ffmpeg.exe" in files and left == 0


def test_pip_checksum_mismatch_runs_nothing(make_service, monkeypatch, logs):
    monkeypatch.setattr(
        "services.environment_service.urllib.request.urlretrieve",
        lambda _url, filename: Path(filename).write_bytes(b"changed"),
    )
    monkeypatch.setattr(
        "services.environment_service.subprocess.run", lambda *_a, **_k: pytest.fail("不該執行任何程式")
    )
    svc = make_service()
    svc.py_dir.mkdir(parents=True, exist_ok=True)
    assert not svc.install_packages_locally("cpu")
    assert list(svc.py_dir.iterdir()) == []
    assert any("Pip 的 SHA-256" in line for line in logs)


def test_every_download_is_pinned():
    for url, sha in [*FFMPEG_BUILDS, PIP_WHEEL]:
        assert re.fullmatch(r"[0-9a-f]{64}", sha)
        assert "latest" not in url
