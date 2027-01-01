"""What differs between Linux and Windows, kept in one place (WINDOWS_PLAN.md §3)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

WINDOWS = sys.platform == "win32"


def state_dir() -> Path:
    """Where PadBridge keeps its keys and choices, out of reach of other users."""
    if WINDOWS:
        return Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local") / "PadBridge"
    base = os.environ.get("XDG_STATE_HOME") or Path.home() / ".local/state"
    return Path(base) / "padbridge"


def is_private(path: Path) -> bool:
    """False when other users of this PC may read the file."""
    if WINDOWS:  # no mode bits: what is in the user's own folder is closed to other users
        return path.resolve().is_relative_to(Path.home().resolve())
    return not path.stat().st_mode & 0o077


if sys.platform == "win32":
    import msvcrt

    # Windows locks also stop others from reading, so lock a byte after the text in the file.
    _LOCK_AT = 1 << 20

    def try_lock(fd: int) -> bool:
        """Lock an open file for this process; False when another one has it."""
        os.lseek(fd, _LOCK_AT, os.SEEK_SET)
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        finally:
            os.lseek(fd, 0, os.SEEK_SET)
        return True

else:
    import fcntl

    def try_lock(fd: int) -> bool:
        """Lock an open file for this process; False when another one has it."""
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        return True
