"""Announces the host on the local network with DNS-SD, through Avahi (PROTOCOL.md §1.1).

Only a convenience for finding the PC: a client trusts the pinned certificate, never this.
"""

from __future__ import annotations

import contextlib
import socket
from collections.abc import Sequence
from typing import Any

from padbridge import PROTOCOL_MAJOR, PROTOCOL_MINOR
from padbridge.transport.lan import Address

SERVICE_TYPE = "_padbridge._tcp"
BUS = "org.freedesktop.Avahi"
IPV4 = 0
FAILED = (3, 4)  # COLLISION, FAILURE


def host_name() -> str:
    return socket.gethostname().split(".")[0][:63] or "PC"


def host_id(fingerprint: bytes) -> str:
    """Names the host in announcements and challenges (§1.1); never proof of who it is."""
    return fingerprint.hex()[:16]


def txt_records(fingerprint: bytes) -> list[bytes]:
    return [
        f"v={PROTOCOL_MAJOR}.{PROTOCOL_MINOR}".encode(),
        f"id={host_id(fingerprint)}".encode(),
    ]


class AvahiAnnouncer:
    """Blocking D-Bus calls; the listener runs them in a thread. Raises OSError on failure."""

    def __init__(self) -> None:
        self._bus: Any = None
        self._group: str | None = None
        self._name = host_name()
        self._collisions = 0

    def _call(self, path: str, interface: str, method: str, args: Any = None) -> tuple[Any, ...]:
        from gi.repository import Gio, GLib

        try:
            if self._bus is None:
                self._bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            reply = self._bus.call_sync(
                BUS, path, f"{BUS}.{interface}", method, args, None,
                Gio.DBusCallFlags.NONE, 3000, None,
            )  # fmt: skip
        except GLib.Error as exc:
            raise OSError(exc.message) from None
        return reply.unpack()

    def announce(self, addresses: Sequence[Address], port: int, fingerprint: bytes) -> None:
        from gi.repository import GLib

        self.withdraw()
        self._group = self._call("/", "Server", "EntryGroupNew")[0]
        for index in sorted({a.index for a in addresses}):
            self._call(self._group, "EntryGroup", "AddService", GLib.Variant(
                "(iiussssqaay)",
                (index, IPV4, 0, self._name, SERVICE_TYPE, "", "", port, txt_records(fingerprint)),
            ))  # fmt: skip
        self._call(self._group, "EntryGroup", "Commit")

    def healthy(self) -> bool:
        """False once Avahi restarted or refused the name, so the caller announces again."""
        if self._group is None:
            return False
        try:
            state = self._call(self._group, "EntryGroup", "GetState")[0]
        except OSError:
            return False
        if state in FAILED:
            self._collisions += 1  # another PC has this name: "desk (2)"
            self._name = f"{host_name()[:58]} ({self._collisions + 1})"
            return False
        return True

    def withdraw(self) -> None:
        group, self._group = self._group, None
        if group is not None:
            with contextlib.suppress(OSError):  # Avahi is gone, and the announcement with it
                self._call(group, "EntryGroup", "Free")
