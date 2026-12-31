"""Pairing key storage (PROTOCOL.md §5.1). Keys live in a 0600 file, never in config."""

from __future__ import annotations

import base64
import json
import os
import secrets
from pathlib import Path

KEY_SIZE = 32


def default_state_dir() -> Path:
    base = os.environ.get("XDG_STATE_HOME") or str(Path.home() / ".local" / "state")
    return Path(base) / "padbridge"


class KeyStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or default_state_dir() / "pairing-keys.json"

    def _read(self) -> tuple[dict[str, str], dict[str, str]]:
        """Returns (key_id -> base64 key, device serial -> key_id)."""
        if not self.path.exists():
            return {}, {}
        if self.path.stat().st_mode & 0o077:
            raise PermissionError(f"{self.path} must not be readable by other users (chmod 600)")
        data = json.loads(self.path.read_text())
        keys = {k: v for k, v in data.get("keys", {}).items() if isinstance(v, str)}
        devices = {d: k for d, k in data.get("devices", {}).items() if k in keys}
        return keys, devices

    def _load(self) -> dict[str, str]:
        return self._read()[0]

    def get(self, key_id: str) -> bytes | None:
        value = self._load().get(key_id)
        return base64.b64decode(value) if value else None

    def key_ids(self) -> list[str]:
        return sorted(self._load())

    def create(self) -> tuple[str, bytes]:
        return f"pad-{secrets.token_hex(4)}", secrets.token_bytes(KEY_SIZE)

    def save(self, key_id: str, key: bytes, device: str | None = None) -> None:
        """Store a key. With `device`, any earlier key for that tablet is revoked."""
        keys, devices = self._read()
        if device is not None:
            old = devices.get(device)
            if old is not None and old != key_id:
                keys.pop(old, None)
            devices[device] = key_id
        keys[key_id] = base64.b64encode(key).decode()
        self._write(keys, devices)

    def revoke(self, key_id: str) -> None:
        keys, devices = self._read()
        if keys.pop(key_id, None) is not None:
            self._write(keys, {d: k for d, k in devices.items() if k != key_id})

    def remove(self, key_id: str) -> bool:
        keys, devices = self._read()
        if key_id not in keys:
            return False
        del keys[key_id]
        self._write(keys, {d: k for d, k in devices.items() if k != key_id})
        return True

    def _write(self, keys: dict[str, str], devices: dict[str, str] | None = None) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump({"version": 1, "keys": keys, "devices": devices or {}}, fh, indent=2)
        os.replace(tmp, self.path)
