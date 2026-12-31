"""The small differences between Linux and Windows: folders, files, locks, and processes."""

from __future__ import annotations

import asyncio
import contextlib
import os
import shutil
import signal
import ssl
import subprocess
import sys
import time
import warnings
from collections.abc import Callable, MutableMapping
from datetime import UTC, datetime
from pathlib import Path

WINDOWS = sys.platform == "win32"
# A console program started by a windowless one would flash a console window.
NO_WINDOW: int = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SHARING_RETRIES = 40


def _base(xdg: str, windows: str, linux: str) -> Path:
    if chosen := os.environ.get(xdg):
        return Path(chosen) / "padbridge"
    if WINDOWS:
        return Path(os.environ.get(windows) or Path.home() / "AppData" / "Local") / "PadBridge"
    return Path.home() / linux / "padbridge"


def state_dir() -> Path:
    return _base("XDG_STATE_HOME", "LOCALAPPDATA", ".local/state")


def config_dir() -> Path:
    return _base("XDG_CONFIG_HOME", "APPDATA", ".config")


def data_dir() -> Path:
    return _base("XDG_DATA_HOME", "LOCALAPPDATA", ".local/share")


def check_private(path: Path) -> None:
    """Raises PermissionError if others can read a secret file. Windows has no mode bits: there
    the folder, made with mode 0o700, gets an access list for this user only."""
    if not WINDOWS and path.stat().st_mode & 0o077:
        raise PermissionError(f"{path} must not be readable by other users (chmod 600)")


def replace(source: Path, target: Path) -> None:
    """os.replace, which Windows refuses for the moment that another process reads the target."""
    for _ in range(SHARING_RETRIES if WINDOWS else 0):
        with contextlib.suppress(PermissionError):
            os.replace(source, target)
            return
        time.sleep(0.005)
    os.replace(source, target)


def lock(fd: int) -> None:
    """Take an exclusive lock, held until the file is closed. Raises BlockingIOError if taken."""
    if WINDOWS:
        import msvcrt

        os.lseek(fd, 1 << 20, os.SEEK_SET)  # beyond the text, which must stay readable
        try:
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise BlockingIOError(str(exc)) from None
        finally:
            os.lseek(fd, 0, os.SEEK_SET)
    else:
        import fcntl

        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def on_stop_signal(loop: asyncio.AbstractEventLoop, stop: Callable[[], None]) -> Callable[[], None]:
    """Calls ``stop`` on the loop for Ctrl-C or a termination. Returns how to undo that."""
    signals = [signal.SIGINT, signal.SIGTERM]
    if WINDOWS:  # its loop has no add_signal_handler
        before = {s: signal.signal(s, lambda *_: loop.call_soon_threadsafe(stop)) for s in signals}
        return lambda: [signal.signal(s, old) for s, old in before.items()] and None
    for s in signals:
        loop.add_signal_handler(s, stop)
    return lambda: [loop.remove_signal_handler(s) for s in signals] and None


def tls_context() -> ssl.SSLContext:
    """For downloads. Windows keeps expired authorities in its store, and OpenSSL may try one of
    those before the valid one of the same name, so they are left out. Checks stay complete."""
    if not WINDOWS:
        return ssl.create_default_context()
    from cryptography import x509

    now = datetime.now(UTC)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    found = [entry for store in ("ROOT", "CA") for entry in ssl.enum_certificates(store)]
    for data, encoding, trust in found:
        wanted = trust is True or ssl.Purpose.SERVER_AUTH.oid in trust
        if encoding != "x509_asn" or not wanted:
            continue
        with contextlib.suppress(ValueError, ssl.SSLError), warnings.catch_warnings():
            warnings.simplefilter("ignore")  # old authorities with odd serial numbers
            if x509.load_der_x509_certificate(data).not_valid_after_utc > now:
                context.load_verify_locations(cadata=data)
    return context


def self_command(*args: str) -> list[str]:
    """Runs PadBridge again as another process, also from the packaged Windows app."""
    if getattr(sys, "frozen", False):
        return [str(Path(sys.executable).with_name("padbridge-host.exe")), *args]
    return [sys.executable, "-m", "padbridge", *args]


def drop_gstreamer_paths(environment: MutableMapping[str, str]) -> None:
    """The GStreamer packages for Windows add their paths in every Python process. A child that
    also inherits them has each path twice, and then looks through all plugins for seconds."""
    if WINDOWS:
        for name in [n for n in environment if n.startswith("GST_") and n.endswith("_1_0")]:
            del environment[name]


def find_adb() -> str:
    """adb on the PATH, else where Windows usually has it: with PadBridge or the Android SDK."""
    if WINDOWS and not shutil.which("adb"):
        sdk = Path(os.environ.get("LOCALAPPDATA", "")) / "Android/Sdk"
        for folder in (Path(sys.executable).parent, data_dir(), sdk):
            if (adb := folder / "platform-tools" / "adb.exe").exists():
                return str(adb)
    return "adb"
