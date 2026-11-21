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

    def _load(self) -> dict[str, str]:
        if not self.path.exists():
            return {}
        if self.path.stat().st_mode & 0o077:
            raise PermissionError(f"{self.path} must not be readable by other users (chmod 600)")
        data = json.loads(self.path.read_text())
        return {k: v for k, v in data.get("keys", {}).items() if isinstance(v, str)}

    def get(self, key_id: str) -> bytes | None:
        value = self._load().get(key_id)
        return base64.b64decode(value) if value else None

    def key_ids(self) -> list[str]:
        return sorted(self._load())

    def create(self) -> tuple[str, bytes]:
        return f"pad-{secrets.token_hex(4)}", secrets.token_bytes(KEY_SIZE)

    def save(self, key_id: str, key: bytes) -> None:
        keys = self._load()
        keys[key_id] = base64.b64encode(key).decode()
        self._write(keys)

    def remove(self, key_id: str) -> bool:
        keys = self._load()
        if key_id not in keys:
            return False
        del keys[key_id]
        self._write(keys)
        return True

    def _write(self, keys: dict[str, str]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump({"version": 1, "keys": keys}, fh, indent=2)
        os.replace(tmp, self.path)
