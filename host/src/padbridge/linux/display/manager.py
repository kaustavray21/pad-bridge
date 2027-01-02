"""Virtual display lifecycle: Mutter stream -> PipeWire consumer -> confirmed monitor."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from padbridge.diagnostics.status import Component
from padbridge.display.consumer import ConsumerError, PipeWireConsumer
from padbridge.linux.display.displayconfig import (
    MonitorInfo,
    current_state,
    logical_area,
    virtual_monitors,
)
from padbridge.linux.display.mutter import MutterUnavailable, MutterVirtualMonitor

log = logging.getLogger("padbridge.display")


class VirtualDisplay:
    """Blocking API; call from one worker thread (the host uses asyncio.to_thread)."""

    def __init__(
        self,
        width: int,
        height: int,
        fps: int,
        *,
        mutter: Any = None,
        consumer_factory: Callable[..., Any] = PipeWireConsumer,
        list_monitors: Callable[[], list[MonitorInfo]] = virtual_monitors,
        appear_timeout: float = 5.0,
        cursor_mode: int = 1,
        layout: Any = None,
    ) -> None:
        self._layout = layout
        self.width, self.height, self.fps = width, height, fps
        self._mutter = mutter or MutterVirtualMonitor(remote_desktop=True, cursor_mode=cursor_mode)
        self._consumer_factory = consumer_factory
        self._list_monitors = list_monitors
        self._appear_timeout = appear_timeout
        self._consumer: Any = None
        self._before: set[str] = set()
        self.monitor: MonitorInfo | None = None

    def start(self) -> Component:
        size = f"{self.width}x{self.height}@{self.fps}"
        try:
            self._before = {m.connector for m in self._list_monitors()}
            stream = self._mutter.start()
            self._consumer = self._consumer_factory(
                stream.node_id, self.width, self.height, self.fps
            )
            self._consumer.start()
        except (MutterUnavailable, ConsumerError) as exc:
            self.close()
            return Component("failed", str(exc))
        deadline = time.monotonic() + self._appear_timeout
        while time.monotonic() < deadline:
            error = self._consumer.poll_error()
            if error:
                self.close()
                return Component("failed", error)
            new = [m for m in self._list_monitors() if m.connector not in self._before]
            if new:
                self.monitor = m = new[0]
                if self._layout is not None:
                    self._layout.attach(m.connector)
                actual = f"{m.width}x{m.height}@{m.refresh:g}"
                log.info("virtual monitor ready", extra={"fields": {"connector": m.connector,
                                                                    "mode": actual}})  # fmt: skip
                if (m.width, m.height) != (self.width, self.height):
                    return Component("degraded", f"virtual monitor {m.connector} is {actual}, "
                                                 f"requested {size}")  # fmt: skip
                return Component("ok", f"virtual monitor {m.connector} {actual}")
            time.sleep(0.1)
        self.close()
        return Component("failed", f"Mutter did not create a virtual monitor within "
                                   f"{self._appear_timeout:g} s ({size})")  # fmt: skip

    @property
    def scale(self) -> float:
        return self._layout.scale if self._layout is not None else 1.0

    def area(self) -> tuple[float, float, float, float] | None:
        """The monitor's x, y, width, and height on the desktop."""
        monitor = self.monitor
        return logical_area(current_state(), monitor.connector) if monitor is not None else None

    @property
    def input_backend(self) -> Any:
        """The Mutter controller if it has a RemoteDesktop session for input, else None."""
        stream = getattr(self._mutter, "monitor", None)
        if self.monitor is None or getattr(stream, "remote_desktop_path", None) is None:
            return None
        return self._mutter

    def check(self) -> Component | None:
        """A failure component if the capture stream broke or GNOME removed the monitor.

        Mutter can remove the virtual monitor on its own (seen on GNOME 49) without any
        pipeline error, and the idle repeat would otherwise keep the encoder looking alive.
        """
        if self._consumer is None:
            return None
        # A self-healing consumer restarts its own pipelines; only a lost monitor is fatal.
        supervised = getattr(self._consumer, "self_healing", False)
        error = None if supervised else self._consumer.poll_error()
        if error is None and self.monitor is not None:
            try:
                present = {m.connector for m in self._list_monitors()}
            except Exception as exc:  # D-Bus hiccup: do not tear down on a failed query
                log.debug("monitor query failed", extra={"fields": {"detail": str(exc)}})
                return None
            if self.monitor.connector not in present:
                error = f"virtual monitor {self.monitor.connector} was removed by GNOME"
        if error is None:
            if self._layout is not None:
                self._layout.poll()
            return None
        log.warning("virtual monitor lost", extra={"fields": {"detail": error}})
        self.close()
        return Component("failed", error)

    def close(self) -> None:
        if self._consumer is not None:
            self._consumer.close()
            self._consumer = None
        self._mutter.close()
        self.monitor = None
