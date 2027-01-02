"""Windows' display list and settings, through user32."""

from __future__ import annotations

import ctypes
import struct
import sys
from ctypes import wintypes
from dataclasses import dataclass

DRIVER_NAME = "Virtual Display Driver"
DRIVER_MONITOR = "MTT1337"  # in the device path of its monitor
ATTACHED, PRIMARY = 0x1, 0x4
DM_POSITION, DM_WIDTH, DM_HEIGHT, DM_FREQUENCY = 0x20, 0x80000, 0x100000, 0x400000
CDS_UPDATEREGISTRY, CDS_NORESET = 0x1, 0x10000000
ENUM_CURRENT = 0xFFFFFFFF
QDC_ONLY_ACTIVE_PATHS = 2
SDC_USE_SUPPLIED, SDC_APPLY, SDC_SAVE, SDC_ALLOW_CHANGES = 0x20, 0x80, 0x200, 0x400
PATH_SIZE, MODE_SIZE = 72, 64
BUILTIN = {0x80000000, 6, 11, 13}  # internal, LVDS, embedded DisplayPort and UDI
PER_MONITOR_AWARE_V2 = -4

if sys.platform == "win32":
    user32 = ctypes.WinDLL("user32", use_last_error=True)


class DisplayError(RuntimeError):
    pass


class _Device(ctypes.Structure):
    _fields_ = (
        ("cb", wintypes.DWORD), ("name", wintypes.WCHAR * 32), ("text", wintypes.WCHAR * 128),
        ("flags", wintypes.DWORD), ("id", wintypes.WCHAR * 128), ("key", wintypes.WCHAR * 128),
    )  # fmt: skip


class _Mode(ctypes.Structure):  # DEVMODEW, with the fields that displays use
    _fields_ = (
        ("device", wintypes.WCHAR * 32), ("spec", wintypes.WORD), ("driver", wintypes.WORD),
        ("size", wintypes.WORD), ("extra", wintypes.WORD), ("fields", wintypes.DWORD),
        ("x", wintypes.LONG), ("y", wintypes.LONG), ("orientation", wintypes.DWORD),
        ("fixed", wintypes.DWORD), ("color", ctypes.c_short), ("duplex", ctypes.c_short),
        ("yres", ctypes.c_short), ("tt", ctypes.c_short), ("collate", ctypes.c_short),
        ("form", wintypes.WCHAR * 32), ("logpixels", wintypes.WORD), ("bits", wintypes.DWORD),
        ("width", wintypes.DWORD), ("height", wintypes.DWORD), ("flags", wintypes.DWORD),
        ("frequency", wintypes.DWORD), ("rest", wintypes.DWORD * 8),
    )  # fmt: skip


@dataclass(frozen=True)
class Screen:
    device: str  # \\.\DISPLAY2
    attached: bool  # part of the desktop now
    primary: bool = False
    virtual: bool = False  # PadBridge's own
    x: int = 0
    y: int = 0
    width: int = 0
    height: int = 0
    refresh: float = 0.0
    name: str = ""
    builtin: bool = False


def be_dpi_aware() -> None:
    """Real pixels everywhere. Without this Windows scales coordinates for old programs."""
    user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(PER_MONITOR_AWARE_V2))


def _current(device: str) -> _Mode | None:
    mode = _Mode(size=ctypes.sizeof(_Mode))
    found = user32.EnumDisplaySettingsExW(
        device, wintypes.DWORD(ENUM_CURRENT), ctypes.byref(mode), 0
    )
    return mode if found else None


def _paths() -> tuple[list[bytes], int, bytes]:
    """Which display shows on which monitor now: (paths, number of modes, modes)."""
    paths, modes = wintypes.UINT(), wintypes.UINT()
    flags = QDC_ONLY_ACTIVE_PATHS
    if user32.GetDisplayConfigBufferSizes(flags, ctypes.byref(paths), ctypes.byref(modes)):
        return [], 0, b""
    path_data = ctypes.create_string_buffer(PATH_SIZE * max(paths.value, 1))
    mode_data = ctypes.create_string_buffer(MODE_SIZE * max(modes.value, 1))
    if user32.QueryDisplayConfig(
        flags, ctypes.byref(paths), path_data, ctypes.byref(modes), mode_data, None
    ):
        return [], 0, b""
    found = [path_data.raw[i * PATH_SIZE : (i + 1) * PATH_SIZE] for i in range(paths.value)]
    return found, modes.value, mode_data.raw


def _is_virtual(target: bytes) -> bool:
    return DRIVER_MONITOR in _text(target[164:420])


def _labels() -> dict[str, tuple[str, bool]]:
    """Device name -> (the monitor's own name, whether it is built in)."""
    found: dict[str, tuple[str, bool]] = {}
    for path in _paths()[0]:
        source = _device_info(1, 84, path[0:8], path[8:12])
        target = _device_info(2, 420, path[20:28], path[28:32])
        if source is None or target is None:
            continue
        device = _text(source[20:84])
        if device in found and _is_virtual(target):
            continue  # duplicated: the real monitor names it
        technology = struct.unpack_from("<I", target, 24)[0]
        found[device] = (_text(target[36:164]), technology in BUILTIN)
    return found


