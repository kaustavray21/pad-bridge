"""What differs between Linux and Windows, kept in one place (WINDOWS_PLAN.md §3)."""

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


def state_dir() -> Path:
    """Where PadBridge keeps its keys and choices, out of reach of other users."""
    return _base("XDG_STATE_HOME", "LOCALAPPDATA", ".local/state")


def is_private(path: Path) -> bool:
    """False when other users of this PC may read the file."""
    if WINDOWS:  # no mode bits: what is in the user's own folder is closed to other users
        return path.resolve().is_relative_to(Path.home().resolve())
    return not path.stat().st_mode & 0o077


def _base(xdg: str, windows: str, linux: str) -> Path:
    if chosen := os.environ.get(xdg):
        return Path(chosen) / "padbridge"
    if WINDOWS:
        return Path(os.environ.get(windows) or Path.home() / "AppData" / "Local") / "PadBridge"
    return Path.home() / linux / "padbridge"


def config_dir() -> Path:
    return _base("XDG_CONFIG_HOME", "APPDATA", ".config")


def data_dir() -> Path:
    return _base("XDG_DATA_HOME", "LOCALAPPDATA", ".local/share")


def replace(source: Path, target: Path) -> None:
    """os.replace, which Windows refuses for the moment that another process reads the target."""
    for _ in range(SHARING_RETRIES if WINDOWS else 0):
        with contextlib.suppress(PermissionError):
            os.replace(source, target)
            return
        time.sleep(0.005)
    os.replace(source, target)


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
    """Runs PadBridge again as another process."""
    program = str(Path(sys.executable).with_name(python_name())) if WINDOWS else sys.executable
    return [program, "-m", "padbridge", *args]


def packaged() -> bool:
    """Whether this is the installed Windows app and not a copy of the source."""
    return WINDOWS and (Path(sys.executable).parent.parent / "PadBridge.exe").exists()


def python_name() -> str:
    """The program behind everything PadBridge runs on Windows. The window and the host must be
    the same one: Windows Firewall asks about a program, and the user answers for both."""
    return "pythonw.exe" if packaged() else "python.exe"


def drop_gstreamer_paths(environment: MutableMapping[str, str]) -> None:
    """The GStreamer packages for Windows add their paths in every Python process. A child that
    also inherits them has each path twice, and then looks through all plugins for seconds."""
    if WINDOWS:
        for name in [n for n in environment if n.startswith("GST_") and n.endswith("_1_0")]:
            del environment[name]


def own_gstreamer_list(environment: MutableMapping[str, str]) -> None:
    """Before GStreamer starts. Its packages for Windows keep the list of plugins in the temporary
    folder, one for every Python program. When another program or a clean-up replaces it, all
    plugins are looked through again, which takes 10 to 20 seconds."""
    if WINDOWS and "GST_REGISTRY_1_0" in environment:
        name = "gstreamer-app.bin" if packaged() else "gstreamer-source.bin"
        environment["GST_REGISTRY_1_0"] = str(state_dir() / name)


def find_adb() -> str:
    """adb on the PATH, else where Windows usually has it: with PadBridge or the Android SDK."""
    if WINDOWS and not shutil.which("adb"):
        sdk = Path(os.environ.get("LOCALAPPDATA", "")) / "Android/Sdk"
        for folder in (Path(sys.executable).parent, data_dir(), sdk):
            if (adb := folder / "platform-tools" / "adb.exe").exists():
                return str(adb)
    return "adb"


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
