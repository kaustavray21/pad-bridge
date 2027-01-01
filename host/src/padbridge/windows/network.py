"""Network addresses, and finding devices with DNS-SD, without Avahi."""

from __future__ import annotations

import ctypes
import queue
import secrets
import socket
import threading
from collections.abc import Callable, Sequence
from typing import Any

from padbridge.known_devices import clean_name
from padbridge.nearby import APP_TYPE, Nearby
from padbridge.protocol.handshake import DEVICE_ID
from padbridge.transport.discovery import (
    ASK_TYPE,
    SERVICE_TYPE,
    host_id,
    host_name,
    txt_records,
)
from padbridge.transport.lan import Address

ETHERNET, WIFI, UP = 6, 71, 1
# MIB_IF_ROW2: where the fields used here are, and its size.
ROW_SIZE, ROW_INDEX, ROW_TYPE, ROW_FLAGS, ROW_STATUS = 1352, 8, 1128, 1152, 1156


def _is_physical(index: int) -> bool:
    row = ctypes.create_string_buffer(ROW_SIZE)
    ctypes.c_uint32.from_buffer(row, ROW_INDEX).value = index
    if ctypes.WinDLL("iphlpapi").GetIfEntry2(row):
        return False
    kind = ctypes.c_uint32.from_buffer(row, ROW_TYPE).value
    status = ctypes.c_uint32.from_buffer(row, ROW_STATUS).value
    hardware = row.raw[ROW_FLAGS] & 1  # not Hyper-V, WSL, or a VPN
    return bool(hardware) and kind in (ETHERNET, WIFI) and status == UP


def lan_addresses(only: str | None = None) -> list[Address]:
    """IPv4 addresses of network cards, or of the one named ``only``."""
    import ifaddr

    found = []
    for adapter in ifaddr.get_adapters():
        index = adapter.index
        for ip in adapter.ips:
            if not ip.is_IPv4 or index is None or str(ip.ip).startswith(("127.", "169.254.")):
                continue
            wanted = ip.nice_name == only if only else _is_physical(index)
            if wanted:
                found.append(Address(ip.nice_name, index, str(ip.ip)))
    return sorted(found)


class _Service:
    """One announced service. Blocking, so use it from a thread. Raises OSError on failure."""

    def __init__(self) -> None:
        self._zeroconf: Any = None
        self._interfaces: list[str] = []

    def _publish(
        self, addresses: Sequence[Address], name: str, kind: str, port: int, txt: list[bytes]
    ) -> None:
        from zeroconf import Error, IPVersion, ServiceInfo, Zeroconf

        self.withdraw()
        kind = f"{kind}.local."
        self._interfaces = [a.ip for a in addresses]
        try:
            self._zeroconf = Zeroconf(interfaces=self._interfaces, ip_version=IPVersion.V4Only)
            records = dict(record.split(b"=", 1) for record in txt)
            info = ServiceInfo(
                kind, f"{name}.{kind}", port=port, properties=records,
                addresses=[socket.inet_aton(ip) for ip in self._interfaces],
                server=f"padbridge-{secrets.token_hex(4)}.local.",
            )  # fmt: skip
            self._zeroconf.register_service(info, allow_name_change=True)
        except Error as exc:
            self.withdraw()
            raise OSError(str(exc) or type(exc).__name__) from None

    def withdraw(self) -> None:
        active, self._zeroconf = self._zeroconf, None
        if active is not None:
            active.close()  # says goodbye for the service first


class Announcer(_Service):
    def __init__(self, name: str = "") -> None:
        super().__init__()
        self._name = name or host_name()

    def announce(self, addresses: Sequence[Address], port: int, fingerprint: bytes) -> None:
        self._publish(addresses, self._name, SERVICE_TYPE, port, txt_records(fingerprint))

    def healthy(self) -> bool:
        return self._zeroconf is not None


class Ask(_Service):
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


def find_adb_port(address: str, kind: str, seconds: float) -> int | None:
    """Where the device at ``address`` offers adb over Wi-Fi. Blocking."""
    from zeroconf import Error, IPVersion, ServiceBrowser, Zeroconf

    found: queue.SimpleQueue[int] = queue.SimpleQueue()

    def on_change(zeroconf: Any, service_type: str, name: str, state_change: Any) -> None:
        info = zeroconf.get_service_info(service_type, name, 1500)
        if info is not None and address in info.parsed_addresses(IPVersion.V4Only):
            found.put(info.port)

    try:
        zeroconf = Zeroconf(interfaces=[a.ip for a in lan_addresses()], ip_version=IPVersion.V4Only)
    except (OSError, Error):
        return None
    try:
        ServiceBrowser(zeroconf, f"{kind}.local.", handlers=[on_change])
        return found.get(timeout=seconds)
    except queue.Empty:
        return None
    finally:
        zeroconf.close()


class NearbyBrowser:
    """Lists announced apps while running. ``on_change`` runs on a thread of its own."""

    def __init__(self, on_change: Callable[[], None]) -> None:
        self._on_change = on_change
        self._zeroconf: Any = None
        self._browser: Any = None
        self._found: dict[str, Nearby] = {}
        self._lock = threading.Lock()
        self.error = ""

    @property
    def found(self) -> list[Nearby]:
        with self._lock:
            return list({n.device_id: n for n in self._found.values()}.values())

    def start(self) -> None:
        """Blocking for a moment."""
        from zeroconf import Error, IPVersion, ServiceBrowser, Zeroconf

        self.stop()
        self.error = ""
        addresses = [a.ip for a in lan_addresses()]
        if not addresses:
            self.error = "This PC is not connected to a network"
            return
        try:
            self._zeroconf = Zeroconf(interfaces=addresses, ip_version=IPVersion.V4Only)
            self._browser = ServiceBrowser(self._zeroconf, f"{APP_TYPE}.local.", listener=self)
        except (OSError, Error) as exc:
            self.error = str(exc) or type(exc).__name__
            self.stop()

    def stop(self) -> None:
        active, self._zeroconf, self._browser = self._zeroconf, None, None
        if active is not None:
            active.close()
        with self._lock:
            self._found.clear()

    # zeroconf's ServiceListener
    def add_service(self, zeroconf: Any, kind: str, name: str) -> None:
        info = zeroconf.get_service_info(kind, name, 2000)
        if info is None:
            return
        device_id = (info.properties.get(b"id") or b"").decode("utf-8", "replace")
        if not DEVICE_ID.fullmatch(device_id):
            return
        label = clean_name(name.removesuffix(f".{kind}")) or "Android device"
        with self._lock:
            self._found[name] = Nearby(device_id, label)
        self._on_change()

    update_service = add_service

    def remove_service(self, _zeroconf: Any, _kind: str, name: str) -> None:
        with self._lock:
            gone = self._found.pop(name, None)
        if gone is not None:
            self._on_change()
