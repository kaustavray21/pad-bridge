"""Physical displays that can show the tablet's mirrored screen (PROTOCOL.md §7.5).

Only outputs GNOME is currently using (part of a logical monitor) are listed: a window can
only go fullscreen on one of those. Konkatter's own virtual monitors (``Meta-*``) are never
listed, since the tablet itself is showing that one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from padbridge.linux.display.displayconfig import current_state


@dataclass(frozen=True)
class Output:
    id: str  # connector, e.g. HDMI-1
    name: str
    width: int
    height: int
    refresh: float
    builtin: bool
    product: str = ""  # EDID product, e.g. RDA8503; matches the HDMI sound output

    def to_wire(self, default: bool) -> dict[str, Any]:
        wire: dict[str, Any] = {
            "id": self.id[:64],
            "name": self.name[:64],
            "width": self.width,
            "height": self.height,
            "refresh": round(self.refresh, 3),
        }
        return wire | ({"default": True} if default else {})


def parse_outputs(state: tuple) -> list[Output]:
    _serial, monitors, logical, *_rest = state
    in_use = {spec[0] for lm in logical for spec in lm[5]}
    found = []
    for (connector, vendor, product, _serial2), modes, props in monitors:
        if connector.startswith("Meta-") or connector not in in_use:
            continue
        current = next((m for m in modes if m[6].get("is-current")), None)
        if current is None:
            continue
        name = str(props.get("display-name") or vendor or connector)
        builtin = bool(props.get("is-builtin", False))
        found.append(
            Output(
                connector, name, int(current[1]), int(current[2]), float(current[3]), builtin,
                str(product),
            )
        )  # fmt: skip
    # External displays first: that is where a mirror usually goes.
    return sorted(found, key=lambda o: (o.builtin, o.id))


def default_output(outputs: list[Output], preferred: str | None = None) -> Output | None:
    """The remembered choice if present, else the first external display, else any."""
    for output in outputs:
        if output.id == preferred:
            return output
    return outputs[0] if outputs else None


def displays_message(outputs: list[Output], preferred: str | None = None) -> dict[str, Any]:
    chosen = default_output(outputs, preferred)
    return {
        "type": "displays",
        "displays": [o.to_wire(o is chosen) for o in outputs[:16]],
    }


def physical_outputs(connection: Any = None) -> list[Output]:
    return parse_outputs(current_state(connection))
