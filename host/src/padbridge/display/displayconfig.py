"""Read GNOME's monitor list to confirm the virtual monitor really exists."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from padbridge.display.mutter import _gio

DISPLAY_BUS = "org.gnome.Mutter.DisplayConfig"
DISPLAY_PATH = "/org/gnome/Mutter/DisplayConfig"


@dataclass(frozen=True)
class MonitorInfo:
    connector: str
    width: int
    height: int
    refresh: float


def parse_virtual_monitors(state: tuple) -> list[MonitorInfo]:
    """Extract Mutter virtual monitors (connector ``Meta-*``) and their current modes."""
    _serial, monitors, *_rest = state
    found = []
    for (connector, _vendor, _product, _serial2), modes, _props in monitors:
        if not connector.startswith("Meta-"):
            continue
        current = next((m for m in modes if m[6].get("is-current")), None)
        if current is not None:
            found.append(
                MonitorInfo(connector, int(current[1]), int(current[2]), float(current[3]))
            )
    return found


def virtual_monitors(connection: Any = None) -> list[MonitorInfo]:
    Gio, GLib = _gio()
    conn = connection or Gio.bus_get_sync(Gio.BusType.SESSION, None)
    result = conn.call_sync(
        DISPLAY_BUS, DISPLAY_PATH, DISPLAY_BUS, "GetCurrentState",
        GLib.Variant("()", ()), None, 0, 2000, None,
    )  # fmt: skip
    return parse_virtual_monitors(result.unpack())
