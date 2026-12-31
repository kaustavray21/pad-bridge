"""Protocol error codes (PROTOCOL.md §10)."""

from __future__ import annotations

from typing import Any

FATAL_CODES = frozenset(
    {
        "version_unsupported", "auth_failed", "busy", "malformed_frame", "frame_too_large",
        "pairing_closed", "pairing_failed",
    }
)  # fmt: skip
NON_FATAL_CODES = frozenset(
    {"invalid_message", "unknown_type", "capability_missing", "not_ready", "internal"}
)


class ProtocolError(Exception):
    """A protocol violation, carrying the §10 error code to report to the peer."""

    def __init__(self, code: str, message: str = "") -> None:
        if code not in FATAL_CODES | NON_FATAL_CODES:
            raise ValueError(f"unknown protocol error code {code!r}")
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.detail = message

    @property
    def fatal(self) -> bool:
        return self.code in FATAL_CODES

    def to_message(self, ref_seq: int | None = None) -> dict[str, Any]:
        msg: dict[str, Any] = {"type": "error", "code": self.code, "fatal": self.fatal}
        if self.detail:
            msg["message"] = self.detail[:1000]
        if ref_seq is not None:
            msg["ref_seq"] = ref_seq
        return msg
