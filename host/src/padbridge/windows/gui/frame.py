"""What Windows itself draws around the window: Mica, a dark title bar, round corners."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes

MICA_BUILD = 22621  # Windows 11 22H2; before it, apps could not ask for Mica
DARK_TITLE, CORNERS, BACKDROP = 20, 33, 38  # DWMWA_...
ROUND, NO_BACKDROP, MICA = 2, 1, 2
ANIMATIONS = 0x1042  # SPI_GETCLIENTAREAANIMATION
HIGH_CONTRAST, HIGH_CONTRAST_ON = 0x42, 1  # SPI_GETHIGHCONTRAST, HCF_HIGHCONTRASTON
PERSONAL = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
ACCENT = r"Software\Microsoft\Windows\CurrentVersion\Explorer\Accent"


class _HighContrast(ctypes.Structure):
    _fields_ = [
        ("size", wintypes.UINT), ("flags", wintypes.DWORD), ("scheme", wintypes.LPWSTR),
    ]  # fmt: skip


def _setting(key: str, name: str) -> object:
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as opened:
            return winreg.QueryValueEx(opened, name)[0]
    except OSError:
        return None


def high_contrast() -> bool:
    found = _HighContrast(size=ctypes.sizeof(_HighContrast))
    ctypes.windll.user32.SystemParametersInfoW(
        HIGH_CONTRAST, found.size, ctypes.byref(found), 0
    )  # fmt: skip
    return bool(found.flags & HIGH_CONTRAST_ON)


def mica_wanted() -> bool:
    return (
        sys.getwindowsversion().build >= MICA_BUILD
        and _setting(PERSONAL, "EnableTransparency") != 0
        and not high_contrast()
    )


def animations() -> bool:
    """Windows' setting "Animation effects"."""
    on = wintypes.BOOL(True)
    ctypes.windll.user32.SystemParametersInfoW(ANIMATIONS, 0, ctypes.byref(on), 0)
    return bool(on.value)


def accents() -> list[str]:
    """Windows' accent colour in seven shades, lightest first; empty if unknown."""
    palette = _setting(ACCENT, "AccentPalette")
    if not isinstance(palette, bytes) or len(palette) < 28:
        return []
    return [f"#{palette[i : i + 3].hex()}" for i in range(0, 28, 4)]


def dress(window: int, dark: bool, mica: bool) -> bool:
    """True if Windows now draws Mica behind what the window leaves transparent."""
    dwm, handle = ctypes.windll.dwmapi, wintypes.HWND(window)

    def put(attribute: int, value: int) -> bool:
        number = ctypes.c_int(value)
        size = ctypes.sizeof(number)
        return dwm.DwmSetWindowAttribute(handle, attribute, ctypes.byref(number), size) == 0

    put(DARK_TITLE, int(dark))
    put(CORNERS, ROUND)
    margins = (ctypes.c_int * 4)(*([-1] * 4 if mica else [0] * 4))
    extended = dwm.DwmExtendFrameIntoClientArea(handle, ctypes.byref(margins)) == 0
    return put(BACKDROP, MICA if mica else NO_BACKDROP) and mica and extended
