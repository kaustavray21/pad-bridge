"""Installs and removes the display driver. Runs as administrator: ``padbridge driver``.

The driver is the Virtual Display Driver (MIT), pinned to one release and checked against its
published SHA-256. It and its settings are kept in Program Files, where only administrators
can change them.
"""

from __future__ import annotations

import contextlib
import ctypes
import hashlib
import io
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import winreg
import zipfile
from collections.abc import Callable, Iterable
from ctypes import wintypes
from pathlib import Path

from padbridge import platform
from padbridge.windows import screens

VERSION = "26.12.3"
URL = (
    "https://github.com/VirtualDrivers/Virtual-Display-Driver/releases/download/"
    f"{VERSION}/VirtualDisplayDriver-x64.Driver.Only.zip"
)
SHA256 = "9238068c6288e05445381e7bfb111d71e1a554d44f5f9293d5156d181c83c066"
MAX_SIZE = 4 * 1024 * 1024
FILES = ("MttVDD.inf", "MttVDD.cat", "MttVDD.dll")
SIZES = ((1792, 1280), (2304, 1648), (1280, 912), (1920, 1080))

HARDWARE_ID = r"Root\MttVDD"
DEVICES_KEY = r"SYSTEM\CurrentControlSet\Enum\ROOT\DISPLAY"
CLASSES_KEY = r"SYSTEM\CurrentControlSet\Control\Class"
SETTINGS_KEY = r"SOFTWARE\MikeTheTech\VirtualDisplayDriver"
RESTORE_KEY = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\SystemRestore"
APPEAR_SECONDS = 20.0
NEEDS_RESTART = (0, 3010)  # pnputil: done, and done once Windows restarts


class DriverError(RuntimeError):
    pass


def folder() -> Path:
    """From the registry, not from the environment, which any program of the user can set."""
    path = r"SOFTWARE\Microsoft\Windows\CurrentVersion"
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
        return Path(winreg.QueryValueEx(key, "ProgramFilesDir")[0]) / "PadBridge" / "driver"


def log_path() -> Path:
    return folder().parent / "driver.log"


def settings_xml(sizes: Iterable[tuple[int, int]] = SIZES) -> str:
    modes = "".join(
        f"<resolution><width>{w}</width><height>{h}</height>"
        "<refresh_rate>60</refresh_rate></resolution>"
        for w, h in sizes
    )
    return (
        "<?xml version='1.0' encoding='utf-8'?>\n<vdd_settings>"
        "<monitors><count>1</count></monitors><gpu><friendlyname>default</friendlyname></gpu>"
        f"<global><g_refresh_rate>60</g_refresh_rate></global><resolutions>{modes}</resolutions>"
        "<logging><SendLogsThroughPipe>false</SendLogsThroughPipe><logging>false</logging>"
        "<debuglogging>false</debuglogging></logging>"
        "<cursor><HardwareCursor>true</HardwareCursor></cursor></vdd_settings>\n"
    )


def unpack(data: bytes, target: Path) -> None:
    """Only the known files of the known release."""
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise DriverError("the downloaded driver does not match its published checksum")
    target.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        for name in FILES:
            (target / name).write_bytes(archive.read(name))
    (target / "vdd_settings.xml").write_text(settings_xml(), encoding="utf-8")


def download() -> bytes:
    request = urllib.request.Request(URL, headers={"User-Agent": "padbridge"})
    with urllib.request.urlopen(request, timeout=60, context=platform.tls_context()) as response:
        return response.read(MAX_SIZE + 1)


def restore_points_on() -> bool:
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RESTORE_KEY) as key:
            return bool(winreg.QueryValueEx(key, "RPSessionInterval")[0])
    except OSError:
        return False


def make_restore_point() -> None:
    """Windows makes at most one a day, so a recent one also counts."""
    script = (
        "$ErrorActionPreference='Stop';"
        "Checkpoint-Computer -Description 'Before the PadBridge display driver'"
        " -RestorePointType DEVICE_DRIVER_INSTALL -WarningAction SilentlyContinue;"
        "$last=(Get-ComputerRestorePoint | Select-Object -Last 1).CreationTime;"
        "$made=[Management.ManagementDateTimeConverter]::ToDateTime($last);"
        "if ($made -lt (Get-Date).AddHours(-25)) { exit 1 }"
    )
    shell = _system("WindowsPowerShell", "v1.0", "powershell.exe")
    # A newer PowerShell leaves its own module folders here, which this one cannot load.
    environment = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    done = subprocess.run(
        [shell, "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True, text=True, timeout=240, env=environment,
        creationflags=platform.NO_WINDOW,
    )  # fmt: skip
    if done.returncode:
        raise DriverError(f"Windows made no restore point: {done.stderr.strip()[:300]}")


def _system(*parts: str) -> str:
    buffer = ctypes.create_unicode_buffer(260)
    ctypes.windll.kernel32.GetSystemDirectoryW(buffer, 260)
    return str(Path(buffer.value, *parts))


def _values(path: str, *names: str) -> dict[str, object]:
    found = {}
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path) as key:
        for name in names:
            try:
                found[name] = winreg.QueryValueEx(key, name)[0]
            except OSError:
                continue
    return found


def devices() -> list[tuple[str, str]]:
    """The driver's devices: (instance ID, its INF file in Windows' driver store or "")."""
    found = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, DEVICES_KEY) as key:
            names = [winreg.EnumKey(key, i) for i in range(winreg.QueryInfoKey(key)[0])]
    except OSError:
        return []
    for name in names:
        device = _values(rf"{DEVICES_KEY}\{name}", "HardwareID", "Driver")
        ids = device.get("HardwareID") or []
        if HARDWARE_ID.lower() not in [str(i).lower() for i in ids]:
            continue
        inf = ""
        if device.get("Driver"):
            with contextlib.suppress(OSError, KeyError):
                inf = str(_values(rf"{CLASSES_KEY}\{device['Driver']}", "InfPath")["InfPath"])
        found.append((rf"ROOT\DISPLAY\{name}", inf))
    return found


