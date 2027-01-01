"""challenge -> hello -> welcome handshake with HMAC proofs (PROTOCOL.md §4, §5.1).

The host side is used by the server; the client side mirrors the Android app and
is used by tests and diagnostic tools.
"""

from __future__ import annotations

import base64
import binascii
import hashlib
import hmac
import re
import secrets
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from typing import Any

from padbridge import PROTOCOL_MAJOR, PROTOCOL_MINOR
from padbridge.protocol.errors import FATAL_CODES, NON_FATAL_CODES, ProtocolError

NONCE_SIZE = 32
LABEL_HELLO = b"padbridge/1 hello"
LABEL_WELCOME = b"padbridge/1 welcome"
HOST_CAPABILITIES = frozenset(
    {
        "video.h264", "input.touch", "input.pointer", "input.keyboard", "input.text",
        "audio.output", "control.volume", "video.mirror", "audio.outputs", "control.open_url",
        "display.second_screen", "audio.tablet_capture", "input.text_focus", "video.camera",
    }
)  # fmt: skip

DEVICE_ID = re.compile(r"[0-9a-f]{16}")

Message = dict[str, Any]
_ALL_CODES = FATAL_CODES | NON_FATAL_CODES


def new_nonce() -> bytes:
    return secrets.token_bytes(NONCE_SIZE)


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def unb64_nonce(value: Any, field: str) -> bytes:
    try:
        raw = base64.b64decode(value, validate=True) if isinstance(value, str) else b""
    except binascii.Error:
        raw = b""
    if len(raw) != NONCE_SIZE:
        raise ProtocolError("invalid_message", f"{field} must be base64 of {NONCE_SIZE} bytes")
    return raw


def compute_proof(key: bytes, label: bytes, host_nonce: bytes, client_nonce: bytes) -> str:
    return b64(hmac.new(key, label + host_nonce + client_nonce, hashlib.sha256).digest())


def _verify(expected: str, given: Any) -> bool:
    return isinstance(given, str) and hmac.compare_digest(expected.encode(), given.encode())


def client_device(model: str, android_sdk: int, device_id: str | None, name: str) -> Message:
    device: Message = {"model": model, "android_sdk": android_sdk}
    if device_id:
        device["id"] = device_id
    if name:
        device["name"] = name
    return device


def device_name(device: Any) -> str:
    """What to call the client: the name its user gave it (1.8), else its model."""
    if not isinstance(device, dict):
        return ""
    for text in (device.get("name"), device.get("model")):
        clean = "".join(c for c in str(text or "") if c.isprintable()).strip()[:64]
        if clean:
            return clean
    return ""


def device_id(device: Any) -> str | None:
    """The app's random ID (1.8), a hint for finding it on the network; None if absent."""
    value = device.get("id") if isinstance(device, dict) else None
    return value if isinstance(value, str) and DEVICE_ID.fullmatch(value) else None


def _require(message: Message, msg_type: str) -> None:
    if message.get("type") == "error":
        raise ProtocolError(
            message["code"] if message.get("code") in _ALL_CODES else "internal",
            str(message.get("message", "peer reported an error")),
        )
    if message.get("type") != msg_type:
        raise ProtocolError("not_ready", f"expected {msg_type}, got {message.get('type')!r}")


@dataclass(frozen=True)
class Session:
    session_id: str
    minor: int
    capabilities: frozenset[str]
    key_id: str


