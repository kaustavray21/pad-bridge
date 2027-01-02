"""What the PC remembers about paired devices, for people: a name and when it was last here.

Kept apart from the pairing keys on purpose. This file changes with every session, so it must
never put a key at risk, and the window can read it without touching a secret.
"""

from __future__ import annotations

import json
import logging
import os
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from padbridge import platform
from padbridge.pairing import default_state_dir

log = logging.getLogger("padbridge.devices")

MAX_NAME = 64


def clean_name(name: Any) -> str:
    """Names come from the device, so keep them to one short line of printable text."""
    return "".join(c for c in str(name or "") if c.isprintable()).strip()[:MAX_NAME]


@dataclass(frozen=True)
class KnownDevice:
    key_id: str
    name: str = ""
    device_id: str | None = None  # the app's random ID, for finding it on the network
    last_seen: str | None = None  # ISO 8601, UTC

    def to_dict(self) -> dict[str, Any]:
        return {
            "key_id": self.key_id,
            "name": self.name,
            "device_id": self.device_id,
            "last_seen": self.last_seen,
        }


class KnownDevices:
    """A missing or damaged file only loses names; the devices stay paired."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_state_dir() / "devices.json"

    def _read(self) -> dict[str, dict[str, Any]]:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}
        devices = data.get("devices") if isinstance(data, dict) else None
        if not isinstance(devices, dict):
            return {}
        return {k: v for k, v in devices.items() if isinstance(v, dict)}

    def list(self, key_ids: Iterable[str]) -> list[KnownDevice]:
        """Every paired device, most recently seen first; those never seen come last."""
        stored = self._read()
        devices = []
        for key_id in key_ids:
            entry = stored.get(key_id, {})
            seen, device_id = entry.get("last_seen"), entry.get("device_id")
            devices.append(
                KnownDevice(
                    key_id,
                    clean_name(entry.get("name")),
                    device_id if isinstance(device_id, str) else None,
                    seen if isinstance(seen, str) else None,
                )
            )
        devices.sort(key=lambda d: d.key_id)
        return sorted(devices, key=lambda d: d.last_seen or "", reverse=True)

    def seen(
        self,
        key_id: str,
        name: str = "",
        device_id: str | None = None,
        *,
        paired: Iterable[str] = (),
    ) -> None:
        """Note that a device is here now. ``paired`` drops what is no longer paired."""
        stored, keep = self._read(), {*paired, key_id}
        entry = stored.get(key_id, {})
        entry["last_seen"] = datetime.now(UTC).isoformat(timespec="seconds")
        if name := clean_name(name):
            entry["name"] = name
        if device_id:
            entry["device_id"] = device_id
        stored[key_id] = entry
        self._write({k: v for k, v in stored.items() if k in keep})

    def _write(self, devices: dict[str, dict[str, Any]]) -> None:
        """Never raises: a full disk must not end a session."""
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as fh:
                json.dump({"version": 1, "devices": devices}, fh, indent=2)
            platform.replace(temporary, self.path)
        except OSError as exc:
            log.warning("could not remember the device", extra={"fields": {"detail": str(exc)}})
