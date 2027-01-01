"""What needs an administrator: the firewall rule, the display driver and the cameras."""

from __future__ import annotations

import ctypes
import os
import subprocess
import sys
import winreg
from ctypes import wintypes

from padbridge import platform
from padbridge.windows import driver, screens

RULE = "PadBridge"
RULES_KEY = (
    r"SYSTEM\CurrentControlSet\Services\SharedAccess\Parameters\FirewallPolicy\FirewallRules"
)
CANCELLED = 1223


def driver_installed() -> bool:
    return any(s.virtual for s in screens.screens())


def firewall_program() -> str:
    """The program that listens, without links, which the firewall does not follow."""
    program = os.path.realpath(sys._base_executable)  # a virtual environment only starts it
    return os.path.join(os.path.dirname(program), platform.python_name())


def _rules() -> list[str]:
    found = []
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, RULES_KEY) as key:
            for index in range(winreg.QueryInfoKey(key)[1]):
                found.append(str(winreg.EnumValue(key, index)[1]))
    except OSError:
        pass
    return found


def _profiles() -> set[str]:
    """The kinds of network this PC is on now."""
    from padbridge.windows.sound import on_com_thread

    def read() -> int:
        from comtypes.client import CreateObject

        return int(CreateObject("HNetCfg.FwPolicy2", dynamic=True).CurrentProfileTypes)

    now = on_com_thread(read)
    names = {1: "Domain", 2: "Private", 4: "Public"}
    return {name for bit, name in names.items() if now & bit}


def rules_allow(rules: list[str], program: str, profiles: set[str]) -> bool:
    """Whether the program may be reached on all these networks. A rule that blocks it wins."""
    allowed: set[str] = set()
    for rule in rules:
        fields = [part.partition("=")[::2] for part in rule.split("|")]
        values = dict(fields)
        if values.get("App", "").lower() != program.lower() or values.get("Dir") != "In":
            continue
        covers = {value for name, value in fields if name == "Profile"} or profiles
        if values.get("Active") != "TRUE" or not covers & profiles:
            continue
        if values.get("Action") == "Block":
            return False
        if values.get("Protocol", "6") == "6":  # TCP, or any
            allowed |= covers
    return bool(profiles) and profiles <= allowed


def firewall_allowed() -> bool:
    try:
        return rules_allow(_rules(), firewall_program(), _profiles())
    except OSError:  # includes COM's errors
        return False


class _Execute(ctypes.Structure):  # SHELLEXECUTEINFOW
    _fields_ = (
        ("size", wintypes.DWORD), ("mask", wintypes.ULONG), ("window", wintypes.HWND),
        ("verb", wintypes.LPCWSTR), ("file", wintypes.LPCWSTR), ("arguments", wintypes.LPCWSTR),
        ("directory", wintypes.LPCWSTR), ("show", ctypes.c_int), ("app", wintypes.HINSTANCE),
        ("idlist", ctypes.c_void_p), ("class_name", wintypes.LPCWSTR), ("key", wintypes.HKEY),
        ("hotkey", wintypes.DWORD), ("icon", wintypes.HANDLE), ("process", wintypes.HANDLE),
    )  # fmt: skip


def run_as_administrator(command: list[str], seconds: float = 300) -> int:
    """Blocking. The exit code; raises OSError if the user says no."""
    keep_handle, no_ui = 0x40, 0x400
    info = _Execute(
        size=ctypes.sizeof(_Execute), mask=keep_handle | no_ui, verb="runas", file=command[0],
        arguments=subprocess.list2cmdline(command[1:]), show=0,
    )  # fmt: skip
    shell32 = ctypes.WinDLL("shell32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    if not shell32.ShellExecuteExW(ctypes.byref(info)):
        code = ctypes.get_last_error()
        raise OSError("not allowed by you" if code == CANCELLED else ctypes.FormatError(code))
    process = wintypes.HANDLE(info.process)
    try:
        if kernel32.WaitForSingleObject(process, int(seconds * 1000)) != 0:
            raise OSError("it takes too long; look for a window behind this one")
        code = wintypes.DWORD()
        kernel32.GetExitCodeProcess(process, ctypes.byref(code))
        return code.value
    finally:
        kernel32.CloseHandle(process)


def allow_firewall() -> str:
    """Blocking: "" or what went wrong. Only for this program, and only from the local network."""
    netsh = rf"{_system_folder()}\netsh.exe"
    code = run_as_administrator([
        netsh, "advfirewall", "firewall", "add", "rule", f"name={RULE}", "dir=in",
        "action=allow", f"program={firewall_program()}", "remoteip=localsubnet", "profile=any",
        "enable=yes",
    ])  # fmt: skip
    return "" if code == 0 else f"Windows refused the rule (code {code})"


def _system_folder() -> str:
    folder = ctypes.create_unicode_buffer(260)
    ctypes.windll.kernel32.GetSystemDirectoryW(folder, 260)
    return folder.value


def install_driver(restore_point: bool = True) -> str:
    """Blocking: "" or what went wrong."""
    return _driver("install", *([] if restore_point else ["--without-restore-point"]))


def remove_driver() -> str:
    return _driver("remove")


def _driver(*args: str) -> str:
    code = run_as_administrator(platform.self_command("driver", *args))
    return "" if code == 0 else f"the driver setup failed; see {driver.log_path()}"


def install_camera() -> str:
    """Blocking: "" or what went wrong."""
    return _camera("install")


def remove_camera() -> str:
    return _camera("remove")


def _camera(action: str) -> str:
    code = run_as_administrator(platform.self_command("camera-setup", action))
    return "" if code == 0 else f"the camera setup failed (code {code})"
