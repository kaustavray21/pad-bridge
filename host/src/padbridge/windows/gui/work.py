"""Runs slow work in threads and brings the results back to the window's thread."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, Qt, Signal

from padbridge.gui.state import HostState, read_state

POLL_SECONDS = 2.0


class _Bridge(QObject):
    call = Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        self.call.connect(lambda done, result: done(result), Qt.ConnectionType.QueuedConnection)


_bridge: _Bridge | None = None


def prepare() -> None:
    """Call once, on the window's thread."""
    global _bridge
    _bridge = _Bridge()


def on_main(done: Callable[[Any], object], result: Any = None) -> None:
    assert _bridge is not None
    _bridge.call.emit(done, result)


def in_background(work: Callable[[], Any], done: Callable[[Any], object]) -> None:
    def runner() -> None:
        try:
            result = work()
        except Exception as exc:  # shown to the user, never lost in a thread
            result = str(exc) or type(exc).__name__
        on_main(done, result)

    threading.Thread(target=runner, daemon=True).start()


class Poller:
    """Calls ``show`` with a new HostState every couple of seconds, and after ``poll()``."""

    def __init__(
        self, show: Callable[[HostState], None], read: Callable[[], HostState] = read_state
    ) -> None:
        self._show, self._read = show, read
        self._wake, self._stop = threading.Event(), False
        self._asked = 0

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True).start()

    def poll(self) -> None:
        """Read again now, and do not show what was read before this call."""
        self._asked += 1
        self._wake.set()

    def stop(self) -> None:
        self._stop = True
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop:
            self._wake.clear()
            asked = self._asked
            on_main(lambda state, asked=asked: self._deliver(state, asked), self._read())
            self._wake.wait(POLL_SECONDS)

    def _deliver(self, state: HostState, asked: int) -> None:
        if not self._stop and asked == self._asked:
            self._show(state)
