"""Remember where the tablet's virtual monitor sits among the other displays.

Mutter gives every virtual monitor a new serial, so the layout GNOME saves in monitors.xml
never matches again and each new monitor lands at the far right. PadBridge keeps its own
copy, one arrangement per set of physical displays, and applies it as a *temporary*
configuration: no confirmation dialog, and no new dead entries in monitors.xml.

Only changes made while the set of displays stays the same, and that hold for two polls,
are learned. GNOME's own placement after a display appears or disappears is replaced,
never remembered.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from padbridge.linux.display.displayconfig import apply_monitors, current_state

log = logging.getLogger("padbridge.display")

TABLET = "tablet"
LOGICAL_LAYOUT = 1
RESTORE_ATTEMPTS = 3
DEFAULT_SIDE = "right"  # what GNOME does by itself


@dataclass(frozen=True)
class Placed:
    """One logical monitor; ``w`` and ``h`` are in layout coordinates."""

    id: str
    x: int
    y: int
    w: int
    h: int
    scale: float
    transform: int
    primary: bool
    mode: str

    @property
    def right(self) -> int:
        return self.x + self.w

    @property
    def bottom(self) -> int:
        return self.y + self.h


@dataclass(frozen=True)
class Screen:
    """DisplayConfig's state, reduced to what a layout needs."""

    serial: int
    layout_mode: int
    monitors: tuple[Placed, ...]
    connectors: dict[str, str]
    modes: dict[str, frozenset[str]]
    color_modes: dict[str, int]

    @property
    def tablet(self) -> Placed:
        return next(m for m in self.monitors if m.id == TABLET)

    @property
    def others(self) -> list[Placed]:
        return [m for m in self.monitors if m.id != TABLET]

    @property
    def key(self) -> str:
        return json.dumps(sorted(m.id for m in self.others))


def read_screen(state: tuple, connector: str) -> Screen | None:
    """None when there is nothing to arrange: no tablet monitor, no other display, mirroring."""
    serial, monitors, logical, props = state
    layout_mode = props.get("layout-mode", LOGICAL_LAYOUT)
    info: dict[str, tuple] = {}
    for spec, modes, monitor_props in monitors:
        name, vendor, product, monitor_serial = spec
        identity = TABLET if name == connector else f"{vendor}|{product}|{monitor_serial}"
        info[name] = (identity, modes, monitor_props)
    placed, connectors, available, colors = [], {}, {}, {}
    for x, y, scale, transform, primary, specs, _props in logical:
        if len(specs) != 1 or specs[0][0] not in info:
            return None  # mirrored, or mid-change
        name = specs[0][0]
        identity, modes, monitor_props = info[name]
        mode = next((m for m in modes if m[6].get("is-current")), None)
        if mode is None or identity in connectors:
            return None
        w, h = (mode[2], mode[1]) if transform % 2 else (mode[1], mode[2])
        if layout_mode == LOGICAL_LAYOUT:
            w, h = round(w / scale), round(h / scale)
        placed.append(Placed(identity, x, y, w, h, scale, transform, bool(primary), mode[0]))
        connectors[identity] = name
        available[identity] = frozenset(m[0] for m in modes)
        if "color-mode" in monitor_props:
            colors[identity] = monitor_props["color-mode"]
    if TABLET not in connectors or len(placed) < 2:
        return None
    placed.sort(key=lambda m: m.id)
    return Screen(serial, layout_mode, tuple(placed), connectors, available, colors)


def side_of(tablet: Placed, others: list[Placed]) -> str | None:
    """The side of the desktop the tablet touches, preferring the primary display."""
    for o in sorted(others, key=lambda m: not m.primary):
        across = tablet.x < o.right and o.x < tablet.right
        along = tablet.y < o.bottom and o.y < tablet.bottom
        if across and tablet.y == o.bottom:
            return "below"
        if across and tablet.bottom == o.y:
            return "above"
        if along and tablet.x == o.right:
            return "right"
        if along and tablet.right == o.x:
            return "left"
    return None


def one_primary(monitors: list[Placed]) -> list[Placed]:
    """Mutter requires exactly one primary display. Settings can briefly report two while it
    applies a change (seen 2026-11-23); keep a physical display primary in that case."""
    primaries = [m for m in monitors if m.primary]
    if len(primaries) == 1:
        return monitors
    physical = [m for m in primaries if m.id != TABLET] or [m for m in monitors if m.id != TABLET]
    keep = (physical or monitors)[0].id
    return [replace(m, primary=m.id == keep) for m in monitors]


