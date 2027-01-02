"""Runs the window's slow work off the main thread: a slow or missing host never freezes it."""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from gi.repository import GLib

from padbridge.gui.state import APK, HostState, install_app, read_state, run

__all__ = ["APK", "HostState", "Poller", "in_background", "install_app", "read_state", "run"]
POLL_SECONDS = 2.0


def in_background(work: Callable[[], Any], done: Callable[[Any], object]) -> None:
    """Run ``work`` in a thread, then ``done`` with its result on the main thread."""

    def finish(result: Any) -> bool:
        done(result)
        return False

    def runner() -> None:
        try:
            result = work()
        except Exception as exc:  # shown to the user, never lost in a thread
            result = str(exc) or type(exc).__name__
        GLib.idle_add(finish, result)

    threading.Thread(target=runner, daemon=True).start()


class Poller:
    """Calls ``show`` with a new HostState every couple of seconds, and after ``poll()``."""

    def __init__(
        self, show: Callable[[HostState], None], read: Callable[[], HostState] = read_state
    ) -> None:
        self._show, self._read = show, read
        self._wake, self._stop = threading.Event(), False
        self._asked = 0  # counts poll(), to drop what was read before the last one

    def start(self) -> None:
        threading.Thread(target=self._loop, daemon=True).start()

    def poll(self) -> None:
        """Read again now. A state read before this call is not shown any more: it would flip
        a switch back that the user just changed."""
        self._asked += 1
        self._wake.set()

    def stop(self) -> None:
        self._stop = True
        self._wake.set()

    def _loop(self) -> None:
        while not self._stop:
            self._wake.clear()
            asked = self._asked
            GLib.idle_add(self._deliver, self._read(), asked)
            self._wake.wait(POLL_SECONDS)

    def _deliver(self, state: HostState, asked: int) -> bool:
        if not self._stop and asked == self._asked:
            self._show(state)
        return False
