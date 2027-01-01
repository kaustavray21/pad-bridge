"""PadBridge as an installed app of this user: its folder, Start menu entry, and removal."""

from __future__ import annotations

import contextlib
import ctypes
import os
import shutil
import subprocess
import sys
import winreg
from pathlib import Path

from padbridge import __version__, platform

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\PadBridge"
YES, YES_NO, QUESTION = 6, 0x4, 0x20


def default_folder() -> Path:
    return Path(os.environ["LOCALAPPDATA"]) / "Programs" / "PadBridge"


def launcher() -> Path | None:
    """PadBridge.exe, when this is the packaged app and not a copy of the source."""
    path = Path(sys.executable).parent.parent / "PadBridge.exe"
    return path if path.exists() else None


def shortcut() -> Path:
    return Path(os.environ["APPDATA"]) / "Microsoft/Windows/Start Menu/Programs/PadBridge.lnk"


def _make_shortcut(program: Path) -> None:
    from comtypes.client import CreateObject

    link = CreateObject("WScript.Shell", dynamic=True).CreateShortcut(str(shortcut()))
    link.TargetPath = str(program)
    link.WorkingDirectory = str(program.parent)
    link.Description = "Use an Android device as a screen of this PC"
    link.Save()


def install(source: Path, target: Path | None = None) -> Path:
    """Replaces an older copy, and keeps it if the new one cannot be put in place."""
    from padbridge.windows import service

    target = target or default_folder()
    if target.exists() and not (target / "PadBridge.exe").exists():
        raise OSError(f"{target} holds something else")
    service.stop()
    new, old = target.with_name("PadBridge.new"), target.with_name("PadBridge.old")
    for left in (new, old):
        if left.exists():
            shutil.rmtree(left)
    shutil.copytree(source, new)
    if target.exists():
        target.rename(old)  # fails while its window is open, before anything is changed
    new.rename(target)
    shutil.rmtree(old, ignore_errors=True)
    program = target / "PadBridge.exe"
    _make_shortcut(program)
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
        for name, value in {
            "DisplayName": "PadBridge", "DisplayVersion": __version__, "Publisher": "PadBridge",
            "DisplayIcon": str(program), "InstallLocation": str(target),
            "UninstallString": f'"{program}" --uninstall',
        }.items():  # fmt: skip
            winreg.SetValueEx(key, name, 0, winreg.REG_SZ, value)
        for name in ("NoModify", "NoRepair"):
            winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 1)
    return program


def _ask(text: str) -> bool:
    kind = YES_NO | QUESTION
    return bool(ctypes.windll.user32.MessageBoxW(None, text, "PadBridge", kind) == YES)


def uninstall() -> int:
    """What Windows' Settings run. Pairings stay, for a later installation."""
    from padbridge.windows import driver, service, setup

    program = launcher()
    if program is None or not _ask("Remove PadBridge from this PC?"):
        return 1
    service.uninstall()
    if driver.folder().exists() and _ask("Also remove the extra monitor driver?"):
        with contextlib.suppress(OSError):
            setup.remove_driver()
    shortcut().unlink(missing_ok=True)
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