def normalized(monitors: list[Placed]) -> tuple[Placed, ...]:
    """Mutter requires the layout to start at (0, 0) and exactly one primary display."""
    monitors = one_primary(monitors)
    left, top = min(m.x for m in monitors), min(m.y for m in monitors)
    moved = [replace(m, x=m.x - left, y=m.y - top) for m in monitors]
    return tuple(sorted(moved, key=lambda m: m.id))


def place_on_side(screen: Screen, side: str) -> tuple[Placed, ...]:
    """An arrangement for a set of displays that has none saved yet."""
    others, t = screen.others, screen.tablet
    anchor = next((m for m in others if m.primary), others[0])
    if side in ("below", "above"):
        x = anchor.x + (anchor.w - t.w) // 2
        column = [o for o in others if x < o.right and o.x < x + t.w]
        y = max(o.bottom for o in column) if side == "below" else min(o.y for o in column) - t.h
    else:
        y = anchor.y + (anchor.h - t.h) // 2
        row = [o for o in others if y < o.bottom and o.y < y + t.h]
        x = max(o.right for o in row) if side == "right" else min(o.x for o in row) - t.w
    return normalized([*others, replace(t, x=x, y=y)])


def target_layout(screen: Screen, saved: dict[str, Any]) -> tuple[Placed, ...] | None:
    with contextlib.suppress(KeyError, TypeError, ValueError):
        wanted = tuple(Placed(**m) for m in saved["layouts"][screen.key])
        same_displays = {m.id for m in wanted} == set(screen.connectors)
        if same_displays and all(m.mode in screen.modes[m.id] for m in wanted):
            return normalized(list(wanted))
    side = saved.get("last_side", DEFAULT_SIDE)
    return None if side == DEFAULT_SIDE else place_on_side(screen, side)


class LayoutMemory:
    """Called from the display's worker thread only."""

    def __init__(
        self,
        path: Path,
        *,
        get_state: Callable[[], tuple] = current_state,
        apply: Callable[..., None] = apply_monitors,
    ) -> None:
        self.path = path
        self._get_state, self._apply = get_state, apply
        self._saved = self._load()
        self._connector: str | None = None
        self._key: str | None = None
        self._seen: tuple[Placed, ...] | None = None
        self._pending: tuple[Placed, ...] | None = None
        self._attempts = 0
        self.scale = 1.0  # monitor pixels per layout unit, for touch injection

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text())
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def attach(self, connector: str) -> None:
        """A new virtual monitor exists: put it where it was."""
        self._connector = connector
        self._key = self._seen = self._pending = None
        self.scale = 1.0
        self.poll()

    def poll(self) -> None:
        """Restore after the set of displays changed; otherwise learn the user's changes."""
        if self._connector is None:
            return
        try:
            screen = read_screen(self._get_state(), self._connector)
            if screen is None:
                return
            self._update_scale(screen)
            if screen.key != self._key:
                self._key, self._seen, self._pending, self._attempts = screen.key, None, None, 0
            if self._seen is None:
                self._restore(screen)
            elif screen.monitors == self._seen:
                self._pending = None
            elif screen.monitors != self._pending:
                self._pending = screen.monitors  # learn it only if it holds until the next poll
            else:
                self._seen, self._pending = screen.monitors, None
                self.remember(screen)
        except Exception as exc:  # a layout problem must never take the video down
            log.warning("display layout failed", extra={"fields": {"detail": str(exc)}})

    def _update_scale(self, screen: Screen) -> None:
        logical = screen.layout_mode == LOGICAL_LAYOUT
        self.scale = screen.tablet.scale if logical else 1.0

    def _restore(self, screen: Screen) -> None:
        wanted = target_layout(screen, self._saved)
        if wanted is None or wanted == screen.monitors or self._attempts >= RESTORE_ATTEMPTS:
            self._seen = screen.monitors
            return
        self._attempts += 1
        self._apply(screen, wanted)
        after = read_screen(self._get_state(), self._connector or "")
        if after is not None and after.key == screen.key:
            self._seen = after.monitors
            self._update_scale(after)
            t = after.tablet
            log.info("display layout restored", extra={"fields": {"position": f"{t.x},{t.y}"}})

    def remember(self, screen: Screen) -> None:
        layouts = self._saved.setdefault("layouts", {})
        layouts[screen.key] = [asdict(m) for m in normalized(list(screen.monitors))]
        if side := side_of(screen.tablet, screen.others):
            self._saved["last_side"] = side
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.path.with_suffix(".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as fh:
            json.dump(self._saved, fh, indent=2)
        os.replace(tmp, self.path)
        t = screen.tablet
        log.info("display layout saved", extra={"fields": {"position": f"{t.x},{t.y}"}})
