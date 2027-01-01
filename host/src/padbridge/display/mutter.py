"""Mutter ScreenCast virtual-monitor lifecycle.

``RecordVirtual`` + ``Start`` arms a virtual output, and Mutter announces its
PipeWire node with the stream's ``PipeWireStreamAdded`` signal. The monitor
itself only appears once a PipeWire consumer negotiates a format; the consumer's
width/height caps decide the monitor size (see ``consumer.py``).
"""

from __future__ import annotations

import contextlib
import time
from dataclasses import dataclass
from typing import Any

BUS_NAME = "org.gnome.Mutter.ScreenCast"
SCREENCAST_PATH = "/org/gnome/Mutter/ScreenCast"
SCREENCAST_IFACE = "org.gnome.Mutter.ScreenCast"
SESSION_IFACE = "org.gnome.Mutter.ScreenCast.Session"
STREAM_IFACE = "org.gnome.Mutter.ScreenCast.Stream"
RD_BUS_NAME = "org.gnome.Mutter.RemoteDesktop"
RD_PATH = "/org/gnome/Mutter/RemoteDesktop"
RD_IFACE = "org.gnome.Mutter.RemoteDesktop"
RD_SESSION_IFACE = "org.gnome.Mutter.RemoteDesktop.Session"
DEVICE_TOUCHSCREEN = 4
DBUS_TIMEOUT_MS = 2000
CURSOR_MODE_EMBEDDED = 1


class MutterUnavailable(RuntimeError):
    """Raised when the GNOME ScreenCast API cannot create a virtual monitor."""


@dataclass(frozen=True)
class VirtualMonitor:
    """Identifies one Mutter ScreenCast virtual stream and its PipeWire node."""

    session_path: str
    stream_path: str
    node_id: int
    remote_desktop_path: str | None = None


def _gio() -> tuple[Any, Any]:
    """Import PyGObject lazily so non-GNOME commands remain usable."""
    try:
        import gi

        gi.require_version("Gio", "2.0")
        gi.require_version("GLib", "2.0")
        from gi.repository import Gio, GLib
    except (ImportError, ValueError) as exc:
        raise MutterUnavailable("PyGObject Gio/GLib is not installed") from exc
    return Gio, GLib


