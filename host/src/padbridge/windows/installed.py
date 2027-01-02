"""Konkatter as an installed app of this user: its folder, Start menu entry, and removal."""

from __future__ import annotations

import contextlib
import ctypes
import os
import shutil
import subprocess
import sys
import time
import winreg
from collections.abc import Mapping
from ctypes import wintypes
from pathlib import Path

from padbridge import __version__, platform

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PadBridge"
PROGRAMS = ("Konkatter.exe", "PadBridge.exe")  # the second from before the app was renamed
YES, YES_NO, QUESTION = 6, 0x4, 0x20
CLOSING_SECONDS = 10.0


def default_folder() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / "PadBridge"


def launcher() -> Path | None:
    """Konkatter.exe, when this is the packaged app and not a copy of the source."""
    program = Path(sys.executable).parent.parent / "Konkatter.exe"
    return program if platform.packaged() else None


def shortcut() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/Konkatter.lnk"


def old_shortcut() -> Path:
    """From before the app was renamed."""
    return shortcut().with_name("PadBridge.lnk")


def _make_shortcut(program: Path) -> None:
    from comtypes.client import CreateObject

    link = CreateObject("WScript.Shell", dynamic=True).CreateShortcut(str(shortcut()))
    link.TargetPath = str(program)
    link.WorkingDirectory = str(program.parent)
    link.Description = "Use an Android device as a screen of this PC"
    link.Save()


def close_window(folder: Path) -> None:
    """Ends the window and tray icon that run from this folder; its files are in use till then."""
    try:
        process_id = int((platform.state_dir() / "window.lock").read_text().split()[0])
    except (OSError, ValueError, IndexError):
        return
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.OpenProcess.restype = wintypes.HANDLE
    query, terminate, wait = 0x1000, 0x1, 0x100000
    process = kernel32.OpenProcess(query | terminate | wait, False, process_id)
    if not process:
        return
    handle = wintypes.HANDLE(process)
    try:
        path, size = ctypes.create_unicode_buffer(1024), wintypes.DWORD(1024)
        kernel32.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size))
        if Path(path.value).is_relative_to(folder):  # the number may belong to another by now
            kernel32.TerminateProcess(handle, 0)
            kernel32.WaitForSingleObject(handle, 5000)
    finally:
        kernel32.CloseHandle(handle)


def _without_this_python(environment: Mapping[str, str]) -> dict[str, str]:
    """The GStreamer packages put this Python's folders into many variables. The installed app
    must find its own."""
    here = Path(sys.prefix).as_posix().lower()
    kept = {
        name: ";".join(p for p in value.split(";") if here not in p.replace("\\", "/").lower())
        for name, value in environment.items()
    }
    platform.drop_gstreamer_paths(kept)
    return {name: value for name, value in kept.items() if value}


def _list_plugins(target: Path) -> None:
    """GStreamer looks through its plugins once, here and not at the first start."""
    code = (
        "import os; from padbridge import platform; platform.own_gstreamer_list(os.environ); "
        "from padbridge.encode.probe import probe_encoders; probe_encoders()"
    )
    with contextlib.suppress(OSError, subprocess.SubprocessError):
        environment = _without_this_python(os.environ)
        subprocess.run(
            [str(target / "python" / "python.exe"), "-c", code], env=environment, timeout=120,
            check=False, capture_output=True, creationflags=platform.NO_WINDOW,
        )  # fmt: skip


def _move_when_free(source: Path, target: Path, seconds: float = CLOSING_SECONDS) -> None:
    """Konkatter's programs close a moment after they are told to."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            source.rename(target)
            return
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
        time.sleep(0.1)


def install(source: Path, target: Path | None = None) -> Path:
    """Replaces an older copy, and keeps it if the new one cannot be put in place."""
    from padbridge.windows import service

    target = target or default_folder()
    if target.exists() and not any((target / name).exists() for name in PROGRAMS):
        raise OSError(f"{target} holds something else")
    close_window(target)
    service.stop()
    new, old = target.with_name("PadBridge.new"), target.with_name("PadBridge.old")
    for left in (new, old):
        if left.exists():
            shutil.rmtree(left)
    shutil.copytree(source, new)
    if target.exists():
        _move_when_free(target, old)  # fails while in use, before anything is changed
    new.rename(target)
    shutil.rmtree(old, ignore_errors=True)
    program = target / "Konkatter.exe"
    _list_plugins(target)
    _make_shortcut(program)
    service.keep_at_login(program)
    old_shortcut().unlink(missing_ok=True)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
        for name, value in {
            "DisplayName": "Konkatter", "DisplayVersion": __version__, "Publisher": "Konkatter",
            "DisplayIcon": str(program), "InstallLocation": str(target),
            "UninstallString": f'"{program}" --uninstall',
        }.items():  # fmt: skip
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)
    return program


def _ask(text: str) -> bool:
    kind = YES_NO | QUESTION
    return bool(ctypes.windll.user32.MessageBoxW(None, text, "Konkatter", kind) == YES)


def uninstall() -> int:
    """What Windows' Settings run. Pairings stay, for a later installation."""
    from padbridge.windows import camera_setup, driver, service, setup

    program = launcher()
    if program is None or not _ask("Remove Konkatter from this PC?"):
        return 1
    close_window(program.parent)
    service.uninstall()
    if driver.folder().exists() and _ask("Also remove the extra monitor driver?"):
        with contextlib.suppress(OSError):
            setup.remove_driver()
    if camera_setup.installed() and _ask("Also remove Konkatter's cameras?"):
        with contextlib.suppress(OSError):
            setup.remove_camera()
    shortcut().unlink(missing_ok=True)
    old_shortcut().unlink(missing_ok=True)
    with contextlib.suppress(FileNotFoundError):
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
    # This Python runs from that folder, so Windows can only delete it a moment later.
    subprocess.Popen(
        f'cmd /c ping -n 4 127.0.0.1 >nul & rmdir /s /q "{program.parent}"',
        cwd=os.environ["SYSTEMROOT"], creationflags=platform.NO_WINDOW,
    )  # fmt: skip
    return 0


if __name__ == "__main__":
    sys.exit(uninstall())
