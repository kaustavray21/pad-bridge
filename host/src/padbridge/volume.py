"""PC system volume for the tablet's volume controls (PROTOCOL.md §7.4).

The tablet controls the *default output* of the PC, whatever it is (laptop speakers, a
Bluetooth speaker, or "Pad Go speakers"), through WirePlumber's ``wpctl``. The level is
capped at 100 % so the tablet never amplifies past what GNOME's slider allows by default.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
import shutil
from dataclasses import dataclass

log = logging.getLogger("padbridge.volume")

SINK = "@DEFAULT_AUDIO_SINK@"
MAX_LEVEL = 1.0
COMMAND_TIMEOUT = 2.0
_VOLUME = re.compile(r"Volume:\s*([0-9.]+)(\s*\[MUTED\])?")
_DESCRIPTION = re.compile(r'node\.(?:description|nick)\s*=\s*"([^"]*)"')


@dataclass(frozen=True)
class VolumeState:
    level: float
    muted: bool
    device: str = ""

    def to_message(self) -> dict[str, object]:
        return {
            "type": "volume_state",
            "level": round(min(max(self.level, 0.0), MAX_LEVEL), 4),
            "muted": self.muted,
            "device": self.device[:64],
        }


def parse_volume(text: str) -> tuple[float, bool] | None:
    """Parse ``wpctl get-volume`` output, e.g. ``Volume: 0.40 [MUTED]``."""
    match = _VOLUME.search(text)
    if match is None:
        return None
    return float(match.group(1)), match.group(2) is not None


def parse_description(text: str) -> str:
    """The output's human name from ``wpctl inspect`` (description, else nick)."""
    match = _DESCRIPTION.search(text)
    return match.group(1) if match else ""


def clamp_level(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or value != value:
        raise ValueError("volume level must be a number")
    return min(max(float(value), 0.0), MAX_LEVEL)


class SystemVolume:
    """Reads and changes the default output's volume with wpctl, one command at a time."""

    def __init__(self, binary: str | None = None) -> None:
        self._binary = binary or shutil.which("wpctl")
        self._lock = asyncio.Lock()

    @property
    def available(self) -> bool:
        return self._binary is not None

    async def _run(self, *args: str) -> str | None:
        if self._binary is None:
            return None
        try:
            proc = await asyncio.create_subprocess_exec(
                self._binary, *args,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
            )  # fmt: skip
        except OSError as exc:
            log.warning("wpctl unavailable", extra={"fields": {"detail": str(exc)}})
            return None
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), COMMAND_TIMEOUT)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            return None
        return out.decode(errors="replace") if proc.returncode == 0 else None

    async def read(self) -> VolumeState | None:
        async with self._lock:
            parsed = parse_volume(await self._run("get-volume", SINK) or "")
            if parsed is None:
                return None
            device = parse_description(await self._run("inspect", SINK) or "")
        return VolumeState(parsed[0], parsed[1], device)

    async def apply(self, level: float | None, muted: bool | None) -> VolumeState | None:
        """Set the level and/or mute, then return the state actually in effect."""
        async with self._lock:
            if level is not None:
                await self._run("set-volume", "-l", str(MAX_LEVEL), SINK, f"{level:.4f}")
            if muted is not None:
                await self._run("set-mute", SINK, "1" if muted else "0")
        return await self.read()
