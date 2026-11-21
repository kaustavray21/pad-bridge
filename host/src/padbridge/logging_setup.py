"""Structured logging for the host.

Log calls attach fields with ``extra={"fields": {...}}``. Text output renders
them as ``key=value``; JSON output emits one object per line. Field names
that look secret are always redacted.
"""

from __future__ import annotations

import json
import logging
import re
import sys
from datetime import UTC, datetime
from typing import Any, TextIO

SECRET_WORDS = frozenset({"key", "secret", "token", "proof", "password", "nonce"})
REDACTED = "[redacted]"


def _is_secret(name: str) -> bool:
    """True when a word of the field name is secret: `pairing_key`, `client_nonce`, `proof`.
    `key_id`, `keyframes`, and `keysym` are not secrets."""
    lowered = name.lower()
    words = set(re.split(r"[^a-z0-9]+", lowered))
    return lowered != "key_id" and bool(words & SECRET_WORDS)


def redact(fields: dict[str, Any]) -> dict[str, Any]:
    return {k: REDACTED if _is_secret(k) else v for k, v in fields.items()}


def _fields(record: logging.LogRecord) -> dict[str, Any]:
    raw = getattr(record, "fields", None)
    return redact(raw) if isinstance(raw, dict) else {}


def _timestamp(record: logging.LogRecord) -> str:
    return datetime.fromtimestamp(record.created, UTC).isoformat(timespec="milliseconds")


class TextFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        parts = [_timestamp(record), record.levelname.lower(), record.name, record.getMessage()]
        parts += [
            f"{k}={json.dumps(v) if isinstance(v, str) and ' ' in v else v}"
            for k, v in _fields(record).items()
        ]
        line = " ".join(str(p) for p in parts)
        if record.exc_info:
            line += "\n" + self.formatException(record.exc_info)
        return line


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": _timestamp(record),
            "level": record.levelname.lower(),
            "logger": record.name,
            "msg": record.getMessage(),
            **_fields(record),
        }
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "info", fmt: str = "text", stream: TextIO | None = None) -> None:
    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(JsonFormatter() if fmt == "json" else TextFormatter())
    root = logging.getLogger("padbridge")
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    root.propagate = False