class _Guid(ctypes.Structure):
    _fields_ = (("bytes", ctypes.c_ubyte * 16),)


class _DeviceInfo(ctypes.Structure):  # SP_DEVINFO_DATA
    _fields_ = (
        ("size", wintypes.DWORD), ("guid", _Guid), ("instance", wintypes.DWORD),
        ("reserved", ctypes.c_void_p),
    )  # fmt: skip


def _checked(result: int) -> None:
    if not result:
        code = ctypes.get_last_error()
        raise DriverError(f"{ctypes.FormatError(code).strip()} (code {code & 0xFFFFFFFF:#x})")


def create_device(inf: Path) -> bool:
    """Adds the device and gives it the driver. True when Windows has to restart."""
    setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
    newdev = ctypes.WinDLL("newdev", use_last_error=True)
    setupapi.SetupDiCreateDeviceInfoList.restype = ctypes.c_void_p
    guid, name = _Guid(), ctypes.create_unicode_buffer(32)
    _checked(setupapi.SetupDiGetINFClassW(str(inf), ctypes.byref(guid), name, 32, None))
    devices_ = setupapi.SetupDiCreateDeviceInfoList(ctypes.byref(guid), None)
    if devices_ in (None, ctypes.c_void_p(-1).value):
        _checked(0)
    handle = ctypes.c_void_p(devices_)
    try:
        info = _DeviceInfo(size=ctypes.sizeof(_DeviceInfo))
        generate_id, hardware_id, register = 0x1, 0x1, 0x19
        _checked(setupapi.SetupDiCreateDeviceInfoW(
            handle, name, ctypes.byref(guid), None, None, generate_id, ctypes.byref(info)
        ))  # fmt: skip
        ids = (HARDWARE_ID + "\0\0").encode("utf-16-le")
        _checked(setupapi.SetupDiSetDeviceRegistryPropertyW(
            handle, ctypes.byref(info), hardware_id, ids, len(ids)
        ))  # fmt: skip
        _checked(setupapi.SetupDiCallClassInstaller(register, handle, ctypes.byref(info)))
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(handle)
    restart = wintypes.BOOL()
    _checked(newdev.UpdateDriverForPlugAndPlayDevicesW(
        None, HARDWARE_ID, str(inf), 1, ctypes.byref(restart)
    ))  # fmt: skip
    return bool(restart.value)


def _pnputil(*args: str) -> None:
    done = subprocess.run(
        [_system("pnputil.exe"), *args], capture_output=True, text=True, timeout=120,
        creationflags=platform.NO_WINDOW,
    )  # fmt: skip
    if done.returncode not in NEEDS_RESTART:
        raise DriverError(f"pnputil {args[0]} failed: {done.stdout.strip()[-300:]}")


def detach_when_it_appears(seconds: float = APPEAR_SECONDS) -> None:
    """Windows adds a new monitor to the desktop; PadBridge wants it only with a tablet."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        own = next((s for s in screens.screens() if s.virtual), None)
        if own is not None and own.attached:
            screens.detach(own.device)
            return
        time.sleep(0.25)
    if not any(s.virtual for s in screens.screens()):
        raise DriverError("the driver was installed, but its monitor did not appear")


def install(say: Callable[[str], None], *, restore_point: bool = True) -> None:
    if devices():
        raise DriverError("the Virtual Display Driver is already installed")
    target = folder()
    say(f"downloading version {VERSION}")
    data = download()
    if restore_point:
        say("making a restore point")
        make_restore_point()
    try:
        unpack(data, target)
        with winreg.CreateKey(winreg.HKEY_LOCAL_MACHINE, SETTINGS_KEY) as key:
            winreg.SetValueEx(key, "VDDPATH", 0, winreg.REG_SZ, str(target))
        say("adding the device")
        restart = create_device(target / FILES[0])
        say("Windows wants to restart" if restart else "waiting for the monitor")
        if not restart:
            detach_when_it_appears()
    except BaseException as exc:
        say(f"failed, undoing: {exc}")
        if target.exists():
            remove(say)
        raise


def remove(say: Callable[[str], None]) -> None:
    """Only what PadBridge installed: then its folder is there."""
    target = folder()
    if not target.exists():
        raise DriverError("PadBridge did not install this driver, so it does not remove it")
    for instance, inf in devices():
        say(f"removing {instance} {inf}")
        _pnputil("/remove-device", instance)
        if inf:
            _pnputil("/delete-driver", inf, "/uninstall")
    with contextlib.suppress(FileNotFoundError):
        winreg.DeleteKey(winreg.HKEY_LOCAL_MACHINE, SETTINGS_KEY)
    shutil.rmtree(target)


def main(action: str, *, restore_point: bool = True) -> int:
    if not ctypes.windll.shell32.IsUserAnAdmin():
        print("padbridge: this needs an administrator", file=sys.stderr)
        return 1
    path = log_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as log:

        def say(text: str) -> None:
            log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {action}: {text}\n")
            log.flush()
            print(text)

        try:
            if action == "install":
                install(say, restore_point=restore_point)
            else:
                remove(say)
        except (DriverError, screens.DisplayError, OSError, subprocess.TimeoutExpired) as exc:
            say(f"failed: {exc}")
            return 1
        say("done")
    return 0
