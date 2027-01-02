"""Run the host as a systemd user service (`padbridge service install`)."""

from __future__ import annotations

import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path

UNIT_NAME = "padbridge.service"

Runner = Callable[..., subprocess.CompletedProcess[str]]


def unit_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "systemd" / "user"


def unit_text(python: str = sys.executable) -> str:
    """Starts with the GNOME session; the host waits for the tablet on its own."""
    return f"""[Unit]
Description=Konkatter host (tablet as a wired touch display)
Documentation=file://{Path(__file__).resolve().parents[4] / "README.md"}
After=graphical-session.target
PartOf=graphical-session.target

[Service]
Type=simple
ExecStart={python} -m padbridge --log-format json run
Restart=on-failure
RestartSec=3

[Install]
WantedBy=graphical-session.target
"""


def _systemctl(runner: Runner, *args: str) -> subprocess.CompletedProcess[str]:
    return runner(["systemctl", "--user", *args], capture_output=True, text=True, check=False)


def is_active(runner: Runner = subprocess.run) -> bool:
    return _systemctl(runner, "is-active", "--quiet", UNIT_NAME).returncode == 0


def is_enabled(runner: Runner = subprocess.run) -> bool:
    return _systemctl(runner, "is-enabled", "--quiet", UNIT_NAME).returncode == 0


def install(runner: Runner = subprocess.run, *, python: str = sys.executable) -> Path:
    path = unit_dir() / UNIT_NAME
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(unit_text(python))
    for args in (("daemon-reload",), ("enable", "--now", UNIT_NAME)):
        proc = _systemctl(runner, *args)
        if proc.returncode != 0:
            raise RuntimeError(f"systemctl --user {' '.join(args)}: {proc.stderr.strip()}")
    return path


def set_at_login(on: bool, runner: Runner = subprocess.run) -> None:
    """Only about the next login: a running host keeps running, a stopped one stays stopped."""
    path = unit_dir() / UNIT_NAME
    if on and not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(unit_text())
        _systemctl(runner, "daemon-reload")
    proc = _systemctl(runner, "enable" if on else "disable", UNIT_NAME)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.strip() or "systemctl failed")


def uninstall(runner: Runner = subprocess.run) -> bool:
    path = unit_dir() / UNIT_NAME
    existed = path.exists()
    _systemctl(runner, "disable", "--now", UNIT_NAME)
    path.unlink(missing_ok=True)
    _systemctl(runner, "daemon-reload")
    return existed