class MutterVirtualMonitor:
    """Create and tear down one Mutter ``RecordVirtual`` stream.

    Not thread-safe: call ``start`` and ``close`` from the same worker thread.
    """

    def __init__(
        self,
        *,
        connection: Any = None,
        node_timeout: float = 3.0,
        gio: tuple[Any, Any] | None = None,
        remote_desktop: bool = False,
        cursor_mode: int = CURSOR_MODE_EMBEDDED,
    ) -> None:
        """With ``remote_desktop`` the ScreenCast session is linked to a RemoteDesktop
        session, so input can be injected into the virtual stream (P1.9)."""
        self._connection = connection
        self._remote_desktop = remote_desktop
        self._cursor_mode = cursor_mode
        self._rd_path: str | None = None
        self._node_timeout = node_timeout
        self._gio = gio
        self._session_path: str | None = None
        self._stream_path: str | None = None
        self._subscription: int | None = None
        self.monitor: VirtualMonitor | None = None

    @property
    def started(self) -> bool:
        return self.monitor is not None

    def start(self) -> VirtualMonitor:
        """Create a session, arm its virtual stream, and wait for the PipeWire node id."""
        if self.monitor is not None:
            return self.monitor
        Gio, GLib = self._gio or _gio()
        try:
            if self._connection is None:
                self._connection = Gio.bus_get_sync(Gio.BusType.SESSION, None)
            conn = self._connection
            sc_options: dict[str, Any] = {}
            if self._remote_desktop:
                self._rd_path = self._call(
                    GLib, RD_PATH, RD_IFACE, "CreateSession", None, bus=RD_BUS_NAME
                )[0]
                session_id = self._call(
                    GLib, self._rd_path, "org.freedesktop.DBus.Properties", "Get",
                    GLib.Variant("(ss)", (RD_SESSION_IFACE, "SessionId")), bus=RD_BUS_NAME,
                )[0]  # fmt: skip
                sc_options["remote-desktop-session-id"] = GLib.Variant("s", str(session_id))
            self._session_path = self._call(
                GLib, SCREENCAST_PATH, SCREENCAST_IFACE, "CreateSession",
                GLib.Variant("(a{sv})", (sc_options,)),
            )[0]  # fmt: skip
            options = {
                "cursor-mode": GLib.Variant("u", self._cursor_mode),
                "is-platform": GLib.Variant("b", True),
            }
            self._stream_path = self._call(
                GLib, self._session_path, SESSION_IFACE, "RecordVirtual",
                GLib.Variant("(a{sv})", (options,)),
            )[0]  # fmt: skip
            nodes: list[int] = []
            # Subscribe before Start: Mutter emits the signal during or right after it.
            self._subscription = conn.signal_subscribe(
                BUS_NAME, STREAM_IFACE, "PipeWireStreamAdded", self._stream_path, None, 0,
                lambda *args: nodes.append(int(args[5].unpack()[0])),
            )  # fmt: skip
            if self._rd_path is not None:
                # A linked ScreenCast session is started through its RemoteDesktop session.
                self._call(GLib, self._rd_path, RD_SESSION_IFACE, "Start", None, bus=RD_BUS_NAME)
            else:
                self._call(GLib, self._session_path, SESSION_IFACE, "Start", None)
            context = GLib.MainContext.default()
            deadline = time.monotonic() + self._node_timeout
            while not nodes and time.monotonic() < deadline:
                if not context.iteration(False):
                    time.sleep(0.01)
            if not nodes:
                raise MutterUnavailable("Mutter did not announce a PipeWire node for the stream")
        except Exception as exc:
            self.close()
            if isinstance(exc, MutterUnavailable):
                raise
            raise MutterUnavailable(f"Mutter virtual monitor setup failed: {exc}") from exc
        self.monitor = VirtualMonitor(
            self._session_path, self._stream_path, nodes[0], self._rd_path
        )
        return self.monitor

    def close(self) -> None:
        """Stop whatever was created, tolerating already-closed D-Bus objects."""
        conn = self._connection
        session_path, stream_path = self._session_path, self._stream_path
        subscription, rd_path = self._subscription, self._rd_path
        self.monitor = None
        self._session_path = self._stream_path = self._subscription = self._rd_path = None
        if conn is None:
            return
        if subscription is not None:
            with contextlib.suppress(Exception):
                conn.signal_unsubscribe(subscription)
        _, GLib = self._gio or _gio()
        if rd_path is not None:
            # Stopping the RemoteDesktop session also stops the linked ScreenCast session.
            with contextlib.suppress(Exception):
                self._call(GLib, rd_path, RD_SESSION_IFACE, "Stop", None, bus=RD_BUS_NAME)
        if session_path is None:
            return
        targets = [(stream_path, STREAM_IFACE)] if stream_path else []
        targets.append((session_path, SESSION_IFACE))
        for path, interface in targets:
            with contextlib.suppress(Exception):
                self._call(GLib, path, interface, "Stop", GLib.Variant("()", ()))

    # Input injection (RemoteDesktop). Coordinates are virtual-monitor logical pixels.
    def _rd_input(self, method: str, signature: str, args: tuple) -> None:
        monitor = self.monitor
        if monitor is None or monitor.remote_desktop_path is None:
            raise MutterUnavailable("no RemoteDesktop session for input")
        _, GLib = self._gio or _gio()
        self._call(GLib, monitor.remote_desktop_path, RD_SESSION_IFACE, method,
                   GLib.Variant(signature, args), bus=RD_BUS_NAME)  # fmt: skip

    def touch_down(self, slot: int, x: float, y: float) -> None:
        assert self.monitor is not None
        self._rd_input("NotifyTouchDown", "(sudd)", (self.monitor.stream_path, slot, x, y))

    def touch_motion(self, slot: int, x: float, y: float) -> None:
        assert self.monitor is not None
        self._rd_input("NotifyTouchMotion", "(sudd)", (self.monitor.stream_path, slot, x, y))

    def touch_up(self, slot: int) -> None:
        self._rd_input("NotifyTouchUp", "(u)", (slot,))

    def type_key(self, keysym: int, pressed: bool) -> None:
        """Mutter ignores characters that the PC's keyboard layout does not have."""
        self._rd_input("NotifyKeyboardKeysym", "(ub)", (keysym, pressed))

    def _call(
        self, GLib: Any, path: str, interface: str, method: str, params: Any,
        *, bus: str = BUS_NAME,
    ) -> tuple:  # fmt: skip
        result = self._connection.call_sync(
            bus, path, interface, method, params, None, 0, DBUS_TIMEOUT_MS, None
        )
        unpacked = result.unpack()
        return unpacked if isinstance(unpacked, tuple) else (unpacked,)
