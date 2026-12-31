import stat
import sys
from pathlib import Path

import pytest

WINDOWS = sys.platform == "win32"


def is_private(path: Path, mode: int = 0o600) -> bool:
    """Windows has no modes; there the user's own folder keeps others out."""
    return WINDOWS or stat.S_IMODE(path.stat().st_mode) == mode


@pytest.fixture
def linux_encoders(monkeypatch):
    from padbridge.encode import probe

    monkeypatch.setattr(probe, "ENCODER_PREFERENCE", probe.LINUX_ENCODERS)


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return Path(__file__).resolve().parent.parent
