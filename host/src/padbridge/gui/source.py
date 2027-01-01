"""What the window shows, collected off the main thread: a slow or missing host never freezes it."""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from padbridge import service
from padbridge.app import default_status_path
from padbridge.config import Config, ConfigError, load_config
from padbridge.diagnostics.status import StatusFile
from padbridge.known_devices import KnownDevices
from padbridge.pairing import KeyStore
from padbridge.transport.lan import WirelessSwitch

APK = (
    Path(__file__).resolve().parents[4]
    / "android/app/build/outputs/apk/optimised/app-optimised.apk"
)
POLL_SECONDS = 2.0


@dataclass(frozen=True)
class HostState:
    active: bool = False  # the service runs
    at_login: bool = False
    snapshot: dict[str, Any] | None = None
    wireless: bool = False
    known: list[dict[str, Any]] = field(default_factory=list)
    config: Config = field(default_factory=Config)  # as saved; the host may still run another
    config_error: str = ""


def read_state() -> HostState:
    """Blocking."""
    snapshot = StatusFile(default_status_path()).read()
    known = (snapshot or {}).get("devices")
    if known is None:  # the host is stopped, or older than this window
        try:
            known = [d.to_dict() for d in KnownDevices().list(KeyStore().key_ids())]
        except (OSError, ValueError):
            known = []
    config, config_error = Config(), ""
    try:
        config = load_config()
    except (ConfigError, OSError) as exc:
        config_error = str(exc)
    return HostState(
        service.is_active(), service.is_enabled(), snapshot, WirelessSwitch().on, known,
        config, config_error,
    )  # fmt: skip


def run(*cmd: str) -> str:
    """Blocking: "" on success, else the last line of output."""
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    if proc.returncode == 0:
        return ""
    lines = (proc.stdout + proc.stderr).strip().splitlines()
    return lines[-1] if lines else f"{cmd[0]} failed"


def install_app() -> str:
    """Blocking: "" once the app is on the device, else what went wrong."""
    if error := run("adb", "-d", "install", "-r", str(APK)):
        return error
    # Android would compile the app some night later; until then its pages open slowly.
    # The app works without this, so a failure here is not an error.
    package = Config().android_package
    run("adb", "-d", "shell", "cmd", "package", "compile", "-m", "speed", "-f", package)
    return ""


def in_background(work: Callable[[], Any], done: Callable[[Any], object]) -> None:
    """Run ``work`` in a thread, then ``done`` with its result on the main thread."""
    from gi.repository import GLib

    def finish(result: Any) -> bool:
        done(result)
        return False

    def runner() -> None:
        try:
            result = work()
        except Exception as exc:  # shown to the user, never lost in a thread
            result = str(exc) or type(exc).__name__
        GLib.idle_add(finish, result)

    threading.Thread(target=runner, daemon=True).start()


class Poller:
    """Calls ``show`` with a new HostState every couple of seconds, and after ``poll()``."""

    def __init__(
        self, show: Callable[[HostState], None], read: Callable[[], HostState] = read_state
    ) -> None:
        self._show, self._read = show, read
        self._wake, self._stop = threading.Event(), False
        self._asked = 0  # counts poll(), to drop what was read before the last one

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True).start()

    def poll(self) -> None:
        """Read again now. A state read before this call is not shown any more: it would flip
        a switch back that the user just changed."""
        self._asked += 1
        self._wake.set()

    def stop(self) -> None:
        self._stop = True
        self._wake.set()

    def _loop(self) -> None:
        from gi.repository import GLib

        while not self._stop:
            self._wake.clear()
            asked = self._asked
            GLib.idle_add(self._deliver, self._read(), asked)
            self._wake.wait(POLL_SECONDS)

    def _deliver(self, state: HostState, asked: int) -> bool:
        if not self._stop and asked == self._asked:
            self._show(state)
        return False
