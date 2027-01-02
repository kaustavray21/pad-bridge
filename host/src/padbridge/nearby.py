"""Devices running PadBridge: the paired ones and those seen on the network (PROTOCOL.md §1.2)."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from padbridge.known_devices import clean_name
from padbridge.protocol.handshake import DEVICE_ID
from padbridge.transport.discovery import BUS, IPV4

APP_TYPE = "_padbridge-app._tcp"
ANY_INTERFACE = -1

CONNECTED, AVAILABLE, NEW, OFFLINE = "connected", "available", "new", "offline"


@dataclass(frozen=True)
class Nearby:
    """An announcement: anyone on the network can fake one, so it only fills the list."""

    device_id: str
    name: str


@dataclass(frozen=True)
class Listed:
    state: str
    name: str
    key_id: str | None = None
    device_id: str | None = None
    last_seen: str | None = None
    route: str = ""
    rtt_ms: float | None = None

    @property
    def can_ask(self) -> bool:
        """It can be asked to connect. No search needs to have seen it, only its ID is needed."""
        return self.state in (AVAILABLE, OFFLINE) and self.device_id is not None


def device_list(
    known: Iterable[dict[str, Any]], nearby: Iterable[Nearby], session: dict[str, Any] | None
) -> list[Listed]:
    """Connected, available, and offline paired devices, then new ones. ``known`` and
    ``session`` come from the host's status."""
    seen = {n.device_id: n for n in nearby}
    paired = []
    for device in known:
        key_id, device_id = device["key_id"], device.get("device_id")
        here = seen.pop(device_id, None) if device_id else None
        name = device.get("name") or (here.name if here else "") or "Paired device"
        common = {"key_id": key_id, "device_id": device_id, "last_seen": device.get("last_seen")}
        if session is not None and session.get("key_id") == key_id:
            route, rtt = session.get("route", "usb"), session.get("rtt_ms")
            paired.append(Listed(CONNECTED, name, route=route, rtt_ms=rtt, **common))
        else:
            paired.append(Listed(AVAILABLE if here else OFFLINE, name, **common))
    order = [CONNECTED, AVAILABLE, OFFLINE]
    paired.sort(key=lambda d: order.index(d.state))
    new = [Listed(NEW, n.name, device_id=n.device_id) for n in seen.values()]
    return paired + sorted(new, key=lambda d: (d.name.casefold(), d.device_id or ""))


def parse_txt(records: Iterable[Iterable[int]]) -> dict[str, str]:
    pairs = (bytes(r).decode("utf-8", "replace").partition("=") for r in records)
    return {key: value for key, _, value in pairs}


class NearbyBrowser:
    """Lists announced apps while running. For a GLib main loop; ``on_change`` runs there.
    ``error`` says why nothing can be found, or is empty."""

    KIND = APP_TYPE

    def __init__(self, on_change: Callable[[], None]) -> None:
        self._on_change = on_change
        self._bus: Any = None
        self._subscriptions: list[int] = []
        self._browser: str | None = None
        self._owner: str | None = None  # Avahi's unique name on the bus
        self._resolvers: dict[tuple[int, str], str] = {}
        self._found: dict[tuple[int, str], Any] = {}
        self.error = ""

    @property
    def found(self) -> list[Nearby]:
        return list({n.device_id: n for n in self._found.values()}.values())

    def start(self) -> None:
        from gi.repository import Gio, GLib

        self.stop()
        self.error = ""
        try:
            self._bus = Gio.bus_get_sync(Gio.BusType.SYSTEM, None)
            # Prepare, subscribe, then Start: nothing found in between is missed.
            self._browser = self._prepare(
                "ServiceBrowser", GLib.Variant("(iissu)", (ANY_INTERFACE, IPV4, self.KIND, "", 0))
            )
            # GLib drops signals from a well-known name until it has looked up who owns it, and
            # Avahi answers from its cache before that. So subscribe to the owner itself.
            self._owner = self._bus.call_sync(
                "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus",
                "GetNameOwner", GLib.Variant("(s)", (BUS,)), None,
                Gio.DBusCallFlags.NONE, 2000, None,
            ).unpack()[0]  # fmt: skip
            # For every resolver, before any exists: a cached answer comes at once, and
            # subscribing to each resolver after making it was too late.
            self._subscribe("ServiceResolver", None, self._on_resolver)
            self._subscribe("ServiceBrowser", self._browser, self._on_browser)
            self._call(self._browser, "ServiceBrowser", "Start")
        except GLib.Error as exc:
            self.error = exc.message
            self.stop()

    def stop(self) -> None:
        for subscription in self._subscriptions:
            self._bus.signal_unsubscribe(subscription)
        self._subscriptions = []
        for path in self._resolvers.values():
            self._free("ServiceResolver", path)
        if self._browser is not None:
            self._free("ServiceBrowser", self._browser)
        self._browser, self._resolvers, self._found = None, {}, {}

    def _call(self, path: str, interface: str, method: str, args: Any = None) -> Any:
        from gi.repository import Gio

        return self._bus.call_sync(
            BUS, path, f"{BUS}.{interface}", method, args, None, Gio.DBusCallFlags.NONE, 2000, None
        ).unpack()

    def _prepare(self, kind: str, args: Any) -> str:
        return self._call("/", "Server2", f"{kind}Prepare", args)[0]

    def _free(self, kind: str, path: str) -> None:
        from gi.repository import Gio

        self._bus.call(
            BUS, path, f"{BUS}.{kind}", "Free", None, None, Gio.DBusCallFlags.NONE, 2000, None, None
        )

    def _subscribe(self, kind: str, path: str | None, handler: Callable[..., None]) -> None:
        from gi.repository import Gio

        self._subscriptions.append(
            self._bus.signal_subscribe(
                self._owner, f"{BUS}.{kind}", None, path, None, Gio.DBusSignalFlags.NONE,
                lambda _bus, _sender, _path, _iface, name, args: handler(name, args.unpack()),
            )
        )  # fmt: skip

    def _on_browser(self, signal: str, args: tuple[Any, ...]) -> None:
        from gi.repository import GLib

        if signal == "ItemNew":
            interface, protocol, name, kind, domain, _flags = args
            if (interface, name) in self._resolvers:
                return
            query = (interface, protocol, name, kind, domain, IPV4, 0)
            try:
                path = self._prepare("ServiceResolver", GLib.Variant("(iisssiu)", query))
                self._resolvers[interface, name] = path
                self._call(path, "ServiceResolver", "Start")
            except GLib.Error:
                return  # it left again
        elif signal == "ItemRemove":
            key = (args[0], args[2])
            path = self._resolvers.pop(key, None)
            if path is not None:
                self._free("ServiceResolver", path)
            if self._found.pop(key, None) is not None:
                self._on_change()
        elif signal == "Failure":
            self.error = str(args[0])
            self._on_change()

    def _on_resolver(self, signal: str, args: tuple[Any, ...]) -> None:
        if signal != "Found" or (args[0], args[2]) not in self._resolvers:
            return
        entry = self._read(args[2], args[7], args[8], parse_txt(args[9]))
        if entry is not None:
            self._found[args[0], args[2]] = entry
            self._on_change()

    def _read(self, name: str, address: str, port: int, txt: dict[str, str]) -> Any:
        """What to list for an announcement, or None to skip it."""
        if not DEVICE_ID.fullmatch(txt.get("id", "")):
            return None
        return Nearby(txt["id"], clean_name(name) or "Android device")
