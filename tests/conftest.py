import sys
from pathlib import Path

import pytest


@pytest.fixture
def linux_encoders(monkeypatch):
    from padbridge.encode import probe

    monkeypatch.setattr(probe, "ENCODER_PREFERENCE", probe.LINUX_ENCODERS)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def real_desktop_stays(monkeypatch):
    """A host that a test starts must not take away the monitor of the PadBridge in use."""
    if sys.platform == "win32":
        from padbridge.windows import display

        monkeypatch.setattr(display.leftover, "remove", lambda *_: None)
