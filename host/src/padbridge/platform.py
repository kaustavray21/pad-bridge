"""What differs between Linux and Windows, kept in one place (WINDOWS_PLAN.md §3)."""

from __future__ import annotations

import os
import sys

WINDOWS = sys.platform == "win32"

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
