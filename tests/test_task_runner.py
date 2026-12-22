import threading

import pytest

from services.task_runner import TaskRunner


class FakeRoot:
    """after() 直接執行，測試不需要事件迴圈。"""

    def after(self, _delay, fn):
        fn()


class CtkLikeButton:
    """CustomTkinter 5 以上的元件只接受 configure()，呼叫 config() 會丟 AttributeError。"""

    def __init__(self, state: str):
        self.state = state

    def configure(self, state: str):
        self.state = state

    def config(self, **_kwargs):
        raise AttributeError("'config' is not implemented for CTk widgets.")


@pytest.fixture
def runner(logs):
    return TaskRunner(FakeRoot(), logs.append, lambda *_: None, lambda *_: None)


def wait_until_finished(runner: TaskRunner, button: CtkLikeButton) -> None:
    for thread in threading.enumerate():
        if thread is not threading.current_thread() and thread.daemon:
            thread.join(timeout=5)
    assert not runner.is_running
    assert button.state == "normal"


def test_buttons_follow_the_task(runner):
    start, cancel = CtkLikeButton("normal"), CtkLikeButton("disabled")
    release = threading.Event()

    assert runner.start(release.wait, 5, start_btn=start, cancel_btn=cancel)
    assert (start.state, cancel.state) == ("disabled", "normal")
    assert not runner.start(lambda: None)

    release.set()
    wait_until_finished(runner, start)
    assert cancel.state == "disabled"


def test_error_in_task_is_logged_and_runner_recovers(runner, logs):
    start = CtkLikeButton("normal")

    def boom():
        raise RuntimeError("壞掉了")

    runner.start(boom, start_btn=start)
    wait_until_finished(runner, start)
    assert any("壞掉了" in line for line in logs)


def test_cancel_sets_the_shared_event(runner):
    start = CtkLikeButton("normal")
    seen = []
    runner.start(lambda: seen.append(runner.cancel_event.wait(5)), start_btn=start)
    runner.cancel()
    wait_until_finished(runner, start)
    assert seen == [True]
    assert not runner.cancel_event.is_set()
