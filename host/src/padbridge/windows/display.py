"""The virtual monitor: the installed display driver's screen, in use only while wanted.

The driver keeps one monitor. PadBridge adds it to the desktop when a tablet comes and takes
it out again afterwards, which needs no administrator rights.
"""

from __future__ import annotations

import json
import logging
import threading
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from padbridge import platform
from padbridge.diagnostics.status import Component
from padbridge.display.consumer import ConsumerError
from padbridge.display.outputs import Output
from padbridge.windows import screens
from padbridge.windows.screens import DisplayError, Screen
from padbridge.windows.touch import WindowsTouch

log = logging.getLogger("padbridge.display")

NOT_INSTALLED = "the virtual display driver is not installed; open PadBridge, then Settings"


def physical_outputs(read: Callable[[], list[Screen]] = screens.screens) -> list[Output]:
    """Displays that can show the tablet's screen; external ones first."""
    found = [
        Output(
            s.device, s.name or ("Built-in display" if s.builtin else s.device.strip("\\.")),
            s.width, s.height, s.refresh, s.builtin,
        )
        for s in read()
        if s.attached and not s.virtual
    ]  # fmt: skip
    return sorted(found, key=lambda o: (o.builtin, o.id))


class Place:
    """Where the user last put the tablet's monitor."""

    def __init__(self, path: Path | None = None) -> None:
        self._path = path or platform.state_dir() / "display-place.json"

    def load(self) -> tuple[int, int] | None:
        try:
            data = json.loads(self._path.read_text())
            return int(data["x"]), int(data["y"])
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def save(self, x: int, y: int) -> None:
        if self.load() != (x, y):
            self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            self._path.write_text(json.dumps({"x": x, "y": y}))


def beside_primary(found: list[Screen]) -> tuple[int, int]:
    attached = [s for s in found if s.attached and not s.virtual]
    return max((s.x + s.width for s in attached), default=0), 0


class Leftover:
    """Takes the monitor out of the desktop as soon as Windows allows it, which it does not while
    the PC is locked. Until then it would be a part of the desktop that nobody sees."""

    def __init__(self, seconds: float = 2.0) -> None:
        self._seconds = seconds
        self._lock = threading.Lock()
        self._over: threading.Event | None = None

    def remove(self, api: Any = screens) -> None:
        with self._lock:
            if self._over is None:
                self._over = threading.Event()
                threading.Thread(target=self._try, args=(api, self._over), daemon=True).start()

    def keep(self) -> None:
        """The monitor is wanted again. Nothing takes it away once this returns."""
        with self._lock:
            if self._over is not None:
                self._over.set()
                self._over = None

    def _try(self, api: Any, over: threading.Event) -> None:
        while True:
            with self._lock:
                if over.is_set():
                    return
                try:
                    if any(s.virtual and s.attached for s in api.screens()):
                        api.drop_virtual()
                        log.info("the monitor that was left is gone")
                    self._over = None
                    return
                except (DisplayError, OSError):
                    pass
            over.wait(self._seconds)


leftover = Leftover()


class VirtualDisplay:
    """Blocking API with the methods of display.manager.VirtualDisplay."""

    scale = 1.0  # touches and frames are both in real pixels

    def __init__(
        self,
        width: int,
        height: int,
        fps: int,
        *,
        consumer_factory: Callable[..., Any],
        cursor_mode: int = 1,
        layout: Any = None,
        api: Any = screens,
        place: Place | None = None,
        appear_timeout: float = 8.0,
    ) -> None:
        self.width, self.height, self.fps = width, height, fps
        self._consumer_factory = consumer_factory
        self._api = api
        self._place = place or Place()
        self._appear_timeout = appear_timeout
        self._consumer: Any = None
        self.device: str | None = None
        self._touch: WindowsTouch | None = None

    @property
    def monitor(self) -> SimpleNamespace | None:
        """With the name of the display, as on Linux."""
        return SimpleNamespace(connector=self.device) if self.device else None

    def _own(self) -> Screen | None:
        own = [s for s in self._api.screens() if s.virtual]
        return next((s for s in own if s.device == self.device), own[0] if own else None)

    def start(self) -> Component:
        leftover.keep()
        try:
            found = self._api.screens()
            own = self._own()
            if own is None:
                return Component("failed", NOT_INSTALLED)
            self.device = own.device
            self._api.drop_virtual()  # Windows may have it as a duplicate of another display
            x, y = self._place.load() or beside_primary(found)
            self._api.attach(own.device, self.width, self.height, x, y)
            screen = self._wait_attached()
            self._consumer = self._consumer_factory(own.device, self.width, self.height, self.fps)
            self._consumer.start()
        except (DisplayError, ConsumerError, OSError) as exc:
            self.close()
            return Component("failed", str(exc))
        self._touch = WindowsTouch(self._origin)
        actual = f"{screen.width}x{screen.height}@{screen.refresh:g}"
        log.info("virtual monitor ready", extra={"fields": {"device": own.device, "mode": actual}})
        if (screen.width, screen.height) != (self.width, self.height):
            return Component(
                "degraded", f"virtual monitor is {actual}, requested {self.width}x{self.height}"
            )
        return Component("ok", f"virtual monitor {actual}")

    def _wait_attached(self) -> Screen:
        deadline = time.monotonic() + self._appear_timeout
        while time.monotonic() < deadline:
            screen = self._own()
            if screen is not None and screen.attached:
                return screen
            time.sleep(0.1)
        raise DisplayError("Windows did not turn the virtual monitor on")

    def _origin(self) -> tuple[int, int]:
        screen = self._own()
        return (screen.x, screen.y) if screen is not None else (0, 0)

    def area(self) -> tuple[float, float, float, float] | None:
        touch = self._touch
        return (*touch.origin, self.width, self.height) if touch is not None else None

    @property
    def input_backend(self) -> WindowsTouch | None:
        return self._touch

    def check(self) -> Component | None:
        if self._consumer is None:
            return None
        screen = self._own()
        if screen is not None and screen.attached:
            if self._touch is not None:
                self._touch.origin = (screen.x, screen.y)
            self._place.save(screen.x, screen.y)
            return None
        error = "the virtual monitor was turned off in Windows"
        log.warning("virtual monitor lost", extra={"fields": {"detail": error}})
        self.close()
        return Component("failed", error)

    def close(self) -> None:
        if self._touch is not None:
            self._touch.close()
            self._touch = None
        if self._consumer is not None:
            self._consumer.close()
            self._consumer = None
        try:
            own = self._own()
            if own is not None and own.attached:
                self._place.save(own.x, own.y)
                self._api.drop_virtual()
        except (DisplayError, OSError) as exc:
            log.warning("could not remove the monitor", extra={"fields": {"detail": str(exc)}})
            leftover.remove(self._api)
