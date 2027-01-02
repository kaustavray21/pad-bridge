"""Which app uses a camera, and whether its window is on the tablet.

Windows reports the programs that use each camera. A browser or a meeting app reads the camera in
a helper process, so the window is looked for in its parents too.
"""

from __future__ import annotations

import contextlib
import ctypes
import logging
import threading
from collections.abc import Callable, Iterable
from ctypes import wintypes
from typing import Any

from padbridge.camera import NAMES
from padbridge.windows import screens

log = logging.getLogger("padbridge.camera")

LARGE = 1024
SHELL = {"explorer.exe", "svchost.exe", "services.exe", "sihost.exe"}  # no app's own parent
FRAME = "ApplicationFrameWindow"  # Windows' frame around the window of a Store app


class _Process(ctypes.Structure):  # PROCESSENTRY32W
    _fields_ = (
        ("size", wintypes.DWORD), ("usage", wintypes.DWORD), ("id", wintypes.DWORD),
        ("heap", ctypes.c_size_t), ("module", wintypes.DWORD), ("threads", wintypes.DWORD),
        ("parent", wintypes.DWORD), ("priority", wintypes.LONG), ("flags", wintypes.DWORD),
        ("name", wintypes.WCHAR * 260),
    )  # fmt: skip


def processes() -> dict[int, tuple[int, str]]:
    """Process -> (its parent, the name of its program)."""
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snapshot = wintypes.HANDLE(kernel.CreateToolhelp32Snapshot(0x2, 0))
    entry, found = _Process(size=ctypes.sizeof(_Process)), {}
    try:
        more = kernel.Process32FirstW(snapshot, ctypes.byref(entry))
        while more:
            found[entry.id] = (entry.parent, entry.name.lower())
            more = kernel.Process32NextW(snapshot, ctypes.byref(entry))
    finally:
        kernel.CloseHandle(snapshot)
    return found


def windows() -> list[tuple[int, int]]:
    """(window, process) of the apps' windows, the one used last first."""
    user32 = ctypes.WinDLL("user32")
    found: list[tuple[int, int]] = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)

    def owner(window: int) -> int:
        number = wintypes.DWORD()
        user32.GetWindowThreadProcessId(wintypes.HWND(window), ctypes.byref(number))
        return number.value

    def add(window: int, _: int) -> bool:
        handle, tool_window, hidden = wintypes.HWND(window), 0x80, wintypes.DWORD()
        if not user32.IsWindowVisible(handle) or user32.GetWindowTextLengthW(handle) == 0:
            return True
        if user32.GetWindowLongW(handle, -20) & tool_window:
            return True
        name = ctypes.create_unicode_buffer(64)
        user32.GetClassNameW(handle, name, 64)
        if name.value != FRAME:
            found.append((window, owner(window)))
            return True
        ctypes.windll.dwmapi.DwmGetWindowAttribute(handle, 14, ctypes.byref(hidden), 4)
        frame = owner(window)

        def inside(child: int, _: int) -> bool:
            if (process := owner(child)) != frame:
                found.append((window, process))
            return True

        if not hidden.value:
            user32.EnumChildWindows(handle, callback(inside), 0)
        return True

    user32.EnumWindows(callback(add), 0)
    return found


def window_of(
    users: Iterable[int], parents: dict[int, tuple[int, str]], there: list[tuple[int, int]]
) -> int | None:
    """The window of the nearest of these processes or their parents that has one. Of several,
    the one that was used last."""
    owners = {process for _, process in there}
    chosen = set()
    for process in users:
        seen: set[int] = set()
        while process in parents and process not in seen:
            seen.add(process)
            parent, name = parents[process]
            if name in SHELL:
                break
            if process in owners:
                chosen.add(process)
                break
            process = parent
    return next((window for window, process in there if process in chosen), None)


class CameraUsers:
    """Listens to Windows for who uses the camera with this name."""

    def __init__(self, name: str) -> None:
        self._name = name
        self._users: set[int] = set()
        self._monitor: Any = None
        self._lock = threading.Lock()

    def __call__(self) -> set[int]:
        with self._lock:
            if self._monitor is None:
                try:
                    self._monitor = _listen(self._heard)
                except OSError as exc:
                    self._monitor = False
                    log.warning("Windows does not tell who uses the camera",
                                extra={"fields": {"detail": str(exc)[:200]}})  # fmt: skip
        return set(self._users)

    def _heard(self, report: dict[str, set[int]]) -> None:
        for name, users in report.items():
            if name.startswith(self._name):
                self._users = users