class HostHandshake:
    def __init__(
        self,
        key_lookup: Callable[[str], bytes | None],
        *,
        capabilities: Iterable[str] = HOST_CAPABILITIES,
        heartbeat_ms: int = 1000,
        host_version: str = "",
        nonce: bytes | None = None,
        session_id: str | None = None,
        host_id: str | None = None,
        host_name: str = "",
    ) -> None:
        self._host_id = host_id
        self._host_name = host_name
        self._key_lookup = key_lookup
        self._capabilities = frozenset(capabilities)
        self._heartbeat_ms = heartbeat_ms
        self._host_version = host_version
        self._nonce = nonce or new_nonce()
        self._session_id = session_id or secrets.token_hex(8)
        self._challenged = False
        self.session: Session | None = None

    def challenge(self) -> Message:
        self._challenged = True
        message: Message = {"type": "challenge", "host_nonce": b64(self._nonce)}
        if self._host_id:
            message["host_id"] = self._host_id
        if self._host_name:
            message["host_name"] = self._host_name[:64]
        return message

    def receive_hello(self, hello: Message) -> Message:
        """Validate hello and return the welcome. Raises ProtocolError on failure."""
        if not self._challenged or self.session is not None:
            raise ProtocolError("not_ready", "hello outside handshake")
        _require(hello, "hello")
        protocol = hello.get("protocol")
        if not isinstance(protocol, dict) or not isinstance(protocol.get("major"), int):
            raise ProtocolError("invalid_message", "hello.protocol.major missing")
        if protocol["major"] != PROTOCOL_MAJOR:
            raise ProtocolError(
                "version_unsupported", f"client major {protocol['major']}; host supports 1"
            )
        client_minor = protocol.get("minor")
        if not isinstance(client_minor, int) or client_minor < 0:
            raise ProtocolError("invalid_message", "hello.protocol.minor missing")
        caps = hello.get("capabilities")
        if not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
            raise ProtocolError("invalid_message", "hello.capabilities must be a string list")
        auth = hello.get("auth")
        if not isinstance(auth, dict) or not isinstance(auth.get("key_id"), str):
            raise ProtocolError("auth_failed", "missing auth")
        client_nonce = unb64_nonce(auth.get("client_nonce"), "auth.client_nonce")
        key = self._key_lookup(auth["key_id"])
        expected = compute_proof(key or b"\0" * 32, LABEL_HELLO, self._nonce, client_nonce)
        # Compare even for unknown key_id so timing does not reveal which IDs exist.
        if not _verify(expected, auth.get("proof")) or key is None:
            raise ProtocolError("auth_failed", "proof rejected")
        granted = frozenset(caps) & self._capabilities
        minor = min(client_minor, PROTOCOL_MINOR)
        self.session = Session(self._session_id, minor, granted, auth["key_id"])
        return {
            "type": "welcome",
            "protocol": {"major": PROTOCOL_MAJOR, "minor": minor},
            "session_id": self._session_id,
            "host_version": self._host_version,
            "capabilities": sorted(granted),
            "heartbeat_ms": self._heartbeat_ms,
            "auth": {"proof": compute_proof(key, LABEL_WELCOME, self._nonce, client_nonce)},
        }


class ClientHandshake:
    def __init__(
        self,
        key_id: str,
        key: bytes,
        *,
        capabilities: Iterable[str],
        app_version: str,
        model: str,
        android_sdk: int,
        nonce: bytes | None = None,
        device_id: str | None = None,
        name: str = "",
    ) -> None:
        self._key_id = key_id
        self._key = key
        self._capabilities = list(capabilities)
        self._app_version = app_version
        self._device = client_device(model, android_sdk, device_id, name)
        self._nonce = nonce or new_nonce()
        self._host_nonce: bytes | None = None
        self.session: Session | None = None

    def receive_challenge(self, challenge: Message) -> Message:
        _require(challenge, "challenge")
        self._host_nonce = unb64_nonce(challenge.get("host_nonce"), "host_nonce")
        proof = compute_proof(self._key, LABEL_HELLO, self._host_nonce, self._nonce)
        return {
            "type": "hello",
            "protocol": {"major": PROTOCOL_MAJOR, "minor": PROTOCOL_MINOR},
            "app_version": self._app_version,
            "device": self._device,
            "capabilities": self._capabilities,
            "auth": {"key_id": self._key_id, "client_nonce": b64(self._nonce), "proof": proof},
        }

    def receive_welcome(self, welcome: Message) -> Session:
        if self._host_nonce is None:
            raise ProtocolError("not_ready", "welcome before challenge")
        _require(welcome, "welcome")
        expected = compute_proof(self._key, LABEL_WELCOME, self._host_nonce, self._nonce)
        if not _verify(expected, (welcome.get("auth") or {}).get("proof")):
            raise ProtocolError("auth_failed", "host proof rejected")
        if (welcome.get("protocol") or {}).get("major") != PROTOCOL_MAJOR:
            raise ProtocolError("version_unsupported", "host major mismatch")
        self.session = Session(
            str(welcome.get("session_id", "")),
            int(welcome["protocol"].get("minor", 0)),
            frozenset(welcome.get("capabilities", [])),
            self._key_id,
        )
        return self.session
