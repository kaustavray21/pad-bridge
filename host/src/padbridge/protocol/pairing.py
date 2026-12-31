"""Pairing with a matching code over TLS (PROTOCOL.md §5.5).

Both sides derive a 6-digit code from the host certificate and one random value each. The
client commits to its value before it sees the host's, so a device in the middle cannot
search for values that make its two codes match: it gets one guess in a million per attempt.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
from dataclasses import dataclass
from typing import Any

from padbridge import PROTOCOL_MAJOR, PROTOCOL_MINOR
from padbridge.protocol.errors import ProtocolError
from padbridge.protocol.handshake import (
    _require,
    b64,
    client_device,
    device_id,
    device_name,
    new_nonce,
    unb64_nonce,
)

LABEL_COMMIT = b"padbridge/1 pair-commit"
LABEL_CODE = b"padbridge/1 pair-code"
KEY_SIZE = 32

Message = dict[str, Any]


def commitment(fingerprint: bytes, client_nonce: bytes) -> bytes:
    return hashlib.sha256(LABEL_COMMIT + fingerprint + client_nonce).digest()


def pairing_code(fingerprint: bytes, host_nonce: bytes, client_nonce: bytes) -> str:
    digest = hashlib.sha256(LABEL_CODE + fingerprint + host_nonce + client_nonce).digest()
    return f"{int.from_bytes(digest[:8], 'big') % 1_000_000:06d}"


@dataclass(frozen=True)
class PairedKey:
    key_id: str
    key: bytes


class HostPairing:
    """One attempt, host side. Raises ProtocolError when the client breaks the order."""

    def __init__(self, fingerprint: bytes, host_name: str, nonce: bytes | None = None) -> None:
        self._fingerprint = fingerprint
        self._host_name = host_name
        self._nonce = nonce or new_nonce()
        self._commitment: bytes | None = None
        self.name = ""
        self.device_id: str | None = None
        self.replaces: str | None = None

    def receive_request(self, message: Message) -> Message:
        _require(message, "pair_request")
        protocol = message.get("protocol")
        if not isinstance(protocol, dict) or protocol.get("major") != PROTOCOL_MAJOR:
            raise ProtocolError("version_unsupported", "host supports 1")
        self._commitment = unb64_nonce(message.get("commitment"), "commitment")
        device = message.get("device")
        self.name = device_name(device)  # shown to the user next to the code
        self.device_id = device_id(device)
        replaces = message.get("replaces")
        self.replaces = replaces[:64] if isinstance(replaces, str) else None
        return {"type": "pair_nonce", "host_name": self._host_name, "host_nonce": b64(self._nonce)}

    def receive_reveal(self, message: Message) -> str:
        """Check the commitment and return the code to show."""
        _require(message, "pair_reveal")
        if self._commitment is None:
            raise ProtocolError("not_ready", "pair_reveal before pair_request")
        client_nonce = unb64_nonce(message.get("client_nonce"), "client_nonce")
        if not hmac.compare_digest(commitment(self._fingerprint, client_nonce), self._commitment):
            raise ProtocolError("pairing_failed", "commitment does not match")
        return pairing_code(self._fingerprint, self._nonce, client_nonce)

    @staticmethod
    def result(paired: PairedKey) -> Message:
        return {"type": "pair_result", "key_id": paired.key_id, "key": b64(paired.key)}


class ClientPairing:
    """The Android app's side; used by tests and diagnostic tools."""

    def __init__(
        self,
        fingerprint: bytes,
        *,
        model: str,
        android_sdk: int,
        replaces: str | None = None,
        nonce: bytes | None = None,
        device_id: str | None = None,
        name: str = "",
    ) -> None:
        self._fingerprint = fingerprint
        self._device = client_device(model, android_sdk, device_id, name)
        self._replaces = replaces
        self._nonce = nonce or new_nonce()
        self.host_name = ""
        self.code: str | None = None

    def request(self) -> Message:
        message: Message = {
            "type": "pair_request",
            "protocol": {"major": PROTOCOL_MAJOR, "minor": PROTOCOL_MINOR},
            "device": self._device,
            "commitment": b64(commitment(self._fingerprint, self._nonce)),
        }
        if self._replaces:
            message["replaces"] = self._replaces
        return message

    def receive_nonce(self, message: Message) -> Message:
        _require(message, "pair_nonce")
        host_nonce = unb64_nonce(message.get("host_nonce"), "host_nonce")
        self.host_name = str(message.get("host_name", ""))[:64]
        self.code = pairing_code(self._fingerprint, host_nonce, self._nonce)
        return {"type": "pair_reveal", "client_nonce": b64(self._nonce)}

    @staticmethod
    def confirm(accepted: bool) -> Message:
        return {"type": "pair_confirm", "accepted": accepted}

    @staticmethod
    def receive_result(message: Message) -> PairedKey:
        _require(message, "pair_result")
        key_id, raw = message.get("key_id"), message.get("key")
        try:
            key = base64.b64decode(raw, validate=True) if isinstance(raw, str) else b""
        except binascii.Error:
            key = b""
        if not isinstance(key_id, str) or not key_id or len(key) != KEY_SIZE:
            raise ProtocolError("invalid_message", "pair_result needs key_id and a 32-byte key")
        return PairedKey(key_id, key)