def _listen(heard: Callable[[dict[str, set[int]]], None]) -> Any:
    """Calls ``heard`` with camera -> processes that stream from it, now and at every change."""
    import comtypes
    from comtypes import COMMETHOD, GUID, HRESULT, COMObject, IUnknown

    pointer = ctypes.POINTER

    def interface(name: str, number: str, *methods: Any) -> Any:
        return type(name, (IUnknown,), {"_iid_": GUID(number), "_methods_": list(methods)})

    def method(name: str, *args: Any) -> Any:
        return COMMETHOD([], HRESULT, name, *args)

    out, text = (["out"],), [
        (["in"], wintypes.LPWSTR), (["in"], wintypes.ULONG), (["in"], pointer(wintypes.ULONG)),
    ]  # fmt: skip
    process_type = interface(
        "IMFSensorProcessActivity", "{39DC7F4A-B141-4719-813C-A7F46162A2B8}",
        method("GetProcessId", (*out, pointer(wintypes.ULONG))),
        method("GetStreamingState", (*out, pointer(wintypes.BOOL))),
    )  # fmt: skip
    device_type = interface(
        "IMFSensorActivityReport", "{3E8C4BE1-A8C2-4528-90DE-2851BDE5FEAD}",
        method("GetFriendlyName", *text), method("GetSymbolicLink", *text),
        method("GetProcessCount", (*out, pointer(wintypes.ULONG))),
        method("GetProcessActivity", (["in"], wintypes.ULONG),
               (*out, pointer(pointer(process_type)))),
    )  # fmt: skip
    report_type = interface(
        "IMFSensorActivitiesReport", "{683F7A5E-4A19-43CD-B1A9-DBF4AB3F7777}",
        method("GetCount", (*out, pointer(wintypes.ULONG))),
        method("GetActivityReport", (["in"], wintypes.ULONG),
               (*out, pointer(pointer(device_type)))),
    )  # fmt: skip
    callback_type = interface(
        "IMFSensorActivitiesReportCallback",
        "{DE5072EE-DBE3-46DC-8A87-B6F631194751}",
        method("OnActivitiesReport", (["in"], pointer(report_type))),
    )
    monitor_type = interface(
        "IMFSensorActivityMonitor",
        "{D0CEF145-B3F4-4340-A2E5-7A5080CA05CB}",
        method("Start"),
        method("Stop"),
    )

    def read(report: Any) -> dict[str, set[int]]:
        found: dict[str, set[int]] = {}
        for index in range(report.GetCount()):
            device = report.GetActivityReport(index)
            name, size = ctypes.create_unicode_buffer(LARGE), wintypes.ULONG()
            device.GetFriendlyName(name, LARGE, ctypes.byref(size))
            users = found.setdefault(name.value, set())
            for at in range(device.GetProcessCount()):
                process = device.GetProcessActivity(at)
                if process.GetStreamingState():
                    users.add(process.GetProcessId())
        return found

    class Callback(COMObject):
        _com_interfaces_ = [callback_type]  # noqa: RUF012

        def OnActivitiesReport(self, report: Any) -> int:
            with contextlib.suppress(comtypes.COMError, OSError):
                heard(read(report))
            return 0

    from padbridge.windows.camera import start_media

    start_media()
    callback, monitor = Callback(), pointer(monitor_type)()
    create = ctypes.WinDLL("mfsensorgroup").MFCreateSensorActivityMonitor
    create.argtypes = [pointer(callback_type), pointer(pointer(monitor_type))]
    create.restype = ctypes.c_long
    code = create(callback.QueryInterface(callback_type), ctypes.byref(monitor))
    if code < 0:
        raise OSError(ctypes.FormatError(code))
    try:
        monitor.Start()
    except comtypes.COMError as exc:
        raise OSError(str(exc)) from exc
    return monitor, callback


_users = CameraUsers(NAMES["auto"])


def app_is_on(display: str) -> bool | None:
    """Whether the app that uses "Konkatter Camera" is on that display. None without an answer."""
    users = _users()
    window = window_of(users, processes(), windows()) if users else None
    return None if window is None else screens.display_of(window) == display
