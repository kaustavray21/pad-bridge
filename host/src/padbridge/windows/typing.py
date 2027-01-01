"""Key presses for Windows."""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes

log = logging.getLogger("padbridge.input")

KEYBOARD, EXTENDED, KEY_UP, UNICODE = 1, 0x1, 0x2, 0x4
# X11 keysym -> virtual key, and whether it is one of the "extended" keys
KEYS = {
    0xFF08: (0x08, False), 0xFF09: (0x09, False), 0xFF0D: (0x0D, False), 0xFF1B: (0x1B, False),
    0xFFFF: (0x2E, True), 0xFF50: (0x24, True), 0xFF57: (0x23, True), 0xFF51: (0x25, True),
    0xFF52: (0x26, True), 0xFF53: (0x27, True), 0xFF54: (0x28, True), 0xFF55: (0x21, True),
    0xFF56: (0x22, True), 0xFFE1: (0x10, False), 0xFFE3: (0x11, False), 0xFFE9: (0x12, False),
}  # fmt: skip


class _Key(ctypes.Structure):  # KEYBDINPUT
    _fields_ = (
        ("vk", wintypes.WORD), ("scan", wintypes.WORD), ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD), ("extra", ctypes.c_size_t),
    )  # fmt: skip


class _Union(ctypes.Union):
    _fields_ = (("key", _Key), ("size", ctypes.c_byte * (32 if ctypes.sizeof(ctypes.c_void_p) == 8
                                                         else 24)))  # fmt: skip


class Input(ctypes.Structure):  # INPUT
    _fields_ = (("type", wintypes.DWORD), ("u", _Union))


def events(keysym: int, pressed: bool) -> list[tuple[int, int, int]]:
    """(virtual key, scan, flags) for SendInput; empty for keys that Windows does not have here."""
    up = 0 if pressed else KEY_UP
    if keysym in KEYS:
        vk, extended = KEYS[keysym]
        return [(vk, 0, up | (EXTENDED if extended else 0))]
    if 0x20 <= keysym < 0x100:
        char = chr(keysym)
    elif 0x1000100 <= keysym <= 0x110FFFF:
        char = chr(keysym - 0x1000000)
    else:
        return []
    raw = char.encode("utf-16-le", "surrogatepass")
    units = [int.from_bytes(raw[i : i + 2], "little") for i in range(0, len(raw), 2)]
    return [(0, unit, UNICODE | up) for unit in units]


def type_key(keysym: int, pressed: bool) -> None:
    """Raises OSError if Windows refuses, as it does over an administrator's window."""
    keys = events(keysym, pressed)
    if not keys:
        return
    array = (Input * len(keys))()
    for item, (vk, scan, flags) in zip(array, keys, strict=True):
        item.type = KEYBOARD
        item.u.key = _Key(vk, scan, flags, 0, 0)
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    if user32.SendInput(len(keys), array, ctypes.sizeof(Input)) != len(keys):
        raise ctypes.WinError(ctypes.get_last_error())
