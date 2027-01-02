"""Direct touch: protocol ``touch`` contacts -> Mutter RemoteDesktop (PROTOCOL.md §6, §8)."""

from __future__ import annotations

import logging
from typing import Any, Protocol

from padbridge.input.typing import Typist

log = logging.getLogger("padbridge.input")

MAX_SLOT = 31
PRIME_AT = -100_000.0  # stream coordinates; beyond any GNOME layout


class TouchBackend(Protocol):
    def touch_down(self, slot: int, x: float, y: float) -> None: ...
    def touch_motion(self, slot: int, x: float, y: float) -> None: ...
    def touch_up(self, slot: int) -> None: ...
    def type_key(self, keysym: int, pressed: bool) -> None: ...


def clamp01(value: Any) -> float:
    v = float(value)
    return 0.0 if v < 0 else 1.0 if v > 1 else v


class TouchInjector:
    """Maps normalized video coordinates to monitor pixels and tracks active contacts.

    N space is the video frame as encoded, which is the virtual monitor 1:1, so the
    mapping is the monitor size over its display scale (calibration stays identity until P3.3).
    """

    def __init__(self, backend: TouchBackend, width: int, height: int) -> None:
        self._backend = backend
        self.width, self.height = width, height
        # Mutter takes stream coordinates in logical pixels: encoded pixels / monitor scale.
        self.scale = 1.0
        self.active: set[int] = set()
        self.keys = Typist(backend)

    def to_monitor(self, x: Any, y: Any) -> tuple[float, float]:
        # Pixel centres: N 0..1 covers 0..width, kept strictly inside the monitor.
        px = min(clamp01(x) * self.width, self.width - 0.5)
        py = min(clamp01(y) * self.height, self.height - 0.5)
        return px / self.scale, py / self.scale

    def apply(self, contacts: list[dict[str, Any]]) -> int:
        """Inject contacts in order and return how many were applied.

        Raises ValueError for malformed contacts.
        """
        applied = 0
        for contact in contacts:
            slot = contact.get("id")
            action = contact.get("action")
            if not isinstance(slot, int) or not 0 <= slot <= MAX_SLOT:
                raise ValueError(f"bad contact id {slot!r}")
            if action in ("down", "move"):
                x, y = self.to_monitor(contact.get("x"), contact.get("y"))
                if action == "down":
                    if slot in self.active:  # missed up: restart the contact cleanly
                        self._backend.touch_up(slot)
                    self._backend.touch_down(slot, x, y)
                    self.active.add(slot)
                elif slot in self.active:
                    self._backend.touch_motion(slot, x, y)
                else:
                    continue  # move without down (e.g. started in the letterbox): ignore
            elif action in ("up", "cancel"):
                if slot not in self.active:
                    continue
                self._backend.touch_up(slot)
                self.active.discard(slot)
            else:
                raise ValueError(f"bad contact action {action!r}")
            applied += 1
        return applied

    def prime(self) -> None:
        """Make Mutter create its virtual touchscreen now (exp-004).

        Mutter creates it on the first touch, and apps only start listening for touch once
        it exists, so that first real tap was always lost. This touch is far outside every
        monitor: Mutter does not clip touch to the stream, so a point just beside the
        tablet would land on the neighbouring monitor.
        """
        self._backend.touch_down(MAX_SLOT, PRIME_AT, PRIME_AT)
        self._backend.touch_up(MAX_SLOT)

    def release_all(self) -> None:
        """Lift every active contact and key (disconnect, PROTOCOL.md §5.4)."""
        self.keys.release_all()
        for slot in sorted(self.active):
            try:
                self._backend.touch_up(slot)
            except Exception as exc:  # session may already be gone
                log.debug("touch_up during release failed", extra={"fields": {"detail": str(exc)}})
        self.active.clear()
