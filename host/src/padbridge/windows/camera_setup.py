"""Puts PadBridge's cameras into Windows, once and as administrator: ``padbridge camera-setup``.

Windows' camera service runs as another user, so it only finds a DLL that is registered for the
whole PC, in a folder that everyone may read.
"""

from __future__ import annotations

import contextlib
import ctypes
import hashlib
import shutil
import sys
import winreg
from pathlib import Path

from padbridge import platform
from padbridge.windows import driver

DLL = Path(__file__).with_name("PadBridgeCamera.dll")  # made by packaging/windows/build.py
# The same as in camera.cpp
CLASSES = {
    "auto": "{2F0C1E0A-6C43-4B8E-9B1D-50AD0B71D6E1}",
    "tablet": "{2F0C1E0A-6C43-4B8E-9B1D-50AD0B71D6E2}",
}
KEY = r"SOFTWARE\Classes\CLSID"
FIRST_BUILD = 22000  # Windows 11
MISSING = "The PC has no PadBridge camera yet. Install it there in PadBridge's Settings."
TOO_OLD = "PadBridge's camera needs Windows 11."


def folder() -> Path:
    return driver.folder().with_name("camera")


def supported() -> bool:
    return sys.getwindowsversion().build >= FIRST_BUILD


def registered(kind: str) -> Path | None:
    with contextlib.suppress(OSError):
        path = rf"{KEY}\{CLASSES[kind]}\InprocServer32"
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
            return Path(str(winreg.QueryValueEx(key, "")[0]))
    return None


def installed() -> bool:
    return all((path := registered(kind)) is not None and path.exists() for kind in CLASSES)


def name_of(dll: Path) -> str:
    """Another name for every version: Windows may still use the last one."""
    return f"{dll.stem}-{hashlib.sha256(dll.read_bytes()).hexdigest()[:12]}.dll"


def up_to_date(dll: Path = DLL) -> bool:
    """Also when this copy of PadBridge comes without the DLL."""
    if not dll.exists():
        return True
    return all((path := registered(kind)) and path.name == name_of(dll) for kind in CLASSES)


def problem() -> str | None:
    """Why there is no camera, in words for the tablet."""
    if not supported():
        return TOO_OLD
    return None if installed() else MISSING


def ready() -> bool:
    return problem() is None


def install(dll: Path = DLL) -> None:
    if not supported():
        raise OSError(TOO_OLD)
    target = folder() / name_of(dll)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        shutil.copyfile(dll, target)
    for kind, number in CLASSES.items():
        with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, rf"{KEY}\{number}\InprocServer32") as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, str(target))
            winreg.SetValueEx(key, "ThreadingModel", 0, winreg.REG_SZ, "Both")
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, rf"{KEY}\{number}", 0, winreg.KEY_SET_VALUE
        ) as key:
            winreg.SetValueEx(key, "", 0, winreg.REG_SZ, f"PadBridge camera ({kind})")
    for old in target.parent.glob("PadBridgeCamera-*.dll"):
        if old != target:
            _delete(old)


def remove() -> None:
    for number in CLASSES.values():
        for path in (rf"{KEY}\{number}\InprocServer32", rf"{KEY}\{number}"):
            with contextlib.suppress(FileNotFoundError):
                winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, path)
    for old in folder().glob("PadBridgeCamera-*.dll"):
        _delete(old)
    with contextlib.suppress(OSError):
        folder().rmdir()


def _delete(path: Path) -> None:
    """Now, or at the next start of Windows while the camera service still has it open."""
    try:
        path.unlink()
    except OSError:
        ctypes.windll.kernel32.MoveFileExW(str(path), None, 0x4)


def main(action: str) -> int:
    if not ctypes.windll.shell32.IsUserAnAdmin():
        from padbridge.windows.setup import run_as_administrator

        try:
            return run_as_administrator(platform.self_command("camera-setup", action))
        except OSError as exc:
            print(f"padbridge: {exc}", file=sys.stderr)
            return 1
    try:
        install() if action == "install" else remove()
    except OSError as exc:
        print(f"padbridge: {exc}", file=sys.stderr)
        return 1
    print("The cameras are installed." if action == "install" else "The cameras are removed.")
    return 0
