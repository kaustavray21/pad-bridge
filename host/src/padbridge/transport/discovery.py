"""Announces the host on the local network with DNS-SD, through Avahi (PROTOCOL.md §1.1).

Only a convenience for finding the PC: a client trusts the pinned certificate, never this.
"""

from __future__ import annotations

import contextlib
import secrets
import socket
from collections.abc import Sequence
from typing import Any

from padbridge import PROTOCOL_MAJOR, PROTOCOL_MINOR
from padbridge.transport.lan import Address

SERVICE_TYPE = "_padbridge._tcp"
ASK_TYPE = "_padbridge-ask._tcp"
BUS = "org.freedesktop.Avahi"
IPV4 = 0
FAILED = (3, 4)  # COLLISION, FAILURE


def host_name(chosen: str = "") -> str:
    """The name ``chosen`` in the settings, else the hostname."""
    return chosen.strip() or socket.gethostname().split(".")[0][:63] or "PC"


def host_id(fingerprint: bytes) -> str:
    """Names the host in announcements and challenges (§1.1); never proof of who it is."""
    return fingerprint.hex()[:16]


def txt_records(fingerprint: bytes) -> list[bytes]:
    return [
        f"v={PROTOCOL_MAJOR}.{PROTOCOL_MINOR}".encode(),
        f"id={host_id(fingerprint)}".encode(),
    ]


class AvahiGroup:
    """One set of announcements. Blocking D-Bus calls, so use it from a thread. Raises
    OSError on failure."""

    def __init__(self) -> None:
        self._bus: Any = None
        self._group: str | None = None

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

    def _publish(
        self, addresses: Sequence[Address], name: str, kind: str, port: int, txt: list[bytes]
    ) -> None:
        from gi.repository import GLib

        self.withdraw()
        self._group = self._call("/", "Server", "EntryGroupNew")[0]
        for index in sorted({a.index for a in addresses}):
            self._call(self._group, "EntryGroup", "AddService", GLib.Variant(
                "(iiussssqaay)", (index, IPV4, 0, name, kind, "", "", port, txt),
            ))  # fmt: skip
        self._call(self._group, "EntryGroup", "Commit")

    def withdraw(self) -> None:
        group, self._group = self._group, None
        if group is not None:
            with contextlib.suppress(OSError):  # Avahi is gone, and the announcement with it
                self._call(group, "EntryGroup", "Free")


class AvahiAnnouncer(AvahiGroup):
    """The host itself, while it listens on the local network."""

    def __init__(self, name: str = "") -> None:
        super().__init__()
        self._wanted = self._name = name or host_name()
        self._collisions = 0

    def announce(self, addresses: Sequence[Address], port: int, fingerprint: bytes) -> None:
        self._publish(addresses, self._name, SERVICE_TYPE, port, txt_records(fingerprint))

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
            short = self._wanted.encode()[:57].decode(errors="ignore")  # at most 63 bytes
            self._name = f"{short} ({self._collisions + 1})"
            return False
        return True


class AvahiAsk(AvahiGroup):
    """Asks one device to pair or connect (§1.2). A service of its own with a new name each
    time, because Android reports new services reliably but not changes to known ones."""

    def __init__(self, name: str = "") -> None:
        super().__init__()
        self._host_name = name or host_name()

    def ask(
        self,
        addresses: Sequence[Address],
        port: int,
        fingerprint: bytes,
        device_id: str,
        action: str,
    ) -> None:
        txt = [
            f"id={host_id(fingerprint)}".encode(),
            f"name={self._host_name}".encode(),
            f"for={device_id}".encode(),
            f"do={action}".encode(),
        ]
        self._publish(addresses, f"ask-{secrets.token_hex(6)}", ASK_TYPE, port, txt)
