from pathlib import Path

import pytest


@pytest.fixture
def linux_encoders(monkeypatch):
    from padbridge.encode import probe

    monkeypatch.setattr(probe, "ENCODER_PREFERENCE", probe.LINUX_ENCODERS)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent
