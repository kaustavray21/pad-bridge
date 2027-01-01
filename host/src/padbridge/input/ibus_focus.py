"""Which text box has the cursor, on GNOME.

Every text box tells GNOME Shell where its cursor is, and GNOME Shell passes that to IBus, the
input method service, on IBus's own D-Bus. PadBridge listens there to those three calls only
(focus in, focus out, cursor place), so it never receives what is typed.
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from padbridge.input.text_focus import Rect

log = logging.getLogger("padbridge.input")

INTERFACE = "org.freedesktop.IBus.InputContext"
MEMBERS = ("FocusIn", "FocusOut", "SetCursorLocation")
SETTLE_SECONDS = 0.04  # the place of the old box comes first
NEAR = 30.0  # a tap in the box that already has the cursor may move nothing


def address(folder: Path | None = None, environment: Any = os.environ) -> str | None:
    """Where IBus listens. Its files are named after the display; a service may not know that."""
    if found := environment.get("IBUS_ADDRESS"):
        return str(found)
    config = Path(environment.get("XDG_CONFIG_HOME") or Path.home() / ".config")
    folder = folder or config / "ibus" / "bus"
    display = environment.get("WAYLAND_DISPLAY")
    best: tuple[bool, float] | None = None
    result = None
    for file in folder.glob("*") if folder.is_dir() else ():
        try:
            lines = [ln.partition("=")[::2] for ln in file.read_text().splitlines()]
            values = dict(lines)
            os.kill(int(values["IBUS_DAEMON_PID"]), 0)
            rank = (bool(display) and file.name.endswith(f"-{display}"), file.stat().st_mtime)
        except (OSError, KeyError, ValueError):
            continue  # left over from an earlier login
        if best is None or rank > best:
            best, result = rank, values.get("IBUS_ADDRESS")
    return result


class CursorState:
    """What the calls say. Written by D-Bus's thread, read by others."""

    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._context: str | None = None
        self._rect: Rect | None = None
        self._changed = 0.0
        self.events = 0

    def call(self, context: str, member: str, args: tuple = ()) -> None:
        if member == "FocusOut":
            if context == self._context:
                self._context = None
        elif member == "FocusIn":
            # GNOME repeats the place of the box before; the new one's follows.
            self._context, self._rect = context, None
        else:
            rect = Rect(*args)
            # The place is reset just before the focus goes; nobody types at a box of no size.
            self._context, self._rect = (context, rect) if rect.h > 0 else (None, None)
        self.events += 1
        self._changed = self._clock()

    def reset(self) -> None:
        self._context = self._rect = None

    def current(self) -> Rect | None:
        return self._rect if self._context is not None else None

    def find(self, y: float, mark: int) -> Rect | None:
        rect = self.current()
        if rect is None or self._clock() - self._changed < SETTLE_SECONDS:
            return None
        near = rect.y - NEAR <= y <= rect.y + rect.h + NEAR
        return rect if near or self.events > mark else None


class IBusTextFinder:
    def __init__(self) -> None:
        self._state = CursorState()
        self._bus: Any = None
        self._filter = 0
        self._complained = False

    def open(self) -> None:
        if self._bus is not None and not self._bus.is_closed():
            return
        self._state.reset()
        try:
            self._bus = self._connect()
        except Exception as exc:  # no IBus: no keyboard on the tablet, all else works
            self._bus = None
            if not self._complained:
                self._complained = True
                log.warning("text boxes unknown", extra={"fields": {"detail": str(exc)}})

    def _connect(self) -> Any:
        from gi.repository import Gio, GLib

        where = address()
        if where is None:
            raise RuntimeError("IBus is not running")
        flags = Gio.DBusConnectionFlags
        bus = Gio.DBusConnection.new_for_address_sync(
            where, flags.AUTHENTICATION_CLIENT | flags.MESSAGE_BUS_CONNECTION, None, None
        )
        self._filter = bus.add_filter(self._on_message)
        for member in MEMBERS:
            rule = f"type='method_call',interface='{INTERFACE}',member='{member}'"
            bus.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                "AddMatch", GLib.Variant("(s)", (rule,)), None, 0, 2000, None,
            )  # fmt: skip
        return bus

    def _on_message(self, _bus: Any, message: Any, incoming: bool) -> Any:
        if not incoming or message.get_interface() != INTERFACE:
            return message
        member, body = message.get_member(), message.get_body()
        if member in MEMBERS:
            self._state.call(message.get_path(), member, body.unpack() if body else ())
        return None  # meant for IBus: GDBus must not answer it with an error

    def mark(self) -> int:
        return self._state.events

    def find(self, x: float, y: float, mark: int) -> Rect | None:
        self.open()
        return self._state.find(y, mark)

    def current(self) -> Rect | None:
        return self._state.current()

    def close(self) -> None:
        bus, self._bus = self._bus, None
        if bus is not None:
            bus.remove_filter(self._filter)
            bus.close_sync(None)
