"""The PC's sound outputs, for choosing where PC sound plays from the tablet (§7.6).

Read from ``pw-dump``: every Audio/Sink node, named the way a person would:

- HDMI/DisplayPort outputs only when something is plugged in (the route is available), and
  named after the monitor whose product matches, e.g. ``Technical Concepts Ltd 42" (TV)``;
- Bluetooth by device name, the laptop's speaker as ``Laptop speakers``;
- PadBridge's own sink as ``Tablet speakers``.

The chosen output becomes PipeWire's default with ``wpctl set-default``, which GNOME's
sound settings show and remember.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import re
import shutil
from dataclasses import dataclass
from typing import Any

from padbridge.audio import NODE_NAME as TABLET_SINK

log = logging.getLogger("padbridge.audio")

COMMAND_TIMEOUT = 3.0
_PROFILE_PORT = re.compile(r":\s*([^:]+?)\s*:\s*sink$")  # "HiFi: HDMI1: sink" -> HDMI1


@dataclass(frozen=True)
class SoundOutput:
    id: str  # PipeWire node.name: stable across restarts
    node: int  # PipeWire object id, for wpctl
    name: str
    kind: str  # hdmi, bluetooth, builtin, tablet, other

    def to_wire(self, default: bool) -> dict[str, Any]:
        wire: dict[str, Any] = {"id": self.id[:128], "name": self.name[:64], "kind": self.kind}
        return wire | ({"default": True} if default else {})


def _routes(objects: list[dict[str, Any]]) -> dict[tuple[int, str], dict[str, Any]]:
    """(device id, port name such as HDMI1) -> {available, product}."""
    found = {}
    for obj in objects:
        if obj.get("type") != "PipeWire:Interface:Device":
            continue
        for route in (obj.get("info") or {}).get("params", {}).get("EnumRoute", []):
            if route.get("direction") != "Output":
                continue
            name = str(route.get("name", "")).removeprefix("[Out] ")
            info = route.get("info") or []
            pairs = dict(zip(info[1::2], info[2::2], strict=False)) if info else {}
            found[(obj.get("id"), name)] = {
                "available": route.get("available"),
                "product": pairs.get("device.product.name", ""),
            }
    return found


def parse_outputs(
    objects: list[dict[str, Any]], monitors: dict[str, str] | None = None
) -> tuple[list[SoundOutput], str | None]:
    """Sound outputs and the default's id from pw-dump JSON. ``monitors`` maps a monitor's
    product name (from GNOME, e.g. RDA8503) to its display name."""
    monitors = monitors or {}
    routes = _routes(objects)
    outputs = []
    default = None
    for obj in objects:
        if obj.get("type") == "PipeWire:Interface:Metadata":
            if (obj.get("props") or {}).get("metadata.name") == "default":
                for entry in obj.get("metadata", []):
                    if entry.get("key") == "default.audio.sink":
                        value = entry.get("value")
                        default = value.get("name") if isinstance(value, dict) else None
            continue
        if obj.get("type") != "PipeWire:Interface:Node":
            continue
        props = (obj.get("info") or {}).get("props") or {}
        if props.get("media.class") != "Audio/Sink":
            continue
        node_name = str(props.get("node.name", ""))
        description = str(props.get("node.description") or node_name)
        match = _PROFILE_PORT.search(str(props.get("device.profile.name", "")))
        port = match.group(1) if match else ""
        route = routes.get((props.get("device.id"), port), {})
        if node_name == TABLET_SINK:
            kind, name = "tablet", "Tablet speakers"
        elif props.get("device.api") == "bluez5":
            kind, name = "bluetooth", description
        elif port.upper().startswith(("HDMI", "DP")):
            if route.get("available") == "no":
                continue  # nothing plugged into this port
            kind = "hdmi"
            monitor = monitors.get(route.get("product", ""))
            name = f"{monitor} (HDMI)" if monitor else description
        elif port.lower() in ("speaker", "speakers"):
            kind, name = "builtin", "Laptop speakers"
        elif port.lower().startswith("headphone"):
            if route.get("available") == "no":
                continue
            kind, name = "builtin", "Headphones"
        else:
            kind, name = "other", description
        outputs.append(SoundOutput(node_name, int(obj.get("id", 0)), name, kind))
    order = {"tablet": 0, "hdmi": 1, "bluetooth": 2, "builtin": 3, "other": 4}
    outputs.sort(key=lambda o: (order.get(o.kind, 9), o.name))
    return outputs, default


def outputs_message(outputs: list[SoundOutput], default: str | None) -> dict[str, Any]:
    return {
        "type": "audio_outputs",
        "outputs": [o.to_wire(o.id == default) for o in outputs[:16]],
    }


class SoundOutputs:
    """Reads the PC's outputs and changes the default one."""

    def __init__(self, pw_dump: str | None = None, wpctl: str | None = None) -> None:
        self._pw_dump = pw_dump or shutil.which("pw-dump")
        self._wpctl = wpctl or shutil.which("wpctl")

    @property
    def available(self) -> bool:
        return self._pw_dump is not None and self._wpctl is not None

    async def _run(self, *argv: str) -> str | None:
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
            )
        except OSError as exc:
            log.warning("sound outputs unavailable", extra={"fields": {"detail": str(exc)}})
            return None
        try:
            out, _ = await asyncio.wait_for(proc.communicate(), COMMAND_TIMEOUT)
        except TimeoutError:
            with contextlib.suppress(ProcessLookupError):
                proc.kill()
            await proc.wait()
            return None
        return out.decode(errors="replace") if proc.returncode == 0 else None

    async def read(
        self, monitors: dict[str, str] | None = None
    ) -> tuple[list[SoundOutput], str | None]:
        if self._pw_dump is None:
            return [], None
        text = await self._run(self._pw_dump)
        try:
            objects = json.loads(text or "[]")
        except ValueError:
            return [], None
        return parse_outputs(objects if isinstance(objects, list) else [], monitors)

    async def choose(self, output: SoundOutput) -> bool:
        if self._wpctl is None:
            return False
        return await self._run(self._wpctl, "set-default", str(output.node)) is not None
