"""Component status (PROTOCOL.md §9) and the local status snapshot read by `padbridge status`."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from padbridge import platform
from padbridge.encode.probe import choose_encoder

STATES = ("starting", "ok", "degraded", "restarting", "failed", "unavailable")
COMPONENTS = ("display", "capture", "encoder", "input")


@dataclass(frozen=True)
class Component:
    state: str
    detail: str = ""
    name: str = ""

    def __post_init__(self) -> None:
        if self.state not in STATES:
            raise ValueError(f"unknown component state {self.state!r}")

    def to_wire(self) -> dict[str, str]:
        out = {"state": self.state}
        if self.detail:
            out["detail"] = self.detail[:500]
        if self.name:
            out["name"] = self.name
        return out


def initial_components(encoder_preference: str, probed: dict[str, bool]) -> dict[str, Component]:
    """Status before display/capture/input exist. Each says which plan step adds it."""
    available = [name for name, ok in probed.items() if ok]
    chosen = choose_encoder(encoder_preference, probed)
    if chosen:
        encoder = Component(
            "unavailable",
            f"{chosen} selected, not started (capture arrives in P1.7); "
            f"available: {', '.join(available)}",
            name=chosen,
        )
    else:
        encoder = Component(
            "failed",
            f"no usable H.264 encoder for {encoder_preference!r}; "
            f"available: {', '.join(available) or 'none'}",
        )
    return {
        "display": Component("unavailable", "virtual monitor not implemented yet (P1.6)"),
        "capture": Component("unavailable", "screen capture not implemented yet (P1.7)"),
        "encoder": encoder,
        "input": Component("unavailable", "waiting for the virtual monitor"),
    }


def status_message(components: dict[str, Component]) -> dict[str, Any]:
    return {"type": "status", "components": {k: components[k].to_wire() for k in COMPONENTS}}


class StatusFile:
    """Atomic, owner-only JSON snapshot written by the running host."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def write(self, snapshot: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(snapshot, fh, indent=2)
        platform.replace(tmp, self.path)

    def read(self) -> dict[str, Any] | None:
        try:
            return json.loads(self.path.read_text())
        except (FileNotFoundError, PermissionError, json.JSONDecodeError):
            return None

    def remove(self) -> None:
        self.path.unlink(missing_ok=True)
