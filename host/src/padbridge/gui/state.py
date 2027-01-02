"""What the window shows, read from the host and the settings. For either system's window."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from padbridge import platform
from padbridge.app import default_status_path
from padbridge.config import Config, ConfigError, load_config
from padbridge.diagnostics.status import StatusFile
from padbridge.known_devices import KnownDevices
from padbridge.pairing import KeyStore
from padbridge.transport.lan import WirelessSwitch

if platform.WINDOWS:
    from padbridge.windows import service
else:
    from padbridge.linux import service

APK = (
    Path(__file__).resolve().parents[4]
    / "android/app/build/outputs/apk/optimised/app-optimised.apk"
)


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
        proc = subprocess.run(
            cmd, capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=120, check=False, creationflags=platform.NO_WINDOW,
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as exc:
        return str(exc)
    if proc.returncode == 0:
        return ""
    lines = (proc.stdout + proc.stderr).strip().splitlines()
    return lines[-1] if lines else f"{cmd[0]} failed"


def install_app() -> str:
    """Blocking: "" once the app is on the device, else what went wrong."""
    adb = platform.find_adb()
    if error := run(adb, "-d", "install", "-r", str(APK)):
        if "UPDATE_INCOMPATIBLE" in error:
            return "the app on the device was built on another PC, with another signing key"
        return error
    # Android would compile the app some night later; until then its pages open slowly.
    # The app works without this, so a failure here is not an error.
    run(
        adb,
        "-d",
        "shell",
        "cmd",
        "package",
        "compile",
        "-m",
        "speed",
        "-f",
        Config().android_package,
    )
    return ""
