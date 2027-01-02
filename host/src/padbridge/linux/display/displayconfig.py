"""Read GNOME's monitor list to confirm the virtual monitor really exists."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from padbridge.linux.display.mutter import _gio

DISPLAY_BUS = "org.gnome.Mutter.DisplayConfig"
DISPLAY_PATH = "/org/gnome/Mutter/DisplayConfig"
METHOD_TEMPORARY = 1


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


def logical_area(state: tuple, connector: str) -> tuple[float, float, float, float] | None:
    """A monitor's x, y, width, and height on the desktop."""
    _serial, monitors, logical, props = state
    modes = next((modes for spec, modes, _props in monitors if spec[0] == connector), [])
    mode = next((m for m in modes if m[6].get("is-current")), None)
    for x, y, scale, transform, _primary, specs, _props in logical:
        if mode is not None and any(spec[0] == connector for spec in specs):
            w, h = (mode[2], mode[1]) if transform % 2 else (mode[1], mode[2])
            by = scale if props.get("layout-mode", 1) == 1 else 1.0
            return x, y, w / by, h / by
    return None


def current_state(connection: Any = None) -> tuple:
    Gio, GLib = _gio()
    conn = connection or Gio.bus_get_sync(Gio.BusType.SESSION, None)
    result = conn.call_sync(
        DISPLAY_BUS, DISPLAY_PATH, DISPLAY_BUS, "GetCurrentState",
        GLib.Variant("()", ()), None, 0, 2000, None,
    )  # fmt: skip
    return result.unpack()


def virtual_monitors(connection: Any = None) -> list[MonitorInfo]:
    return parse_virtual_monitors(current_state(connection))


def apply_monitors(screen: Any, monitors: tuple, connection: Any = None) -> None:
    """Apply a layout.Placed arrangement temporarily (no dialog, monitors.xml untouched)."""
    Gio, GLib = _gio()
    conn = connection or Gio.bus_get_sync(Gio.BusType.SESSION, None)
    logical = []
    for m in monitors:
        props = {}
        if m.id in screen.color_modes:
            props["color-mode"] = GLib.Variant("u", screen.color_modes[m.id])
        spec = (screen.connectors[m.id], m.mode, props)
        logical.append((m.x, m.y, m.scale, m.transform, m.primary, [spec]))
    args = GLib.Variant(
        "(uua(iiduba(ssa{sv}))a{sv})", (screen.serial, METHOD_TEMPORARY, logical, {})
    )
    conn.call_sync(
        DISPLAY_BUS, DISPLAY_PATH, DISPLAY_BUS, "ApplyMonitorsConfig", args, None, 0, 3000, None
    )