def _without_virtual(paths: list[bytes]) -> list[bytes]:
    targets = [(p, _device_info(2, 420, p[20:28], p[28:32])) for p in paths]
    return [p for p, target in targets if target is None or not _is_virtual(target)]


def virtual_in_use() -> bool:
    """Whether Windows shows a picture on the driver's monitor, also as a duplicate."""
    paths = _paths()[0]
    return len(_without_virtual(paths)) < len(paths)


def drop_virtual() -> None:
    """Take the driver's monitor out of the desktop, whether it extends or duplicates it."""
    paths, mode_count, modes = _paths()
    kept = _without_virtual(paths)
    if len(kept) == len(paths):
        return
    if not kept:
        raise DisplayError("the virtual monitor is the only display in use")
    result = user32.SetDisplayConfig(
        len(kept), b"".join(kept), mode_count, modes,
        SDC_APPLY | SDC_USE_SUPPLIED | SDC_SAVE | SDC_ALLOW_CHANGES,
    )  # fmt: skip
    if result:
        raise DisplayError(f"Windows kept the virtual monitor (code {result})")


def _device_info(kind: int, size: int, adapter: bytes, item: bytes) -> bytes | None:
    packet = ctypes.create_string_buffer(struct.pack("<II", kind, size) + adapter + item, size)
    return None if user32.DisplayConfigGetDeviceInfo(packet) else packet.raw


def _text(raw: bytes) -> str:
    return raw.decode("utf-16-le", "replace").split("\0")[0]


def screens() -> list[Screen]:
    labels = _labels()
    found = []
    index = 0
    while True:
        device = _Device(cb=ctypes.sizeof(_Device))
        if not user32.EnumDisplayDevicesW(None, index, ctypes.byref(device), 0):
            return found
        index += 1
        virtual = device.text == DRIVER_NAME
        attached = bool(device.flags & ATTACHED)
        mode = _current(device.name) if attached else None
        if mode is None:
            found.append(Screen(device.name, False, virtual=virtual))
            continue
        name, builtin = labels.get(device.name, ("", False))
        found.append(
            Screen(
                device.name, True, bool(device.flags & PRIMARY), virtual, mode.x, mode.y,
                mode.width, mode.height, float(mode.frequency), name, builtin,
            )
        )  # fmt: skip


def monitor_handle(device: str) -> int | None:
    """The HMONITOR of a display. It changes when the arrangement does, so never keep it."""
    screen = next((s for s in screens() if s.device == device and s.attached), None)
    if screen is None:
        return None
    user32.MonitorFromPoint.restype = wintypes.HMONITOR
    return user32.MonitorFromPoint(wintypes.POINT(screen.x, screen.y), 0)


def _change(device: str, mode: _Mode) -> None:
    flags = CDS_UPDATEREGISTRY | CDS_NORESET
    result = user32.ChangeDisplaySettingsExW(device, ctypes.byref(mode), None, flags, None)
    if result == 0:
        result = user32.ChangeDisplaySettingsExW(None, None, None, 0, None)
    if result != 0:
        raise DisplayError(f"Windows refused the display settings (code {result})")


def attach(device: str, width: int, height: int, x: int, y: int, refresh: int = 60) -> None:
    """Make a display part of the desktop, with this size and place."""
    fields = DM_POSITION | DM_WIDTH | DM_HEIGHT | DM_FREQUENCY
    _change(device, _Mode(
        size=ctypes.sizeof(_Mode), fields=fields, x=x, y=y,
        width=width, height=height, frequency=refresh,
    ))  # fmt: skip


def cover(window: int, screen: Screen) -> None:
    """Put a window over a whole display. Qt may open it on another one than it was told."""
    no_focus, show = 0x10, 0x40
    user32.SetWindowPos(
        wintypes.HWND(window), None, screen.x, screen.y, screen.width, screen.height,
        no_focus | 0x4 | show,
    )  # fmt: skip


def display_of(window: int) -> str:
    """The name of the display that a window is on."""
    user32.MonitorFromWindow.restype = wintypes.HMONITOR
    monitor = user32.MonitorFromWindow(wintypes.HWND(window), 2)
    info = ctypes.create_string_buffer(struct.pack("<I", 104), 104)  # MONITORINFOEXW
    found = user32.GetMonitorInfoW(wintypes.HMONITOR(monitor), info)
    return _text(info.raw[40:104]) if found else ""


def bring_to_front(window: int) -> None:
    """Windows keeps a background program's window behind the others; being topmost for a
    moment puts it in front without taking the keyboard."""
    keep = 0x1 | 0x2 | 0x10  # size, position, and focus stay
    for place in (-1, -2):  # topmost, then not
        user32.SetWindowPos(wintypes.HWND(window), wintypes.HWND(place), 0, 0, 0, 0, keep)
