import threading
from pathlib import Path

import pytest


@pytest.fixture
def logs() -> list[str]:
    return []


@pytest.fixture
def cancel_event() -> threading.Event:
    return threading.Event()


@pytest.fixture
def make_file():
    def _make(path: Path, content: bytes = b"x") -> Path:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return path

    return _make
