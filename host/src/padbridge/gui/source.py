"""What the window shows, collected off the main thread: a slow or missing host never freezes it."""

from __future__ import annotations

import subprocess
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from gi.repository import GLib

from padbridge import service
from padbridge.app import default_status_path
from padbridge.diagnostics.status import StatusFile
from padbridge.known_devices import KnownDevices
from padbridge.pairing import KeyStore
from padbridge.transport.lan import WirelessSwitch

APK = Path(__file__).resolve().parents[4] / "android/app/build/outputs/apk/debug/app-debug.apk"
POLL_SECONDS = 2.0


@dataclass(frozen=True)
class HostState:
    active: bool = False  # the service runs
    at_login: bool = False
    snapshot: dict[str, Any] | None = None
    wireless: bool = False
    known: list[dict[str, Any]] = field(default_factory=list)


def read_state() -> HostState:
    """Blocking."""
    snapshot = StatusFile(default_status_path()).read()
    known = (snapshot or {}).get("devices")
    if known is None:  # the host is stopped, or older than this window
        try:
            known = [d.to_dict() for d in KnownDevices().list(KeyStore().key_ids())]
        except (OSError, ValueError):
            known = []
    return HostState(
        service.is_active(), service.is_enabled(), snapshot, WirelessSwitch().on, known
    )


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


def in_background(work: Callable[[], Any], done: Callable[[Any], object]) -> None:
    """Run ``work`` in a thread, then ``done`` with its result on the main thread."""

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

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True).start()

    def poll(self) -> None:
        self._wake.set()

    def stop(self) -> None:
        self._stop = True
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop:
            self._wake.clear()
            state = self._read()
            GLib.idle_add(self._deliver, state)
            self._wake.wait(POLL_SECONDS)

    def _deliver(self, state: HostState) -> bool:
        if not self._stop:
            self._show(state)
        return False
