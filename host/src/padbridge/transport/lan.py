"""The local-network listener: which addresses, and keeping it matched to them (§1.1)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import subprocess
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from padbridge import platform
from padbridge.pairing import default_state_dir
from padbridge.transport.identity import Identity, load_or_create
from padbridge.transport.server import HostServer

log = logging.getLogger("padbridge.lan")

SYS_NET = Path("/sys/class/net")


@dataclass(frozen=True, order=True)
class Address:
    interface: str
    index: int
    ip: str


def parse_addresses(
    output: str, only: str | None, is_physical: Callable[[str], bool]
) -> list[Address]:
    """IPv4 addresses from `ip -j -4 addr`. VPNs, containers, and bridges have no hardware
    behind them, so they are left out unless `only` names one."""
    found = []
    for link in json.loads(output or "[]"):
        name = link.get("ifname", "")
        if (name != only) if only else not is_physical(name):
            continue
        for info in link.get("addr_info", []):
            if info.get("family") == "inet" and info.get("scope") == "global":
                found.append(Address(name, int(link["ifindex"]), info["local"]))
    return sorted(found)


def lan_addresses(only: str | None = None) -> list[Address]:
    if platform.WINDOWS:
        from padbridge.windows import network

        return network.lan_addresses(only)
    proc = subprocess.run(
        ["ip", "-j", "-4", "addr", "show", "up"],
        capture_output=True, text=True, timeout=5, check=True,
    )  # fmt: skip
    return parse_addresses(proc.stdout, only, lambda name: (SYS_NET / name / "device").exists())


class WirelessSwitch:
    """Whether the user turned wireless on. A file, so the CLI, the window, and a running
    host agree without talking to each other. Off when missing or unreadable."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_state_dir() / "wireless.json"

    @property
    def on(self) -> bool:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return False
        return isinstance(data, dict) and data.get("on") is True

    def set(self, on: bool) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}")
        temporary.write_text(json.dumps({"on": on}))
        platform.replace(temporary, self.path)


class Announcer(Protocol):
    """How clients find the host (transport/discovery.py). Methods may block."""

    def announce(self, addresses: Sequence[Address], port: int, fingerprint: bytes) -> None: ...
    def healthy(self) -> bool: ...
    def withdraw(self) -> None: ...


class Asker(Protocol):
    """Asks one device to pair or connect (transport/discovery.py). Methods may block."""

    def ask(
        self,
        addresses: Sequence[Address],
        port: int,
        fingerprint: bytes,
        device_id: str,
        action: str,
    ) -> None: ...
    def withdraw(self) -> None: ...


class LanListener:
    """Starts, stops, and rebinds the TLS listener; `update` runs on every host poll."""

    def __init__(
        self,
        server: HostServer,
        port: int,
        interface: str | None = None,
        *,
        identity: Callable[[], Identity] = load_or_create,
        addresses: Callable[[str | None], list[Address]] = lan_addresses,
        announcer: Announcer | None = None,
    ) -> None:
        self._server = server
        self._port = port
        self._interface = interface
        self._load_identity = identity
        self._find_addresses = addresses
        self._announcer = announcer
        self.identity: Identity | None = None
        self.addresses: list[Address] = []  # bound now
        self.state = "off"
        self.detail = ""

    def _set(self, state: str, detail: str = "") -> None:
        if (state, detail) != (self.state, self.detail):
            fields: dict[str, Any] = {"state": state}
            if detail:
                fields["detail"] = detail
            log.log(
                logging.WARNING if state == "failed" else logging.INFO,
                "wireless",
                extra={"fields": fields},
            )
        self.state, self.detail = state, detail

    async def update(self, on: bool) -> None:
        if not on:
            await self.stop()
            self._set("off")
            return
        try:
            wanted = await asyncio.to_thread(self._find_addresses, self._interface)
            if not wanted:
                await self.stop()
                self._set("waiting", "not connected to a network")
                return
            if wanted != self.addresses:
                await self.stop()
                if self.identity is None:
                    self.identity = await asyncio.to_thread(self._load_identity)
                await self._server.start_lan(
                    self.identity.server_context(), [a.ip for a in wanted], self._port
                )
                self.addresses = wanted
            places = ", ".join(f"{a.ip}:{self._server.lan_port}" for a in self.addresses)
            self._set("ready", places + await self._announce())
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            await self.stop()
            self._set("failed", str(exc))

    async def _announce(self) -> str:
        """Keep the announcement up. A failure only costs discovery, so it is just reported."""
        announcer, port = self._announcer, self._server.lan_port
        if announcer is None or self.identity is None or port is None:
            return ""
        try:
            if not await asyncio.to_thread(announcer.healthy):
                await asyncio.to_thread(
                    announcer.announce, self.addresses, port, self.identity.fingerprint
                )
        except (OSError, ImportError) as exc:
            return f" (not announced: {exc})"
        return ""

    async def ask(self, asker: Asker, device_id: str, action: str) -> str:
        """Returns "" once the request is out, or why it is not."""
        port = self._server.lan_port
        if self.identity is None or port is None or not self.addresses:
            return self.detail or "wireless is off"
        try:
            await asyncio.to_thread(
                asker.ask, self.addresses, port, self.identity.fingerprint, device_id, action
            )
        except (OSError, ImportError) as exc:
            return f"the network search does not work: {exc}"
        return ""

    async def stop(self) -> None:
        if self.addresses:
            if self._announcer is not None:
                await asyncio.to_thread(self._announcer.withdraw)
            self.addresses = []
            await self._server.stop_lan()

    def describe(self) -> dict[str, Any]:
        return {"state": self.state, "detail": self.detail, "port": self._server.lan_port}
