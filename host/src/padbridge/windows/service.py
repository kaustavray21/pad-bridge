"""The host as a background process of this user, instead of a systemd service."""

from __future__ import annotations

import contextlib
import os
import subprocess
import sys
import time
import winreg
from pathlib import Path

from padbridge import platform
from padbridge.control import run_command
from padbridge.diagnostics.report import host_running
from padbridge.windows import installed

UNIT_NAME = "PadBridge"
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
LOG_LIMIT = 2 * 1024 * 1024
START_SECONDS, STOP_SECONDS = 15.0, 15.0


def log_path() -> Path:
    return platform.state_dir() / "host.log"


def is_active() -> bool:
    return host_running(platform.state_dir() / "host.lock")


def login_command() -> str:
    """Opens the tray icon, which starts the host."""
    if program := installed.launcher():
        command = [str(program)]
    else:
        command = [str(Path(sys.executable).with_name("pythonw.exe")), "-m", "padbridge", "gui"]
    return subprocess.list2cmdline([*command, "--hidden"])


def is_enabled() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            return winreg.QueryValueEx(key, UNIT_NAME)[0] == login_command()
    except OSError:
        return False


def set_at_login(on: bool) -> None:
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
        if on:
            winreg.SetValueEx(key, UNIT_NAME, 0, winreg.REG_SZ, login_command())
        else:
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteValue(key, UNIT_NAME)


def keep_at_login(program: Path) -> None:
    """After an update: the program had another name before the app was renamed."""
    with contextlib.suppress(OSError):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
            command = winreg.QueryValueEx(key, UNIT_NAME)[0]
        if command == subprocess.list2cmdline(
            [str(program.with_name("PadBridge.exe")), "--hidden"]
        ):
            with winreg.CreateKey(winreg.HKEY_CURRENT_USER, RUN_KEY) as key:
                renamed = subprocess.list2cmdline([str(program), "--hidden"])
                winreg.SetValueEx(key, UNIT_NAME, 0, winreg.REG_SZ, renamed)


def recent_log(lines: int = 200) -> str:
    try:
        with log_path().open("rb") as log:
            log.seek(max(0, log_path().stat().st_size - 64 * 1024))
            return "\n".join(log.read().decode("utf-8", "replace").splitlines()[-lines:])
    except OSError:
        return ""


def start() -> None:
    """Blocking, until the host runs. Raises RuntimeError if it does not."""
    if is_active():
        return
    log = log_path()
    log.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    if log.exists() and log.stat().st_size > LOG_LIMIT:
        platform.replace(log, log.with_suffix(".old.log"))
    environment = os.environ | {"PYTHONUTF8": "1"}
    platform.drop_gstreamer_paths(environment)
    with log.open("ab") as output:
        host = subprocess.Popen(
            platform.self_command("--log-format", "json", "run"),
            stdin=subprocess.DEVNULL, stdout=output, stderr=output, env=environment,
            creationflags=platform.NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP,
        )  # fmt: skip
    deadline = time.monotonic() + START_SECONDS
    while time.monotonic() < deadline:
        if host.poll() is not None:
            last = recent_log(1)
            raise RuntimeError(f"the host stopped at once: {last}"[:300])
        if is_active():
            return
        time.sleep(0.1)
    raise RuntimeError("the host did not start in time")


def stop() -> None:
    if not is_active():
        return
    problem = "not asked"
    deadline = time.monotonic() + STOP_SECONDS
    while time.monotonic() < deadline:
        if problem:  # a host that is still starting does not listen yet
            problem = run_command("stop", "")
        if not is_active():
            return
        time.sleep(0.1)
    raise RuntimeError(problem or "the host did not stop in time")


def restart() -> None:
    stop()
    start()


def install() -> str:
    set_at_login(True)
    start()
    return login_command()


def uninstall() -> bool:
    existed = is_enabled()
    set_at_login(False)
    stop()
    return existed
