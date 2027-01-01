"""One search for devices at a time, started by the user, that ends by itself. No toolkit here:
the window brings its browser and its timer."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from padbridge.nearby import Nearby

IDLE, SEARCHING, FINISHED = "idle", "searching", "finished"
SEARCH_SECONDS = 30.0

Later = Callable[[float, Callable[[], None]], Callable[[], None]]


class Search:
    """``browser`` has ``start``, ``stop``, ``found``, and ``error``, like NearbyBrowser, and calls
    :meth:`changed` in the window's thread. ``later(seconds, call)`` calls once and returns how to
    cancel that. ``on_change`` runs when something else is to be shown."""

    def __init__(self, browser: Any, later: Later, on_change: Callable[[], None]) -> None:
        self._browser = browser
        self._later = later
        self._on_change = on_change
        self._cancel: Callable[[], None] | None = None
        self.state = IDLE
        self.error = ""
        self.found: list[Nearby] = []

    def start(self) -> None:
        """Search anew. Does nothing while a search runs: it must not last longer by clicking."""
        if self.state == SEARCHING:
            return
        self.state, self.error, self.found = SEARCHING, "", []
        self._cancel = self._later(SEARCH_SECONDS, self.finish)
        self._browser.start()
        self.changed()

    def changed(self) -> None:
        """The browser found or lost a device, or cannot search."""
        if self.state != SEARCHING:
            return
        self.found, self.error = self._browser.found, self._browser.error
        if self.error:
            self.finish()
        else:
            self._on_change()

    def finish(self) -> None:
        """Stop searching; what was found stays listed."""
        if self._end(FINISHED):
            self._on_change()

    def clear(self) -> None:
        """Stop searching and forget the results: the page is no longer seen."""
        self._end(IDLE)
        self.state, self.error, self.found = IDLE, "", []

    def _end(self, state: str) -> bool:
        if self.state != SEARCHING:
            return False
        self.state = state
        if self._cancel is not None:
            self._cancel()
            self._cancel = None
        self._browser.stop()
        return True
