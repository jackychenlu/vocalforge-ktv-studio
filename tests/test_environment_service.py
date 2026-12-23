"""環境服務不需要 Tkinter；彈窗、排程與硬體偵測都由測試提供。"""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from services.environment_service import MIN_PYTHON, PYTHON_EMBED_URLS, EnvironmentService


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
    versions = [re.search(r"/python/(\d+)\.(\d+)\.", url) for url in PYTHON_EMBED_URLS]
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
